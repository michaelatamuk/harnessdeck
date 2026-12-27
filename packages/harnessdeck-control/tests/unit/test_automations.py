"""Service tests for schedules and webhook triggers."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from harnessdeck_control import (
    ConflictError,
    ControlService,
    NotFoundError,
    ScheduleRequest,
    TaskStatus,
    ValidationError,
    WebhookRequest,
)


async def test_schedule_runs_due_task_and_can_be_paused_and_triggered(tmp_path: Path) -> None:
    service = ControlService(
        tmp_path / "control.db",
        workers=1,
        scheduler_poll_seconds=0.02,
    )
    await service.start()
    try:
        schedule = await service.create_schedule(
            ScheduleRequest(
                name="scheduled hello",
                prompt="hello scheduled",
                interval_seconds=0.2,
                harness="mock",
                workspace=str(tmp_path),
            )
        )
        assert schedule.enabled is True
        assert schedule.name == "scheduled hello"

        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5
        tasks = []
        while loop.time() < deadline:
            tasks = service.list_tasks()
            if tasks:
                break
            await asyncio.sleep(0.02)
        assert tasks, "schedule did not enqueue a task"
        paused = await service.set_schedule_enabled(schedule.id, False)
        assert paused.enabled is False
        first = await service.wait_for_task(tasks[0].id, timeout=10)
        assert first.status is TaskStatus.COMPLETED
        assert first.result_text == "Echo: hello scheduled"
        queued = [e for e in service.list_events(task_id=first.id) if e.type == "task.queued"]
        assert queued and queued[0].data.get("source") == "schedule"
        assert queued[0].data.get("schedule_id") == schedule.id

        await asyncio.sleep(0.15)
        count = len(service.list_tasks())
        await asyncio.sleep(0.3)
        assert len(service.list_tasks()) == count

        manual = await service.run_schedule_now(schedule.id)
        manual_done = await service.wait_for_task(manual.id, timeout=10)
        assert manual_done.status is TaskStatus.COMPLETED
        latest = service.get_schedule(schedule.id)
        assert latest.last_task_id == manual.id
        assert latest.last_run_at is not None

        await service.delete_schedule(schedule.id)
        with pytest.raises(NotFoundError, match="schedule not found"):
            service.get_schedule(schedule.id)
    finally:
        await service.stop()


async def test_webhook_triggers_task_with_payload_and_enforces_enabled(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db", workers=1)
    await service.start()
    try:
        webhook = await service.create_webhook(
            WebhookRequest(
                name="ticket hook",
                prompt="Handle this support ticket.",
                harness="mock",
                workspace=str(tmp_path),
            )
        )
        assert len(webhook.id) == 20

        task = await service.trigger_webhook(webhook.id, {"ticket": "TCK-1042"})
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert done.title == "ticket hook"
        assert done.result_text is not None
        assert "Handle this support ticket." in done.result_text
        assert "TCK-1042" in done.result_text
        queued = [e for e in service.list_events(task_id=task.id) if e.type == "task.queued"]
        assert queued and queued[0].data.get("source") == "webhook"
        assert queued[0].data.get("webhook_id") == webhook.id

        latest = service.get_webhook(webhook.id)
        assert latest.last_task_id == task.id
        assert latest.last_triggered_at is not None

        disabled = await service.set_webhook_enabled(webhook.id, False)
        assert disabled.enabled is False
        with pytest.raises(ConflictError, match="disabled"):
            await service.trigger_webhook(webhook.id, {"ticket": "TCK-1043"})

        await service.set_webhook_enabled(webhook.id, True)
        again = await service.trigger_webhook(webhook.id)
        again_done = await service.wait_for_task(again.id, timeout=10)
        assert again_done.status is TaskStatus.COMPLETED
        assert again_done.result_text == "Echo: Handle this support ticket."

        await service.delete_webhook(webhook.id)
        with pytest.raises(NotFoundError, match="webhook not found"):
            service.get_webhook(webhook.id)
    finally:
        await service.stop()


async def test_automation_validation(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "control.db")
    with pytest.raises(ValueError, match="interval_seconds"):
        ScheduleRequest(prompt="hello", interval_seconds=0)
    with pytest.raises(ValueError, match="prompt"):
        WebhookRequest(prompt="  ")
    with pytest.raises(ValidationError, match="unknown harness"):
        await service.create_schedule(
            ScheduleRequest(
                prompt="hello",
                interval_seconds=10,
                harness="missing",
                workspace=str(tmp_path),
            )
        )
    with pytest.raises(ValidationError, match="workspace does not exist"):
        await service.create_webhook(
            WebhookRequest(
                prompt="hello",
                harness="mock",
                workspace=str(tmp_path / "missing"),
            )
        )
