"""Durability tests: idempotency, attempt binding, checkpoints, and tool outcomes."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest
from harnessdeck import LifecyclePhase, ToolEvent

from harnessdeck_control import (
    ApprovalStatus,
    ConflictError,
    ControlService,
    SQLiteStore,
    Task,
    TaskRequest,
    TaskStatus,
    ValidationError,
)


async def test_idempotent_submit_replays_task_and_rejects_different_payload(
    tmp_path: Path,
) -> None:
    service = ControlService(tmp_path / "control.db")
    request = TaskRequest(prompt="hello idempotent", harness="mock", workspace=str(tmp_path))

    first = await service.submit(request, idempotency_key="submit-1")
    second = await service.submit(request, idempotency_key="submit-1")
    assert second.id == first.id
    assert len(service.list_tasks()) == 1
    queued = [e for e in service.list_events(task_id=first.id) if e.type == "task.queued"]
    assert len(queued) == 1
    assert queued[0].data.get("attempt") == 1

    with pytest.raises(ConflictError, match="idempotency key"):
        await service.submit(
            TaskRequest(prompt="different payload", harness="mock", workspace=str(tmp_path)),
            idempotency_key="submit-1",
        )
    with pytest.raises(ValidationError, match="idempotency_key"):
        await service.submit(request, idempotency_key="   ")


def test_concurrent_idempotent_submissions_create_one_task(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "race.db")
    request = TaskRequest(prompt="race", harness="mock", workspace=str(tmp_path))

    def submit_once(_: int) -> str:
        return asyncio.run(service.submit(request, idempotency_key="race-key")).id

    with ThreadPoolExecutor(max_workers=8) as pool:
        task_ids = list(pool.map(submit_once, range(16)))
    assert len(set(task_ids)) == 1
    assert len(service.list_tasks()) == 1
    assert len(service.list_events(task_id=task_ids[0])) == 1


async def test_cancel_task_checks_expected_attempt(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db")
    task = await service.submit(
        TaskRequest(prompt="hello", harness="mock", workspace=str(tmp_path))
    )

    with pytest.raises(ConflictError, match="attempt mismatch"):
        await service.cancel_task(task.id, expected_attempt=2)
    cancelled = await service.cancel_task(task.id, expected_attempt=1)
    assert cancelled.status is TaskStatus.CANCELLED
    events = service.list_events(task_id=task.id)
    assert any(event.type == "task.cancelled" and event.data.get("attempt") == 1 for event in events)


async def test_approval_is_bound_to_exact_attempt(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db")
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
        assert approval.attempt == 1
        assert approval.action_fingerprint

        current = service.get_task(task.id)
        service.store.update_task(replace(current, attempt=2, updated_at=current.updated_at))
        with pytest.raises(ConflictError, match="continuation_unavailable"):
            await service.resolve_approval(approval.id, approved=True, reason="too late")

        expired = service.store.get_approval(approval.id)
        assert expired is not None
        assert expired.status is ApprovalStatus.EXPIRED
        assert expired.resolution_reason == "continuation_unavailable"
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}
    finally:
        await service.stop()


async def test_approval_fingerprint_rejects_changed_action(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db")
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
        current = service.get_task(task.id)
        service.store.update_task(
            replace(current, instructions="changed instructions", updated_at=current.updated_at)
        )
        with pytest.raises(ConflictError, match="continuation_unavailable"):
            await service.resolve_approval(approval.id, approved=True)
        expired = service.store.get_approval(approval.id)
        assert expired is not None
        assert expired.status is ApprovalStatus.EXPIRED
        assert expired.resolution_reason == "continuation_unavailable"
        await service.wait_for_task(task.id, timeout=10)
    finally:
        await service.stop()


async def test_checkpoint_validation_rejects_changed_task_config(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db")
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(prompt="remember cobalt", harness="mock", workspace=str(tmp_path))
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert done.checkpoint_saved is True
        assert done.checkpoint_fingerprint

        mutated = replace(done, instructions="different instructions", updated_at=done.updated_at)
        service.store.update_task(mutated)
        with pytest.raises(ConflictError, match="continuation_unavailable"):
            await service.resume_task(task.id, prompt="recall")
    finally:
        await service.stop()


async def test_checkpoint_validation_rejects_corrupt_checkpoint(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db")
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(prompt="remember cobalt", harness="mock", workspace=str(tmp_path))
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.checkpoint_saved is True
        service.store.save_checkpoint(
            task.id,
            "{not valid json",
            done.native_session_id,
            checkpoint_fingerprint=done.checkpoint_fingerprint,
        )
        with pytest.raises(ConflictError, match="continuation_unavailable"):
            await service.resume_task(task.id, prompt="recall")
    finally:
        await service.stop()


async def test_open_tool_call_marks_unknown_outcome_and_skips_retry(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db", workers=1)
    calls = 0

    async def fake_execute(request: TaskRequest, **kwargs: object) -> object:
        nonlocal calls
        _ = request
        calls += 1
        on_tool_event = kwargs["on_tool_event"]
        assert callable(on_tool_event)
        on_tool_event(
            ToolEvent(
                tool_call_id="call-1",
                name="deploy",
                phase=LifecyclePhase.STARTED,
                arguments={"target": "production"},
            )
        )
        raise RuntimeError("connection lost while tool was running")

    service._executor.execute = fake_execute  # type: ignore[method-assign]
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(
                prompt="deploy to production",
                harness="mock",
                workspace=str(tmp_path),
                max_attempts=3,
            )
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.FAILED
        assert done.error_code == "tool_outcome_unknown"
        assert done.attempt == 1
        assert calls == 1
        events = service.list_events(task_id=task.id)
        assert any(event.type == "tool.outcome_unknown" for event in events)
        assert not any(event.type == "task.retrying" for event in events)
    finally:
        await service.stop()


def test_recovery_marks_inflight_tool_call_as_unknown_outcome(tmp_path: Path) -> None:
    db_path = tmp_path / "control.db"
    store = SQLiteStore(db_path)
    now = "2026-12-27T00:00:00+00:00"
    store.create_task(
        Task(
            id="task-unknown",
            title="Interrupted tool task",
            prompt="deploy",
            harness="mock",
            workspace=str(tmp_path),
            instructions="",
            status=TaskStatus.RUNNING,
            created_at=now,
            updated_at=now,
        )
    )
    store.add_event(
        "task-unknown",
        "tool.started",
        "Tool started: deploy",
        {"name": "deploy", "tool_call_id": "call-1", "attempt": 1},
        now,
    )

    service = ControlService(db_path)
    recovered = service.get_task("task-unknown")
    assert recovered.status is TaskStatus.FAILED
    assert recovered.error_code == "tool_outcome_unknown"
    assert "verify their outcome" in (recovered.error_message or "")
    events = service.list_events(task_id="task-unknown")
    unknown = [event for event in events if event.type == "tool.outcome_unknown"]
    assert len(unknown) == 1
    assert unknown[0].data.get("tools") == ["deploy"]
    assert unknown[0].data.get("tool_call_ids") == ["call-1"]
    assert service.recovered == (1, 0)
