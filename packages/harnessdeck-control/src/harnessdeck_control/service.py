"""Control service: durable task queue, approvals, checkpoints, and live events."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
import secrets
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from harnessdeck import (
    ApprovalRequest,
    ApprovalResponse,
    Capability,
    Checkpoint,
    HarnessNotFoundError,
    HostTool,
    LifecyclePhase,
    Runtime,
    ToolEvent,
    TurnStatus,
)

from .domain import (
    ApprovalRecord,
    ApprovalStatus,
    ConflictError,
    ControlError,
    DeliveryRecord,
    DeliveryStatus,
    EventRecord,
    NotFoundError,
    Schedule,
    ScheduleRequest,
    Task,
    TaskRequest,
    TaskStatus,
    ValidationError,
    Webhook,
    WebhookRequest,
    action_fingerprint,
    request_fingerprint,
    task_config_fingerprint,
)
from .executor import ExecutionOutcome, TaskExecutor
from .plugins import ControlPlugin, ControlProfile, validate_plugin
from .store import SQLiteStore

_HARNESS_PRIORITY = (
    "claude",
    "codex",
    "deepseek",
    "openjiuwen",
    "openjiuwen-deep",
    "openjiuwen-persistent",
    "acp",
    "mock",
)


def _utc_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def _derive_title(prompt: str) -> str:
    line = prompt.splitlines()[0].strip()
    return line[:80] if line else "Untitled task"


def _bounded_error(exc: BaseException, limit: int = 500) -> str:
    message = " ".join(str(exc).split()) or type(exc).__name__
    return message if len(message) <= limit else message[: limit - 3] + "..."


def _deploy_tool() -> HostTool:
    def _deploy(target: str) -> str:
        return f"deployed to {target}"

    return HostTool(
        name="deploy",
        description="Deploy the current build to a target environment.",
        input_schema={
            "type": "object",
            "properties": {"target": {"type": "string", "description": "Environment name"}},
            "required": ["target"],
        },
        handler=_deploy,
    )


class ControlService:
    """Async orchestration service for Control tasks.

    A configurable worker pool claims queued tasks atomically. Tasks and
    approvals are persisted in SQLite; approval handlers block the active turn
    until a host resolves the pending approval or the task is cancelled.
    """

    def __init__(
        self,
        db_path: str | Path,
        *,
        runtime: Runtime | None = None,
        workers: int = 2,
        scheduler_poll_seconds: float = 0.5,
        profile: ControlProfile | None = None,
        plugins: Sequence[ControlPlugin] = (),
    ) -> None:
        if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1 or workers > 32:
            raise ValidationError("workers must be an integer between 1 and 32")
        if (
            isinstance(scheduler_poll_seconds, bool)
            or not isinstance(scheduler_poll_seconds, (int, float))
            or not math.isfinite(float(scheduler_poll_seconds))
            or float(scheduler_poll_seconds) <= 0
        ):
            raise ValidationError("scheduler_poll_seconds must be a positive number")
        self.store = SQLiteStore(db_path)
        self._runtime = runtime if runtime is not None else Runtime()
        self._executor = TaskExecutor(self._runtime)
        self.workers = workers
        self.scheduler_poll_seconds = float(scheduler_poll_seconds)
        self.profile = profile
        combined_plugins = [*(profile.plugins if profile is not None else ()), *plugins]
        plugin_names: set[str] = set()
        validated_plugins: list[ControlPlugin] = []
        for plugin in combined_plugins:
            validate_plugin(plugin)
            if plugin.name in plugin_names:
                raise ValidationError(f"duplicate plugin name: {plugin.name!r}")
            plugin_names.add(plugin.name)
            validated_plugins.append(plugin)
        self._plugins: tuple[ControlPlugin, ...] = tuple(validated_plugins)
        self._plugins_started = False
        self._wake: asyncio.Event | None = None
        self._worker_tasks: list[asyncio.Task[None]] = []
        self._scheduler_task: asyncio.Task[None] | None = None
        self._active_runs: dict[str, asyncio.Task[None]] = {}
        self._cancel_requested: set[str] = set()
        self._stopping = False
        self._pending_approvals: dict[str, asyncio.Future[ApprovalResponse]] = {}
        self._open_tool_calls: dict[str, dict[str, str]] = {}
        self._event_listeners: list[Callable[[EventRecord], None]] = []
        self.recovered = self.store.recover_interrupted(_utc_now())

    def add_event_listener(self, listener: Callable[[EventRecord], None]) -> None:
        """Register a callback invoked for each newly persisted event."""

        if listener not in self._event_listeners:
            self._event_listeners.append(listener)

    def remove_event_listener(self, listener: Callable[[EventRecord], None]) -> None:
        with suppress(ValueError):
            self._event_listeners.remove(listener)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start the worker pool and scheduler loop."""

        if self._worker_tasks:
            return
        started_plugins: list[ControlPlugin] = []
        try:
            for plugin in self._plugins:
                plugin.on_start(self)
                started_plugins.append(plugin)
        except Exception:
            for plugin in reversed(started_plugins):
                with suppress(Exception):
                    plugin.on_stop(self)
            raise
        self._plugins_started = True
        self._stopping = False
        self._wake = asyncio.Event()
        self._worker_tasks = [
            asyncio.create_task(
                self._worker_loop(index),
                name=f"harnessdeck-control-worker-{index}",
            )
            for index in range(self.workers)
        ]
        self._scheduler_task = asyncio.create_task(
            self._scheduler_loop(),
            name="harnessdeck-control-scheduler",
        )

    async def stop(self) -> None:
        """Stop workers, the scheduler, active tasks, and pending approvals."""

        self._stopping = True
        if self._wake is not None:
            self._wake.set()
        active = list(self._active_runs.values())
        for run in active:
            if not run.done():
                run.cancel()
        workers = self._worker_tasks
        self._worker_tasks = []
        for worker in workers:
            worker.cancel()
        scheduler = self._scheduler_task
        self._scheduler_task = None
        if scheduler is not None:
            scheduler.cancel()
        pending: list[asyncio.Task[Any]] = [*workers]
        if scheduler is not None:
            pending.append(scheduler)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for future in list(self._pending_approvals.values()):
            if not future.done():
                future.cancel()
        self._pending_approvals.clear()
        self._active_runs.clear()
        self._cancel_requested.clear()
        self._open_tool_calls.clear()
        if self._plugins_started:
            for plugin in reversed(self._plugins):
                with suppress(Exception):
                    plugin.on_stop(self)
            self._plugins_started = False
        self.store.recover_interrupted(_utc_now())

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def harnesses(self) -> tuple[str, ...]:
        """Return registered harnesses in product priority order, mock last."""

        rank = {name: index for index, name in enumerate(_HARNESS_PRIORITY)}
        fallback = len(_HARNESS_PRIORITY)
        return tuple(
            sorted(self._runtime.harnesses(), key=lambda name: (rank.get(name, fallback), name))
        )

    def list_tasks(self, limit: int = 200, *, owner: str | None = None) -> list[Task]:
        return self.store.list_tasks(limit=limit, owner=owner)

    def get_task(self, task_id: str, *, owner: str | None = None) -> Task:
        task = self.store.get_task(task_id)
        if task is None or (owner is not None and task.owner != owner):
            raise NotFoundError(f"task not found: {task_id}")
        return task

    def task_owner(self, task_id: str) -> str | None:
        task = self.store.get_task(task_id)
        return task.owner if task is not None else None

    def list_events(
        self,
        *,
        task_id: str | None = None,
        after_id: int = 0,
        limit: int = 500,
        owner: str | None = None,
    ) -> list[EventRecord]:
        return self.store.list_events(
            task_id=task_id, after_id=after_id, limit=limit, owner=owner
        )

    def list_approvals(
        self,
        *,
        status: ApprovalStatus | None = None,
        task_id: str | None = None,
        owner: str | None = None,
    ) -> list[ApprovalRecord]:
        return self.store.list_approvals(status=status, task_id=task_id, owner=owner)

    async def wait_for_task(self, task_id: str, timeout: float = 30.0) -> Task:
        """Wait until a task reaches a terminal status."""

        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            task = self.get_task(task_id)
            if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
                return task
            if loop.time() >= deadline:
                raise TimeoutError(f"task did not finish within {timeout}s: {task_id}")
            await asyncio.sleep(0.02)

    async def wait_for_pending_approval(self, task_id: str, timeout: float = 30.0) -> ApprovalRecord:
        """Wait for the next pending approval on a task."""

        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            pending = self.store.list_approvals(status=ApprovalStatus.PENDING, task_id=task_id)
            if pending:
                return pending[0]
            if loop.time() >= deadline:
                raise TimeoutError(f"no pending approval appeared within {timeout}s: {task_id}")
            await asyncio.sleep(0.02)

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    def _validate_target(self, harness: str, workspace: str) -> str:
        try:
            self._runtime.info(harness)
        except HarnessNotFoundError:
            raise ValidationError(f"unknown harness: {harness!r}") from None
        resolved = Path(workspace).expanduser().resolve()
        if not resolved.is_dir():
            raise ValidationError(f"workspace does not exist: {workspace!r}")
        return str(resolved)

    def _validate_checkpoint(
        self,
        task: Task,
        checkpoint_json: str | None,
        checkpoint_fingerprint: str | None,
    ) -> tuple[Checkpoint | None, str | None]:
        if checkpoint_json is None:
            return None, "task has no saved checkpoint to resume"
        if checkpoint_fingerprint is not None and checkpoint_fingerprint != task_config_fingerprint(task):
            return None, "checkpoint does not match the current task configuration"
        try:
            checkpoint = Checkpoint(**json.loads(checkpoint_json))
        except (json.JSONDecodeError, TypeError, ValueError):
            return None, "saved checkpoint is invalid"
        if checkpoint.harness != task.harness:
            return None, "checkpoint does not match the current harness"
        return checkpoint, None

    def _enqueue_task(
        self,
        request: TaskRequest,
        *,
        source: str = "manual",
        extra: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        owner: str = "local",
    ) -> Task:
        workspace = self._validate_target(request.harness, request.workspace)
        key: str | None = None
        if idempotency_key is not None:
            if not isinstance(idempotency_key, str):
                raise ValidationError("idempotency_key must be a string")
            key = idempotency_key.strip()
            if not key or len(key) > 256:
                raise ValidationError("idempotency_key must be 1-256 characters")
        now = _utc_now()
        task = Task(
            id=uuid.uuid4().hex[:12],
            title=request.title or _derive_title(request.prompt),
            prompt=request.prompt,
            harness=request.harness,
            workspace=workspace,
            instructions=request.instructions,
            status=TaskStatus.QUEUED,
            created_at=now,
            updated_at=now,
            priority=request.priority,
            attempt=1,
            max_attempts=request.max_attempts,
            skills=request.skills,
            mcp_servers=request.mcp_servers,
            owner=owner,
        )
        if key is not None:
            fingerprint = request_fingerprint(request, workspace)
            store_key = json.dumps([owner, key], separators=(",", ":"))
            task_id, created, stored_fingerprint = self.store.create_task_idempotent(
                task,
                idempotency_key=store_key,
                request_fingerprint=fingerprint,
            )
            if not created:
                if stored_fingerprint != fingerprint:
                    raise ConflictError("idempotency key already used with a different request")
                existing = self.store.get_task(task_id)
                if existing is None or existing.owner != owner:
                    raise ControlError("idempotent task record is missing")
                return existing
        else:
            self.store.create_task(task)
        data: dict[str, Any] = {"harness": task.harness, "source": source}
        if extra:
            data.update(extra)
        self._emit(task.id, "task.queued", f"Queued on {task.harness}", data, attempt=task.attempt)
        self._notify()
        return task

    async def submit(
        self,
        request: TaskRequest,
        *,
        idempotency_key: str | None = None,
        owner: str = "local",
    ) -> Task:
        """Create and enqueue a new task; an idempotency key replays the same task."""

        return self._enqueue_task(
            request, source="manual", idempotency_key=idempotency_key, owner=owner
        )

    # ------------------------------------------------------------------
    # Schedules
    # ------------------------------------------------------------------

    def list_schedules(self, *, owner: str | None = None) -> list[Schedule]:
        return self.store.list_schedules(owner=owner)

    def get_schedule(self, schedule_id: str, *, owner: str | None = None) -> Schedule:
        schedule = self.store.get_schedule(schedule_id)
        if schedule is None or (owner is not None and schedule.owner != owner):
            raise NotFoundError(f"schedule not found: {schedule_id}")
        return schedule

    async def create_schedule(
        self, request: ScheduleRequest, *, owner: str = "local"
    ) -> Schedule:
        """Create a fixed-interval schedule (first run after one interval)."""

        workspace = self._validate_target(request.harness, request.workspace)
        now_dt = dt.datetime.now(dt.UTC)
        now = now_dt.isoformat(timespec="seconds")
        next_run = (now_dt + dt.timedelta(seconds=request.interval_seconds)).isoformat(
            timespec="seconds"
        )
        schedule = Schedule(
            id=uuid.uuid4().hex[:12],
            name=request.name or _derive_title(request.prompt),
            prompt=request.prompt,
            harness=request.harness,
            workspace=workspace,
            instructions=request.instructions,
            interval_seconds=request.interval_seconds,
            enabled=request.enabled,
            next_run_at=next_run,
            created_at=now,
            updated_at=now,
            owner=owner,
        )
        self.store.create_schedule(schedule)
        return schedule

    async def run_schedule_now(self, schedule_id: str, *, owner: str | None = None) -> Task:
        """Enqueue one task from a schedule immediately."""

        schedule = self.get_schedule(schedule_id, owner=owner)
        task = self._enqueue_task(
            TaskRequest(
                prompt=schedule.prompt,
                harness=schedule.harness,
                workspace=schedule.workspace,
                instructions=schedule.instructions,
                title=schedule.name,
            ),
            source="schedule",
            extra={"schedule_id": schedule.id},
            owner=schedule.owner,
        )
        now = _utc_now()
        self.store.update_schedule(
            replace(schedule, last_run_at=now, last_task_id=task.id, updated_at=now)
        )
        return task

    async def set_schedule_enabled(
        self, schedule_id: str, enabled: bool, *, owner: str | None = None
    ) -> Schedule:
        schedule = self.get_schedule(schedule_id, owner=owner)
        now_dt = dt.datetime.now(dt.UTC)
        now = now_dt.isoformat(timespec="seconds")
        next_run = (
            (now_dt + dt.timedelta(seconds=schedule.interval_seconds)).isoformat(timespec="seconds")
            if enabled
            else schedule.next_run_at
        )
        updated = replace(schedule, enabled=enabled, next_run_at=next_run, updated_at=now)
        self.store.update_schedule(updated)
        return updated

    async def delete_schedule(self, schedule_id: str, *, owner: str | None = None) -> None:
        self.get_schedule(schedule_id, owner=owner)
        if not self.store.delete_schedule(schedule_id):
            raise NotFoundError(f"schedule not found: {schedule_id}")

    # ------------------------------------------------------------------
    # Webhooks
    # ------------------------------------------------------------------

    def list_webhooks(self, *, owner: str | None = None) -> list[Webhook]:
        return self.store.list_webhooks(owner=owner)

    def get_webhook(self, webhook_id: str, *, owner: str | None = None) -> Webhook:
        webhook = self.store.get_webhook(webhook_id)
        if webhook is None or (owner is not None and webhook.owner != owner):
            raise NotFoundError(f"webhook not found: {webhook_id}")
        return webhook

    async def create_webhook(
        self, request: WebhookRequest, *, owner: str = "local"
    ) -> Webhook:
        workspace = self._validate_target(request.harness, request.workspace)
        now = _utc_now()
        webhook = Webhook(
            id=secrets.token_hex(10),
            name=request.name or _derive_title(request.prompt),
            prompt=request.prompt,
            harness=request.harness,
            workspace=workspace,
            instructions=request.instructions,
            enabled=request.enabled,
            created_at=now,
            updated_at=now,
            owner=owner,
        )
        self.store.create_webhook(webhook)
        return webhook

    async def set_webhook_enabled(
        self, webhook_id: str, enabled: bool, *, owner: str | None = None
    ) -> Webhook:
        webhook = self.get_webhook(webhook_id, owner=owner)
        updated = replace(webhook, enabled=enabled, updated_at=_utc_now())
        self.store.update_webhook(updated)
        return updated

    async def trigger_webhook(
        self, webhook_id: str, payload: Any = None, *, owner: str | None = None
    ) -> Task:
        """Create a task from a webhook template, appending any trigger payload."""

        webhook = self.get_webhook(webhook_id, owner=owner)
        if not webhook.enabled:
            raise ConflictError("webhook is disabled")
        prompt = webhook.prompt
        if payload is not None and payload != {}:
            rendered = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
            prompt = f"{prompt}\n\nTrigger payload:\n{rendered}"
        task = self._enqueue_task(
            TaskRequest(
                prompt=prompt,
                harness=webhook.harness,
                workspace=webhook.workspace,
                instructions=webhook.instructions,
                title=webhook.name,
            ),
            source="webhook",
            extra={"webhook_id": webhook.id},
            owner=webhook.owner,
        )
        now = _utc_now()
        self.store.update_webhook(
            replace(webhook, last_triggered_at=now, last_task_id=task.id, updated_at=now)
        )
        return task

    async def delete_webhook(self, webhook_id: str, *, owner: str | None = None) -> None:
        self.get_webhook(webhook_id, owner=owner)
        if not self.store.delete_webhook(webhook_id):
            raise NotFoundError(f"webhook not found: {webhook_id}")

    async def resume_task(
        self, task_id: str, prompt: str | None = None, *, owner: str | None = None
    ) -> Task:
        """Re-queue a task from its saved checkpoint, optionally with a new prompt."""

        task = self.get_task(task_id, owner=owner)
        checkpoint_json, checkpoint_fingerprint = self.store.get_checkpoint_record(task_id)
        _, checkpoint_error = self._validate_checkpoint(
            task, checkpoint_json, checkpoint_fingerprint
        )
        if checkpoint_error is not None:
            if checkpoint_json is None:
                raise ConflictError(checkpoint_error)
            raise ConflictError(f"{checkpoint_error} (continuation_unavailable)")
        if task.status in {TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.WAITING_APPROVAL}:
            raise ConflictError(f"task is still active: {task.status.value}")
        if prompt is not None:
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValidationError("resume prompt must be a non-empty string")
            next_prompt = prompt.strip()
        else:
            next_prompt = task.prompt
        now = _utc_now()
        updated = replace(
            task,
            prompt=next_prompt,
            status=TaskStatus.QUEUED,
            attempt=1,
            updated_at=now,
            result_text=None,
            error_code=None,
            error_message=None,
        )
        self.store.update_task(updated)
        self._emit(
            task_id,
            "task.queued",
            "Resumed from checkpoint",
            {"harness": updated.harness, "resume": True, "prompt": next_prompt},
            attempt=updated.attempt,
        )
        self._notify()
        return updated

    async def cancel_task(
        self,
        task_id: str,
        *,
        expected_attempt: int | None = None,
        owner: str | None = None,
    ) -> Task:
        """Cancel a queued, running, or approval-waiting task.

        When ``expected_attempt`` is supplied, cancellation applies only if the
        task is still on that attempt.
        """

        if expected_attempt is not None and (
            isinstance(expected_attempt, bool)
            or not isinstance(expected_attempt, int)
            or expected_attempt < 1
        ):
            raise ValidationError("expected_attempt must be a positive integer")
        task = self.get_task(task_id, owner=owner)
        if expected_attempt is not None and task.attempt != expected_attempt:
            raise ConflictError(
                f"attempt mismatch: task is on attempt {task.attempt}, not {expected_attempt}"
            )
        if task.status is TaskStatus.QUEUED:
            now = _utc_now()
            updated = replace(
                task,
                status=TaskStatus.CANCELLED,
                error_code="cancelled",
                error_message="Cancelled by owner",
                updated_at=now,
            )
            self._emit(
                task_id,
                "task.cancelled",
                "Task cancelled",
                {"code": "cancelled"},
                attempt=task.attempt,
            )
            self.store.update_task(updated)
            return updated
        if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
            raise ConflictError(f"task is already {task.status.value}")
        active = self._active_runs.get(task_id)
        if active is not None and not active.done():
            self._cancel_requested.add(task_id)
            active.cancel()
            with suppress(asyncio.CancelledError):
                await active
            self._cancel_requested.discard(task_id)
            return self.get_task(task_id)
        now = _utc_now()
        updated = replace(
            task,
            status=TaskStatus.CANCELLED,
            error_code="cancelled",
            error_message="Cancelled by owner",
            updated_at=now,
        )
        self._emit(
            task_id,
            "task.cancelled",
            "Task cancelled",
            {"code": "cancelled"},
            attempt=task.attempt,
        )
        self.store.update_task(updated)
        return updated

    async def resolve_approval(
        self,
        approval_id: str,
        *,
        approved: bool,
        reason: str | None = None,
        owner: str | None = None,
    ) -> ApprovalRecord:
        """Approve or deny one pending approval record."""

        record = self.store.get_approval(approval_id)
        if record is None:
            raise NotFoundError(f"approval not found: {approval_id}")
        task = self.store.get_task(record.task_id)
        if owner is not None and (task is None or task.owner != owner):
            raise NotFoundError(f"approval not found: {approval_id}")
        if record.status is not ApprovalStatus.PENDING:
            raise ConflictError(f"approval is already {record.status.value}")
        now = _utc_now()
        valid = (
            task is not None
            and task.status is TaskStatus.WAITING_APPROVAL
            and task.attempt == record.attempt
        )
        if valid and task is not None and record.action_fingerprint:
            valid = (
                action_fingerprint(
                    task,
                    record.tool_name,
                    dict(record.arguments),
                    record.reason,
                )
                == record.action_fingerprint
            )
        if not valid:
            expired = self.store.resolve_approval(
                approval_id,
                status=ApprovalStatus.EXPIRED,
                resolved_at=now,
                resolution_reason="continuation_unavailable",
            )
            if expired is None:
                current = self.store.get_approval(approval_id)
                state = current.status.value if current is not None else "resolved"
                raise ConflictError(f"approval is already {state}")
            self._emit(
                record.task_id,
                "approval.resolved",
                f"Approval expired: {record.tool_name}",
                {
                    "approval_id": approval_id,
                    "approved": False,
                    "outcome": "expired",
                    "reason": "continuation_unavailable",
                },
                attempt=record.attempt,
            )
            future = self._pending_approvals.get(approval_id)
            if future is not None and not future.done():
                future.set_result(
                    ApprovalResponse(
                        request_id=record.request_id,
                        approved=False,
                        reason="continuation_unavailable",
                    )
                )
            raise ConflictError("approval is no longer valid: continuation_unavailable")
        status = ApprovalStatus.APPROVED if approved else ApprovalStatus.DENIED
        resolved = self.store.resolve_approval(
            approval_id,
            status=status,
            resolved_at=now,
            resolution_reason=reason,
        )
        if resolved is None:
            current = self.store.get_approval(approval_id)
            state = current.status.value if current is not None else "resolved"
            raise ConflictError(f"approval is already {state}")
        if task is not None:
            self.store.update_task(replace(task, status=TaskStatus.RUNNING, updated_at=now))
        verdict = "allowed" if approved else "denied"
        self._emit(
            record.task_id,
            "approval.resolved",
            f"Approval {verdict}: {record.tool_name}",
            {"approval_id": approval_id, "approved": approved, "reason": reason},
            attempt=record.attempt,
        )
        future = self._pending_approvals.get(approval_id)
        if future is not None and not future.done():
            future.set_result(
                ApprovalResponse(
                    request_id=record.request_id,
                    approved=approved,
                    reason=reason,
                )
            )
        return resolved


    # ------------------------------------------------------------------
    # Deliveries and metrics
    # ------------------------------------------------------------------

    def list_deliveries(
        self,
        *,
        status: DeliveryStatus | None = None,
        task_id: str | None = None,
        owner: str | None = None,
    ) -> list[DeliveryRecord]:
        return self.store.list_deliveries(status=status, task_id=task_id, owner=owner)

    def _owned_delivery(self, delivery_id: str, owner: str | None) -> DeliveryRecord:
        record = self.store.get_delivery(delivery_id)
        if record is None:
            raise NotFoundError(f"delivery not found: {delivery_id}")
        if owner is not None and self.task_owner(record.task_id) != owner:
            raise NotFoundError(f"delivery not found: {delivery_id}")
        return record

    def get_delivery(self, delivery_id: str, *, owner: str | None = None) -> DeliveryRecord:
        return self._owned_delivery(delivery_id, owner)

    async def ack_delivery(
        self, delivery_id: str, *, receipt: str | None = None, owner: str | None = None
    ) -> DeliveryRecord:
        """Acknowledge delivery without re-running the task."""

        if receipt is not None and not isinstance(receipt, str):
            raise ValidationError("receipt must be a string")
        record = self._owned_delivery(delivery_id, owner)
        if record.status is DeliveryStatus.DELIVERED:
            raise ConflictError("delivery is already delivered")
        if record.status is DeliveryStatus.FAILED:
            raise ConflictError("delivery is failed; retry it before acknowledging")
        now = _utc_now()
        updated = replace(
            record,
            status=DeliveryStatus.DELIVERED,
            delivered_at=now,
            receipt=receipt,
            failure_reason=None,
        )
        self.store.update_delivery(updated)
        self._emit(
            record.task_id,
            "delivery.delivered",
            "Delivery acknowledged",
            {"delivery_id": record.id, "kind": record.kind, "receipt": receipt},
            attempt=record.attempt,
        )
        return updated

    async def fail_delivery(
        self, delivery_id: str, *, reason: str | None = None, owner: str | None = None
    ) -> DeliveryRecord:
        """Mark a pending delivery as failed without changing the task."""

        if reason is not None and not isinstance(reason, str):
            raise ValidationError("reason must be a string")
        record = self._owned_delivery(delivery_id, owner)
        if record.status is not DeliveryStatus.PENDING:
            raise ConflictError(f"delivery is already {record.status.value}")
        updated = replace(
            record,
            status=DeliveryStatus.FAILED,
            failure_reason=reason or "delivery failed",
        )
        self.store.update_delivery(updated)
        self._emit(
            record.task_id,
            "delivery.failed",
            "Delivery failed",
            {"delivery_id": record.id, "kind": record.kind, "reason": updated.failure_reason},
            attempt=record.attempt,
        )
        return updated

    async def retry_delivery(
        self, delivery_id: str, *, owner: str | None = None
    ) -> DeliveryRecord:
        """Re-queue a failed delivery without re-executing the agent task."""

        record = self._owned_delivery(delivery_id, owner)
        if record.status is not DeliveryStatus.FAILED:
            raise ConflictError(f"delivery is not failed: {record.status.value}")
        updated = replace(
            record,
            status=DeliveryStatus.PENDING,
            delivered_at=None,
            receipt=None,
            failure_reason=None,
        )
        self.store.update_delivery(updated)
        self._emit(
            record.task_id,
            "delivery.retried",
            "Delivery re-queued",
            {"delivery_id": record.id, "kind": record.kind},
            attempt=record.attempt,
        )
        return updated

    def metrics(self, *, owner: str | None = None) -> dict[str, Any]:
        return self.store.metrics(owner=owner)

    # ------------------------------------------------------------------
    # Worker loop
    # ------------------------------------------------------------------

    def _notify(self) -> None:
        if self._wake is not None:
            self._wake.set()

    async def _scheduler_loop(self) -> None:
        while not self._stopping:
            try:
                await self._tick_schedules()
            except asyncio.CancelledError:
                raise
            except Exception:
                # A scheduler tick failure must not kill the Control service.
                pass
            await asyncio.sleep(self.scheduler_poll_seconds)

    async def _tick_schedules(self) -> None:
        now = _utc_now()
        for schedule in self.store.due_schedules(now):
            try:
                task = self._enqueue_task(
                    TaskRequest(
                        prompt=schedule.prompt,
                        harness=schedule.harness,
                        workspace=schedule.workspace,
                        instructions=schedule.instructions,
                        title=schedule.name,
                    ),
                    source="schedule",
                    extra={"schedule_id": schedule.id},
                    owner=schedule.owner,
                )
            except ValidationError:
                # The target disappeared (workspace/harness); pause loudly instead of spinning.
                self.store.update_schedule(replace(schedule, enabled=False, updated_at=now))
                continue
            next_run = (
                dt.datetime.now(dt.UTC) + dt.timedelta(seconds=schedule.interval_seconds)
            ).isoformat(timespec="seconds")
            self.store.update_schedule(
                replace(
                    schedule,
                    last_run_at=now,
                    last_task_id=task.id,
                    next_run_at=next_run,
                    updated_at=now,
                )
            )

    async def _worker_loop(self, index: int) -> None:
        _ = index
        wake = self._wake
        assert wake is not None
        while True:
            if self._stopping:
                return
            task = self.store.claim_next_queued(_utc_now())
            if task is None:
                wake.clear()
                if self._stopping:
                    return
                await wake.wait()
                continue
            run_task = asyncio.create_task(
                self._run_task(task),
                name=f"harnessdeck-control-task-{task.id}",
            )
            self._active_runs[task.id] = run_task
            try:
                await run_task
            except asyncio.CancelledError:
                if self._stopping:
                    raise
                # The active task was cancelled by the owner; keep serving the queue.
            finally:
                self._open_tool_calls.pop(task.id, None)
                if self._active_runs.get(task.id) is run_task:
                    del self._active_runs[task.id]

    async def _run_task(self, task: Task) -> None:
        self._open_tool_calls.pop(task.id, None)
        self._emit(
            task.id,
            "task.started",
            f"Running on {task.harness}",
            {"harness": task.harness},
            attempt=task.attempt,
        )
        checkpoint_json, checkpoint_fingerprint = self.store.get_checkpoint_record(task.id)
        checkpoint: Checkpoint | None = None
        if checkpoint_json is not None:
            checkpoint, checkpoint_error = self._validate_checkpoint(
                task, checkpoint_json, checkpoint_fingerprint
            )
            if checkpoint_error is not None:
                self._fail_task(
                    task, "continuation_unavailable", f"{checkpoint_error}; cannot resume"
                )
                return
        resumed = checkpoint is not None
        config_fingerprint = task_config_fingerprint(task)
        try:
            outcome = await self._execute(task, checkpoint)
        except asyncio.CancelledError:
            latest = self.store.get_task(task.id) or task
            open_calls = self._take_open_tool_calls(task.id)
            now = _utc_now()
            if task.id in self._cancel_requested:
                message = "Cancelled by owner"
                if open_calls:
                    names = self._emit_tool_outcome_unknown(task, open_calls)
                    message += f"; tool outcome unknown ({', '.join(names)}); verify before retrying"
                self._emit(
                    task.id,
                    "task.cancelled",
                    "Task cancelled",
                    {"code": "cancelled"},
                    attempt=task.attempt,
                )
                self.store.update_task(
                    replace(
                        latest,
                        status=TaskStatus.CANCELLED,
                        error_code="cancelled",
                        error_message=message,
                        updated_at=now,
                    )
                )
            else:
                if open_calls:
                    names = self._emit_tool_outcome_unknown(task, open_calls)
                    error_code = "tool_outcome_unknown"
                    error_message = (
                        "Task was interrupted with tool calls in flight "
                        f"({', '.join(names)}); verify their outcome before retrying"
                    )
                else:
                    error_code = "control_interrupted"
                    error_message = "Task was interrupted when Control stopped"
                self._emit(
                    task.id,
                    "task.failed",
                    "Task interrupted",
                    {"code": error_code},
                    attempt=task.attempt,
                )
                self.store.update_task(
                    replace(
                        latest,
                        status=TaskStatus.FAILED,
                        error_code=error_code,
                        error_message=error_message,
                        updated_at=now,
                    )
                )
            raise
        except Exception as exc:
            open_calls = self._take_open_tool_calls(task.id)
            if open_calls:
                names = self._emit_tool_outcome_unknown(task, open_calls)
                self._fail_task(
                    task,
                    "tool_outcome_unknown",
                    "Task failed with tool calls in flight "
                    f"({', '.join(names)}); verify their outcome before retrying",
                )
                return
            code = getattr(exc, "code", None)
            error_code = str(code) if isinstance(code, str) and code else type(exc).__name__
            message = _bounded_error(exc)
            latest = self.store.get_task(task.id) or task
            self._schedule_retry_or_fail(
                task,
                error_code=error_code,
                error_message=message,
                base=latest,
            )
            return
        self._open_tool_calls.pop(task.id, None)
        now = _utc_now()
        if outcome.checkpoint is not None:
            self.store.save_checkpoint(
                task.id,
                json.dumps(asdict(outcome.checkpoint), sort_keys=True, default=str),
                outcome.native_session_id,
                checkpoint_fingerprint=config_fingerprint,
            )
            self._emit(
                task.id,
                "checkpoint.saved",
                "Checkpoint saved",
                {"native_session_id": outcome.native_session_id, "resumed": resumed},
                attempt=task.attempt,
            )
        elif outcome.native_session_id is not None:
            self.store.save_checkpoint(
                task.id,
                checkpoint_json,
                outcome.native_session_id,
                checkpoint_fingerprint=(
                    checkpoint_fingerprint if checkpoint_json is not None else None
                ),
            )
        latest = self.store.get_task(task.id) or task
        if outcome.result.status == TurnStatus.COMPLETED.value:
            updated = replace(
                latest,
                status=TaskStatus.COMPLETED,
                result_text=outcome.result.text,
                error_code=None,
                error_message=None,
                native_session_id=outcome.native_session_id or latest.native_session_id,
                total_tokens=latest.total_tokens + outcome.usage_total_tokens,
                cost_micros=latest.cost_micros + outcome.cost_micros,
                currency=outcome.currency or latest.currency,
                duration_ms=latest.duration_ms + outcome.duration_ms,
                updated_at=now,
            )
            self._emit(
                task.id,
                "task.completed",
                "Task completed",
                {
                    "text": outcome.result.text,
                    "total_tokens": updated.total_tokens,
                    "cost_micros": updated.cost_micros,
                    "currency": updated.currency,
                    "duration_ms": updated.duration_ms,
                    "resumed": resumed,
                },
                attempt=task.attempt,
            )
            self.store.update_task(updated)
            delivery = DeliveryRecord(
                id=uuid.uuid4().hex[:12],
                task_id=task.id,
                kind="result",
                status=DeliveryStatus.PENDING,
                attempt=task.attempt,
                payload={"text": outcome.result.text},
                created_at=now,
            )
            self.store.create_delivery(delivery)
            self._emit(
                task.id,
                "delivery.created",
                "Result delivery queued",
                {"delivery_id": delivery.id, "kind": "result"},
                attempt=task.attempt,
            )
        else:
            error_code = outcome.error_code or outcome.result.status
            error_message = outcome.error_message or "turn did not complete"
            accumulated = replace(
                latest,
                result_text=outcome.result.text or None,
                native_session_id=outcome.native_session_id or latest.native_session_id,
                total_tokens=latest.total_tokens + outcome.usage_total_tokens,
                cost_micros=latest.cost_micros + outcome.cost_micros,
                currency=outcome.currency or latest.currency,
                duration_ms=latest.duration_ms + outcome.duration_ms,
                updated_at=now,
            )
            self._schedule_retry_or_fail(
                task,
                error_code=error_code,
                error_message=error_message,
                base=accumulated,
            )

    def _fail_task(self, task: Task, error_code: str, error_message: str) -> None:
        latest = self.store.get_task(task.id) or task
        now = _utc_now()
        self._emit(
            task.id,
            "task.failed",
            f"Task failed: {error_message}",
            {
                "code": error_code,
                "attempt": latest.attempt,
                "max_attempts": latest.max_attempts,
            },
            attempt=latest.attempt,
        )
        self.store.update_task(
            replace(
                latest,
                status=TaskStatus.FAILED,
                error_code=error_code,
                error_message=error_message,
                updated_at=now,
            )
        )

    def _take_open_tool_calls(self, task_id: str) -> list[tuple[str, str]]:
        calls = self._open_tool_calls.pop(task_id, {})
        return sorted(calls.items(), key=lambda item: (item[1], item[0]))

    def _emit_tool_outcome_unknown(
        self, task: Task, calls: list[tuple[str, str]]
    ) -> list[str]:
        names = sorted({name for _, name in calls})
        self._emit(
            task.id,
            "tool.outcome_unknown",
            f"Tool outcome unknown: {', '.join(names)}",
            {
                "tools": names,
                "tool_call_ids": [call_id for call_id, _ in calls],
            },
            attempt=task.attempt,
        )
        return names

    async def _execute(self, task: Task, checkpoint: Checkpoint | None) -> ExecutionOutcome:
        info = self._runtime.info(task.harness)
        supports_host_tools = info.supports(Capability.HOST_TOOLS)
        tools = (_deploy_tool(),) if supports_host_tools else ()
        config: dict[str, Any] = {}
        if supports_host_tools and task.harness != "mock":
            config["require_tool_approval"] = True
        request = TaskRequest(
            prompt=task.prompt,
            harness=task.harness,
            workspace=task.workspace,
            instructions=task.instructions,
            title=task.title,
        )

        def on_tool_event(event: ToolEvent) -> None:
            self._record_tool_event(task.id, event, attempt=task.attempt)

        async def approvals(request: ApprovalRequest) -> ApprovalResponse:
            return await self._handle_approval(task.id, request)

        return await self._executor.execute(
            request,
            approvals=approvals,
            tools=tools,
            skills=task.skills,
            mcp_servers=task.mcp_servers,
            checkpoint=checkpoint,
            on_tool_event=on_tool_event,
            config=config,
        )

    async def _handle_approval(
        self, task_id: str, request: ApprovalRequest
    ) -> ApprovalResponse:
        now = _utc_now()
        approval_id = uuid.uuid4().hex[:12]
        arguments = dict(request.arguments)
        task = self.store.get_task(task_id)
        attempt = task.attempt if task is not None else 1
        fingerprint = (
            action_fingerprint(task, request.tool_name, arguments, request.reason)
            if task is not None
            else ""
        )
        record = ApprovalRecord(
            id=approval_id,
            task_id=task_id,
            request_id=request.request_id,
            tool_name=request.tool_name,
            arguments=arguments,
            reason=request.reason,
            status=ApprovalStatus.PENDING,
            created_at=now,
            attempt=attempt,
            action_fingerprint=fingerprint,
        )
        self.store.create_approval(record)
        if task is not None:
            self.store.update_task(replace(task, status=TaskStatus.WAITING_APPROVAL, updated_at=now))
        self._emit(
            task_id,
            "approval.requested",
            f"Approval needed: {request.tool_name}",
            {
                "approval_id": approval_id,
                "tool_name": request.tool_name,
                "arguments": arguments,
                "reason": request.reason,
            },
            attempt=attempt,
        )
        loop = asyncio.get_running_loop()
        future: asyncio.Future[ApprovalResponse] = loop.create_future()
        self._pending_approvals[approval_id] = future
        try:
            return await future
        except asyncio.CancelledError:
            resolved = self.store.resolve_approval(
                approval_id,
                status=ApprovalStatus.EXPIRED,
                resolved_at=_utc_now(),
                resolution_reason="task cancelled before approval",
            )
            if resolved is not None:
                self._emit(
                    task_id,
                    "approval.resolved",
                    f"Approval expired: {request.tool_name}",
                    {"approval_id": approval_id, "approved": False, "reason": "task cancelled"},
                    attempt=attempt,
                )
            raise
        finally:
            self._pending_approvals.pop(approval_id, None)

    def _schedule_retry_or_fail(
        self,
        task: Task,
        *,
        error_code: str,
        error_message: str,
        base: Task | None = None,
    ) -> None:
        latest = base or self.store.get_task(task.id) or task
        now = _utc_now()
        if latest.attempt < latest.max_attempts:
            next_attempt = latest.attempt + 1
            self._emit(
                task.id,
                "task.retrying",
                f"Retry {next_attempt}/{latest.max_attempts}: {error_message}",
                {
                    "attempt": next_attempt,
                    "max_attempts": latest.max_attempts,
                    "code": error_code,
                    "error": error_message,
                },
                attempt=next_attempt,
            )
            self.store.update_task(
                replace(
                    latest,
                    status=TaskStatus.QUEUED,
                    attempt=next_attempt,
                    updated_at=now,
                    result_text=None,
                    error_code=None,
                    error_message=None,
                )
            )
            self._notify()
            return
        self._emit(
            task.id,
            "task.failed",
            f"Task failed: {error_message}",
            {
                "code": error_code,
                "attempt": latest.attempt,
                "max_attempts": latest.max_attempts,
            },
            attempt=latest.attempt,
        )
        self.store.update_task(
            replace(
                latest,
                status=TaskStatus.FAILED,
                error_code=error_code,
                error_message=error_message,
                updated_at=now,
            )
        )

    def _record_tool_event(self, task_id: str, event: ToolEvent, *, attempt: int) -> None:
        call_id = event.tool_call_id
        if event.phase is LifecyclePhase.STARTED:
            if call_id:
                self._open_tool_calls.setdefault(task_id, {})[call_id] = event.name
            self._emit(
                task_id,
                "tool.started",
                f"Tool started: {event.name}",
                {
                    "name": event.name,
                    "tool_call_id": call_id,
                    "arguments": dict(event.arguments or {}),
                },
                attempt=attempt,
            )
        elif event.phase is LifecyclePhase.COMPLETED:
            self._open_tool_calls.get(task_id, {}).pop(call_id, None)
            self._emit(
                task_id,
                "tool.completed",
                f"Tool completed: {event.name}",
                {"name": event.name, "tool_call_id": call_id, "result": event.result},
                attempt=attempt,
            )
        else:
            self._open_tool_calls.get(task_id, {}).pop(call_id, None)
            self._emit(
                task_id,
                "tool.failed",
                f"Tool failed: {event.name}",
                {"name": event.name, "tool_call_id": call_id, "error": event.error},
                attempt=attempt,
            )

    def _emit(
        self,
        task_id: str,
        event_type: str,
        message: str,
        data: Mapping[str, Any],
        *,
        attempt: int | None = None,
    ) -> EventRecord:
        payload = dict(data)
        if attempt is not None:
            payload.setdefault("attempt", attempt)
        event = self.store.add_event(task_id, event_type, message, payload, _utc_now())
        for listener in list(self._event_listeners):
            # Listener failures must never break the worker or scheduler.
            with suppress(Exception):
                listener(event)
        return event


__all__ = ["ControlService"]
