"""Control service: durable task queue, approvals, checkpoints, and live events."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import uuid
from collections.abc import Mapping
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
    EventRecord,
    NotFoundError,
    Task,
    TaskRequest,
    TaskStatus,
    ValidationError,
)
from .executor import ExecutionOutcome, TaskExecutor
from .store import SQLiteStore

_HARNESS_PRIORITY = ("claude", "codex", "deepseek", "openjiuwen", "acp", "mock")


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

    One worker runs queued tasks in order. Tasks and approvals are persisted in
    SQLite; approval handlers block the active turn until a host resolves the
    pending approval or the task is cancelled.
    """

    def __init__(self, db_path: str | Path, *, runtime: Runtime | None = None) -> None:
        self.store = SQLiteStore(db_path)
        self._runtime = runtime if runtime is not None else Runtime()
        self._executor = TaskExecutor(self._runtime)
        self._wake: asyncio.Event | None = None
        self._worker: asyncio.Task[None] | None = None
        self._active_run: asyncio.Task[None] | None = None
        self._active_task_id: str | None = None
        self._cancel_requested: set[str] = set()
        self._stopping = False
        self._current_task_id: str | None = None
        self._pending_approvals: dict[str, asyncio.Future[ApprovalResponse]] = {}
        self.recovered = self.store.recover_interrupted(_utc_now())

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start the background worker loop."""

        if self._worker is not None:
            return
        self._stopping = False
        self._wake = asyncio.Event()
        self._worker = asyncio.create_task(self._worker_loop(), name="harnessdeck-control-worker")

    async def stop(self) -> None:
        """Stop the worker, interrupt the active task, and expire pending approvals."""

        self._stopping = True
        if self._wake is not None:
            self._wake.set()
        worker = self._worker
        self._worker = None
        active = self._active_run
        if active is not None and not active.done():
            active.cancel()
        if worker is not None:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        for future in list(self._pending_approvals.values()):
            if not future.done():
                future.cancel()
        self._pending_approvals.clear()
        self._active_run = None
        self._active_task_id = None
        self._cancel_requested.clear()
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

    def list_tasks(self, limit: int = 200) -> list[Task]:
        return self.store.list_tasks(limit=limit)

    def get_task(self, task_id: str) -> Task:
        task = self.store.get_task(task_id)
        if task is None:
            raise NotFoundError(f"task not found: {task_id}")
        return task

    def list_events(
        self,
        *,
        task_id: str | None = None,
        after_id: int = 0,
        limit: int = 500,
    ) -> list[EventRecord]:
        return self.store.list_events(task_id=task_id, after_id=after_id, limit=limit)

    def list_approvals(
        self,
        *,
        status: ApprovalStatus | None = None,
        task_id: str | None = None,
    ) -> list[ApprovalRecord]:
        return self.store.list_approvals(status=status, task_id=task_id)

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

    async def submit(self, request: TaskRequest) -> Task:
        """Create and enqueue a new task."""

        try:
            self._runtime.info(request.harness)
        except HarnessNotFoundError:
            raise ValidationError(f"unknown harness: {request.harness!r}") from None
        workspace = Path(request.workspace).expanduser().resolve()
        if not workspace.is_dir():
            raise ValidationError(f"workspace does not exist: {request.workspace!r}")
        now = _utc_now()
        task = Task(
            id=uuid.uuid4().hex[:12],
            title=request.title or _derive_title(request.prompt),
            prompt=request.prompt,
            harness=request.harness,
            workspace=str(workspace),
            instructions=request.instructions,
            status=TaskStatus.QUEUED,
            created_at=now,
            updated_at=now,
        )
        self.store.create_task(task)
        self._emit(task.id, "task.queued", f"Queued on {task.harness}", {"harness": task.harness})
        self._notify()
        return task

    async def resume_task(self, task_id: str, prompt: str | None = None) -> Task:
        """Re-queue a task from its saved checkpoint, optionally with a new prompt."""

        task = self.get_task(task_id)
        if self.store.get_checkpoint_json(task_id) is None:
            raise ConflictError("task has no saved checkpoint to resume")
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
        )
        self._notify()
        return updated

    async def cancel_task(self, task_id: str) -> Task:
        """Cancel a queued, running, or approval-waiting task."""

        task = self.get_task(task_id)
        if task.status is TaskStatus.QUEUED:
            now = _utc_now()
            updated = replace(
                task,
                status=TaskStatus.CANCELLED,
                error_code="cancelled",
                error_message="Cancelled by owner",
                updated_at=now,
            )
            self._emit(task_id, "task.cancelled", "Task cancelled", {"code": "cancelled"})
            self.store.update_task(updated)
            return updated
        if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
            raise ConflictError(f"task is already {task.status.value}")
        active = self._active_run
        if (
            active is not None
            and not active.done()
            and self._active_task_id == task_id
        ):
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
        self._emit(task_id, "task.cancelled", "Task cancelled", {"code": "cancelled"})
        self.store.update_task(updated)
        return updated

    async def resolve_approval(
        self,
        approval_id: str,
        *,
        approved: bool,
        reason: str | None = None,
    ) -> ApprovalRecord:
        """Approve or deny one pending approval record."""

        record = self.store.get_approval(approval_id)
        if record is None:
            raise NotFoundError(f"approval not found: {approval_id}")
        if record.status is not ApprovalStatus.PENDING:
            raise ConflictError(f"approval is already {record.status.value}")
        status = ApprovalStatus.APPROVED if approved else ApprovalStatus.DENIED
        now = _utc_now()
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
        task = self.store.get_task(record.task_id)
        if task is not None and task.status is TaskStatus.WAITING_APPROVAL:
            self.store.update_task(replace(task, status=TaskStatus.RUNNING, updated_at=now))
        verdict = "allowed" if approved else "denied"
        self._emit(
            record.task_id,
            "approval.resolved",
            f"Approval {verdict}: {record.tool_name}",
            {"approval_id": approval_id, "approved": approved, "reason": reason},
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
    # Worker loop
    # ------------------------------------------------------------------

    def _notify(self) -> None:
        if self._wake is not None:
            self._wake.set()

    async def _worker_loop(self) -> None:
        wake = self._wake
        assert wake is not None
        while True:
            task = self.store.next_queued_task()
            if task is None:
                wake.clear()
                if self._stopping:
                    return
                await wake.wait()
                continue
            if self._stopping:
                return
            run_task = asyncio.create_task(
                self._run_task(task.id),
                name=f"harnessdeck-control-task-{task.id}",
            )
            self._active_run = run_task
            self._active_task_id = task.id
            try:
                await run_task
            except asyncio.CancelledError:
                if self._stopping:
                    raise
                # The active task was cancelled by the owner; keep serving the queue.
            finally:
                if self._active_run is run_task:
                    self._active_run = None
                if self._active_task_id == task.id:
                    self._active_task_id = None

    async def _run_task(self, task_id: str) -> None:
        task = self.store.get_task(task_id)
        if task is None or task.status is not TaskStatus.QUEUED:
            return
        now = _utc_now()
        task = replace(task, status=TaskStatus.RUNNING, updated_at=now, error_code=None, error_message=None)
        self.store.update_task(task)
        self._current_task_id = task.id
        self._emit(task.id, "task.started", f"Running on {task.harness}", {"harness": task.harness})
        checkpoint_json = self.store.get_checkpoint_json(task.id)
        checkpoint = (
            Checkpoint(**json.loads(checkpoint_json)) if checkpoint_json is not None else None
        )
        resumed = checkpoint is not None
        try:
            outcome = await self._execute(task, checkpoint)
        except asyncio.CancelledError:
            latest = self.store.get_task(task.id) or task
            if task.id in self._cancel_requested:
                self._emit(task.id, "task.cancelled", "Task cancelled", {"code": "cancelled"})
                self.store.update_task(
                    replace(
                        latest,
                        status=TaskStatus.CANCELLED,
                        error_code="cancelled",
                        error_message="Cancelled by owner",
                        updated_at=_utc_now(),
                    )
                )
            else:
                self._emit(task.id, "task.failed", "Task interrupted", {"code": "control_interrupted"})
                self.store.update_task(
                    replace(
                        latest,
                        status=TaskStatus.FAILED,
                        error_code="control_interrupted",
                        error_message="Task was interrupted when Control stopped",
                        updated_at=_utc_now(),
                    )
                )
            raise
        except Exception as exc:
            code = getattr(exc, "code", None)
            error_code = str(code) if isinstance(code, str) and code else type(exc).__name__
            message = _bounded_error(exc)
            latest = self.store.get_task(task.id) or task
            self._emit(task.id, "task.failed", f"Task failed: {message}", {"code": error_code})
            self.store.update_task(
                replace(
                    latest,
                    status=TaskStatus.FAILED,
                    error_code=error_code,
                    error_message=message,
                    updated_at=_utc_now(),
                )
            )
            return
        finally:
            self._current_task_id = None
        now = _utc_now()
        if outcome.checkpoint is not None:
            self.store.save_checkpoint(
                task.id,
                json.dumps(asdict(outcome.checkpoint), sort_keys=True, default=str),
                outcome.native_session_id,
            )
            self._emit(
                task.id,
                "checkpoint.saved",
                "Checkpoint saved",
                {"native_session_id": outcome.native_session_id, "resumed": resumed},
            )
        elif outcome.native_session_id is not None:
            self.store.save_checkpoint(task.id, checkpoint_json, outcome.native_session_id)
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
            )
            self.store.update_task(updated)
        else:
            error_code = outcome.error_code or outcome.result.status
            error_message = outcome.error_message or "turn did not complete"
            updated = replace(
                latest,
                status=TaskStatus.FAILED,
                result_text=outcome.result.text or None,
                error_code=error_code,
                error_message=error_message,
                native_session_id=outcome.native_session_id or latest.native_session_id,
                total_tokens=latest.total_tokens + outcome.usage_total_tokens,
                cost_micros=latest.cost_micros + outcome.cost_micros,
                currency=outcome.currency or latest.currency,
                duration_ms=latest.duration_ms + outcome.duration_ms,
                updated_at=now,
            )
            self._emit(
                task.id,
                "task.failed",
                f"Task failed: {error_message}",
                {"code": error_code, "resumed": resumed},
            )
            self.store.update_task(updated)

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
            self._record_tool_event(task.id, event)

        return await self._executor.execute(
            request,
            approvals=self._handle_approval,
            tools=tools,
            checkpoint=checkpoint,
            on_tool_event=on_tool_event,
            config=config,
        )

    async def _handle_approval(self, request: ApprovalRequest) -> ApprovalResponse:
        task_id = self._current_task_id
        if task_id is None:
            return ApprovalResponse(
                request_id=request.request_id,
                approved=False,
                reason="no active Control task",
            )
        now = _utc_now()
        approval_id = uuid.uuid4().hex[:12]
        arguments = dict(request.arguments)
        record = ApprovalRecord(
            id=approval_id,
            task_id=task_id,
            request_id=request.request_id,
            tool_name=request.tool_name,
            arguments=arguments,
            reason=request.reason,
            status=ApprovalStatus.PENDING,
            created_at=now,
        )
        self.store.create_approval(record)
        task = self.store.get_task(task_id)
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
                )
            raise
        finally:
            self._pending_approvals.pop(approval_id, None)

    def _record_tool_event(self, task_id: str, event: ToolEvent) -> None:
        if event.phase is LifecyclePhase.STARTED:
            self._emit(
                task_id,
                "tool.started",
                f"Tool started: {event.name}",
                {"name": event.name, "arguments": dict(event.arguments or {})},
            )
        elif event.phase is LifecyclePhase.COMPLETED:
            self._emit(
                task_id,
                "tool.completed",
                f"Tool completed: {event.name}",
                {"name": event.name, "result": event.result},
            )
        else:
            self._emit(
                task_id,
                "tool.failed",
                f"Tool failed: {event.name}",
                {"name": event.name, "error": event.error},
            )

    def _emit(
        self,
        task_id: str,
        event_type: str,
        message: str,
        data: Mapping[str, Any],
    ) -> EventRecord:
        return self.store.add_event(task_id, event_type, message, data, _utc_now())


__all__ = ["ControlService"]
