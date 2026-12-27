"""Service tests for the Control queue, approvals, checkpoints, and recovery."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from harnessdeck_control import (
    ApprovalRecord,
    ApprovalStatus,
    ConflictError,
    ControlService,
    NotFoundError,
    SQLiteStore,
    Task,
    TaskRequest,
    TaskStatus,
    ValidationError,
)


def _service(tmp_path: Path) -> ControlService:
    return ControlService(tmp_path / "control.db")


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
