"""Service tests for the Control queue, approvals, checkpoints, and recovery."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest

from harnessdeck_control import (
    ApprovalRecord,
    ApprovalStatus,
    ConflictError,
    ControlService,
    ExecutionOutcome,
    NotFoundError,
    SQLiteStore,
    Task,
    TaskRequest,
    TaskResult,
    TaskStatus,
    ValidationError,
)


def _service(tmp_path: Path) -> ControlService:
    return ControlService(tmp_path / "control.db")


def test_service_orders_harnesses_by_importance(tmp_path: Path) -> None:
    service = _service(tmp_path)
    assert service.harnesses() == (
        "claude",
        "codex",
        "deepseek",
        "openjiuwen",
        "openjiuwen-deep",
        "openjiuwen-persistent",
        "acp",
        "mock",
    )


def test_service_rejects_invalid_worker_count(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="workers"):
        ControlService(tmp_path / "bad.db", workers=0)
    with pytest.raises(ValidationError, match="workers"):
        ControlService(tmp_path / "bad.db", workers=33)


async def test_service_runs_task_saves_checkpoint_and_resumes(tmp_path: Path) -> None:
    service = _service(tmp_path)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(prompt="remember cobalt", harness="mock", workspace=str(tmp_path))
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert done.result_text == "Stored: cobalt"
        assert done.checkpoint_saved is True
        assert done.total_tokens > 0

        queued = await service.resume_task(task.id, prompt="recall")
        assert queued.status is TaskStatus.QUEUED
        resumed = await service.wait_for_task(task.id, timeout=10)
        assert resumed.status is TaskStatus.COMPLETED
        assert resumed.result_text == "Memory: cobalt"

        events = service.list_events(task_id=task.id)
        types = [event.type for event in events]
        assert "task.queued" in types
        assert "task.started" in types
        assert "checkpoint.saved" in types
        assert "task.completed" in types
        assert any(event.type == "task.queued" and event.data.get("resume") is True for event in events)
    finally:
        await service.stop()


async def test_service_waits_for_approval_and_allows_tool(tmp_path: Path) -> None:
    service = _service(tmp_path)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(
                prompt='tool:deploy {"approval": true, "target": "staging"}',
                harness="mock",
                workspace=str(tmp_path),
            )
        )
        approval = await service.wait_for_pending_approval(task.id, timeout=10)
        assert approval.tool_name == "deploy"
        assert approval.arguments["target"] == "staging"
        assert service.get_task(task.id).status is TaskStatus.WAITING_APPROVAL

        resolved = await service.resolve_approval(approval.id, approved=True, reason="looks good")
        assert resolved.status is ApprovalStatus.APPROVED
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert done.result_text is not None
        assert "Tool deploy completed" in done.result_text
        assert "deployed to staging" in done.result_text
        assert any(
            event.type == "approval.requested" for event in service.list_events(task_id=task.id)
        )
        assert any(
            event.type == "approval.resolved" for event in service.list_events(task_id=task.id)
        )
    finally:
        await service.stop()


async def test_service_runs_waiting_approvals_concurrently(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db", workers=2)
    await service.start()
    try:
        first = await service.submit(
            TaskRequest(
                prompt='tool:deploy {"approval": true, "target": "staging"}',
                harness="mock",
                workspace=str(tmp_path),
                title="staging deploy",
            )
        )
        second = await service.submit(
            TaskRequest(
                prompt='tool:deploy {"approval": true, "target": "production"}',
                harness="mock",
                workspace=str(tmp_path),
                title="production deploy",
            )
        )
        pending: list[ApprovalRecord] = []
        for _ in range(200):
            pending = service.list_approvals(status=ApprovalStatus.PENDING)
            if len(pending) == 2:
                break
            await asyncio.sleep(0.02)
        assert {item.task_id for item in pending} == {first.id, second.id}
        assert service.get_task(first.id).status is TaskStatus.WAITING_APPROVAL
        assert service.get_task(second.id).status is TaskStatus.WAITING_APPROVAL

        for approval in pending:
            await service.resolve_approval(approval.id, approved=True, reason="ok")
        done_first = await service.wait_for_task(first.id, timeout=10)
        done_second = await service.wait_for_task(second.id, timeout=10)
        assert done_first.status is TaskStatus.COMPLETED
        assert done_second.status is TaskStatus.COMPLETED
    finally:
        await service.stop()


async def test_service_denied_approval_does_not_run_tool(tmp_path: Path) -> None:
    service = _service(tmp_path)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(
                prompt='tool:deploy {"approval": true, "target": "production"}',
                harness="mock",
                workspace=str(tmp_path),
            )
        )
        approval = await service.wait_for_pending_approval(task.id, timeout=10)
        resolved = await service.resolve_approval(approval.id, approved=False, reason="not today")
        assert resolved.status is ApprovalStatus.DENIED
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert done.result_text is not None
        assert "Tool denied: deploy" in done.result_text
        assert "not today" in done.result_text
        assert not any(
            event.type == "tool.completed" for event in service.list_events(task_id=task.id)
        )
        assert any(event.type == "tool.failed" for event in service.list_events(task_id=task.id))
    finally:
        await service.stop()


async def test_service_validates_submissions_and_resume(tmp_path: Path) -> None:
    service = _service(tmp_path)
    with pytest.raises(ValidationError, match="unknown harness"):
        await service.submit(TaskRequest(prompt="hi", harness="missing", workspace=str(tmp_path)))
    with pytest.raises(ValidationError, match="workspace does not exist"):
        await service.submit(
            TaskRequest(prompt="hi", harness="mock", workspace=str(tmp_path / "missing"))
        )
    task = await service.submit(
        TaskRequest(prompt="hello", harness="mock", workspace=str(tmp_path))
    )
    with pytest.raises(ConflictError, match="no saved checkpoint"):
        await service.resume_task(task.id)
    assert [item.id for item in service.list_tasks()] == [task.id]


def test_service_recovers_interrupted_tasks_and_expired_approvals(tmp_path: Path) -> None:
    db_path = tmp_path / "control.db"
    store = SQLiteStore(db_path)
    now = "2026-12-27T00:00:00+00:00"
    store.create_task(
        Task(
            id="task-1",
            title="Interrupted task",
            prompt="hello",
            harness="mock",
            workspace=str(tmp_path),
            instructions="",
            status=TaskStatus.RUNNING,
            created_at=now,
            updated_at=now,
        )
    )
    store.create_approval(
        ApprovalRecord(
            id="approval-1",
            task_id="task-1",
            request_id="req-1",
            tool_name="deploy",
            arguments={"target": "staging"},
            status=ApprovalStatus.PENDING,
            created_at=now,
        )
    )

    service = ControlService(db_path)

    recovered = service.get_task("task-1")
    assert recovered.status is TaskStatus.FAILED
    assert recovered.error_code == "control_interrupted"
    approvals = service.list_approvals()
    assert len(approvals) == 1
    assert approvals[0].status is ApprovalStatus.EXPIRED
    assert service.recovered == (1, 1)


async def test_priority_queue_claims_highest_priority_first(tmp_path: Path) -> None:
    service = _service(tmp_path)
    low = await service.submit(
        TaskRequest(prompt="low", harness="mock", workspace=str(tmp_path), priority=-10)
    )
    normal = await service.submit(
        TaskRequest(prompt="normal", harness="mock", workspace=str(tmp_path), priority=0)
    )
    high = await service.submit(
        TaskRequest(prompt="high", harness="mock", workspace=str(tmp_path), priority=10)
    )
    claimed: list[str] = []
    for _ in range(3):
        task = service.store.claim_next_queued("2026-12-27T00:00:00+00:00")
        assert task is not None
        claimed.append(task.id)
    assert claimed == [high.id, normal.id, low.id]


async def test_service_event_listener_receives_events(tmp_path: Path) -> None:
    service = _service(tmp_path)
    seen = []
    listener = seen.append
    service.add_event_listener(listener)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(prompt="hello listener", harness="mock", workspace=str(tmp_path))
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert any(event.type == "task.completed" for event in seen)
        service.remove_event_listener(listener)
        count_before = len(seen)
        service._emit(task.id, "test.after_remove", "ignored", {})
        assert len(seen) == count_before
    finally:
        await service.stop()


async def test_task_retries_until_success(tmp_path: Path) -> None:
    service = _service(tmp_path)
    calls = 0

    async def fake_execute(request: TaskRequest, **kwargs: object) -> ExecutionOutcome:
        nonlocal calls
        _ = kwargs
        calls += 1
        if calls == 1:
            raise RuntimeError("temporary failure")
        return ExecutionOutcome(
            result=TaskResult(harness=request.harness, status="completed", text="recovered"),
            native_session_id="native-1",
            checkpoint=None,
            usage_total_tokens=3,
            cost_micros=0,
            currency=None,
            duration_ms=5,
        )

    service._executor.execute = fake_execute  # type: ignore[method-assign]
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(
                prompt="flaky",
                harness="mock",
                workspace=str(tmp_path),
                max_attempts=3,
            )
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert done.result_text == "recovered"
        assert done.attempt == 2
        assert done.max_attempts == 3
        types = [event.type for event in service.list_events(task_id=task.id)]
        assert types.count("task.started") == 2
        assert types.count("task.retrying") == 1
        assert "task.completed" in types
    finally:
        await service.stop()


async def test_task_fails_after_max_attempts(tmp_path: Path) -> None:
    service = _service(tmp_path)
    calls = 0

    async def fake_execute(request: TaskRequest, **kwargs: object) -> ExecutionOutcome:
        nonlocal calls
        _ = request, kwargs
        calls += 1
        raise RuntimeError("still broken")

    service._executor.execute = fake_execute  # type: ignore[method-assign]
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(
                prompt="always fails",
                harness="mock",
                workspace=str(tmp_path),
                max_attempts=2,
            )
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.FAILED
        assert done.attempt == 2
        assert done.error_code == "RuntimeError"
        assert done.error_message == "still broken"
        types = [event.type for event in service.list_events(task_id=task.id)]
        assert types.count("task.started") == 2
        assert types.count("task.retrying") == 1
        assert types.count("task.failed") == 1
        failed = [e for e in service.list_events(task_id=task.id) if e.type == "task.failed"]
        assert failed[-1].data.get("attempt") == 2
        assert failed[-1].data.get("max_attempts") == 2
    finally:
        await service.stop()


async def test_service_cancels_queued_task(tmp_path: Path) -> None:
    service = _service(tmp_path)
    task = await service.submit(
        TaskRequest(prompt="hello", harness="mock", workspace=str(tmp_path))
    )
    cancelled = await service.cancel_task(task.id)
    assert cancelled.status is TaskStatus.CANCELLED
    assert cancelled.error_code == "cancelled"
    assert any(event.type == "task.cancelled" for event in service.list_events(task_id=task.id))
    with pytest.raises(ConflictError, match="already cancelled"):
        await service.cancel_task(task.id)


async def test_service_cancels_waiting_approval_and_continues_queue(tmp_path: Path) -> None:
    service = _service(tmp_path)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(
                prompt='tool:deploy {"approval": true, "target": "staging"}',
                harness="mock",
                workspace=str(tmp_path),
            )
        )
        approval = await service.wait_for_pending_approval(task.id, timeout=10)
        cancelled = await service.cancel_task(task.id)
        assert cancelled.status is TaskStatus.CANCELLED
        assert cancelled.error_code == "cancelled"
        approvals = service.list_approvals(task_id=task.id)
        assert approvals[0].id == approval.id
        assert approvals[0].status is ApprovalStatus.EXPIRED
        with pytest.raises(ConflictError, match="already expired"):
            await service.resolve_approval(approval.id, approved=True)

        next_task = await service.submit(
            TaskRequest(prompt="hello after cancel", harness="mock", workspace=str(tmp_path))
        )
        done = await service.wait_for_task(next_task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert done.result_text == "Echo: hello after cancel"
    finally:
        await service.stop()


def test_store_roundtrips_cost_fields_and_migrates_old_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "control.db"
    connection = sqlite3.connect(db_path)
    connection.execute(
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            prompt TEXT NOT NULL,
            harness TEXT NOT NULL,
            workspace TEXT NOT NULL,
            instructions TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            result_text TEXT,
            error_code TEXT,
            error_message TEXT,
            native_session_id TEXT,
            checkpoint_json TEXT,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            duration_ms INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    connection.commit()
    connection.close()

    store = SQLiteStore(db_path)
    now = "2026-12-27T00:00:00+00:00"
    task = Task(
        id="cost-task",
        title="Cost task",
        prompt="hello",
        harness="mock",
        workspace=str(tmp_path),
        instructions="",
        status=TaskStatus.COMPLETED,
        created_at=now,
        updated_at=now,
        cost_micros=125_000,
        currency="USD",
    )
    store.create_task(task)
    loaded = store.get_task("cost-task")
    assert loaded is not None
    assert loaded.cost_micros == 125_000
    assert loaded.currency == "USD"


def test_service_rejects_resolving_unknown_or_resolved_approval(tmp_path: Path) -> None:
    service = _service(tmp_path)

    async def _check() -> None:
        with pytest.raises(NotFoundError, match="approval not found"):
            await service.resolve_approval("missing", approved=True)
        store = service.store
        now = "2026-12-27T00:00:00+00:00"
        store.create_task(
            Task(
                id="t1",
                title="t",
                prompt="p",
                harness="mock",
                workspace=str(tmp_path),
                instructions="",
                status=TaskStatus.RUNNING,
                created_at=now,
                updated_at=now,
            )
        )
        store.create_approval(
            ApprovalRecord(
                id="a1",
                task_id="t1",
                request_id="r1",
                tool_name="deploy",
                arguments={},
                status=ApprovalStatus.DENIED,
                created_at=now,
            )
        )
        with pytest.raises(ConflictError, match="already denied"):
            await service.resolve_approval("a1", approved=True)

    asyncio.run(_check())
