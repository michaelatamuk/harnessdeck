"""Tests for Control plugins/profiles, delivery receipts, and metrics."""

from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck_control import (
    BaseControlPlugin,
    ConflictError,
    ControlPlugin,
    ControlProfile,
    ControlService,
    DeliveryStatus,
    TaskRequest,
    TaskStatus,
    ValidationError,
    load_plugin,
)


class RecordingPlugin(BaseControlPlugin):
    name = "recording"

    def __init__(self) -> None:
        self.started: list[ControlService] = []
        self.stopped: list[ControlService] = []
        self.events: list[object] = []

    def on_start(self, service: ControlService) -> None:
        self.started.append(service)
        service.add_event_listener(self.events.append)

    def on_stop(self, service: ControlService) -> None:
        self.stopped.append(service)
        service.remove_event_listener(self.events.append)


class FailingPlugin(BaseControlPlugin):
    name = "failing"

    def on_start(self, service: ControlService) -> None:
        _ = service
        raise RuntimeError("plugin failed to start")


async def test_plugins_and_profiles_have_typed_lifecycle(tmp_path: Path) -> None:
    plugin = RecordingPlugin()
    assert isinstance(plugin, ControlPlugin)
    profile = ControlProfile(name="test-profile", plugins=(plugin,))
    service = ControlService(tmp_path / "plugins.db", profile=profile, workers=1)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(prompt="hello plugin", harness="mock", workspace=str(tmp_path))
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        assert plugin.started == [service]
        assert any(getattr(event, "type", None) == "task.completed" for event in plugin.events)
    finally:
        await service.stop()
    assert plugin.stopped == [service]


async def test_plugin_start_failure_rolls_back_started_plugins(tmp_path: Path) -> None:
    plugin = RecordingPlugin()
    profile = ControlProfile(name="broken", plugins=(plugin, FailingPlugin()))
    service = ControlService(tmp_path / "broken.db", profile=profile)
    with pytest.raises(RuntimeError, match="plugin failed to start"):
        await service.start()
    assert plugin.stopped == [service]
    assert service._worker_tasks == []


async def test_plugin_validation_and_loader_errors(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="duplicate plugin name"):
        ControlProfile(name="dup", plugins=(RecordingPlugin(), RecordingPlugin()))
    service = ControlService(tmp_path / "dup.db")
    with pytest.raises(ValidationError, match="duplicate plugin name"):
        ControlService(
            tmp_path / "dup.db",
            plugins=(RecordingPlugin(), RecordingPlugin()),
        )
    _ = service
    with pytest.raises(ValidationError, match="module:attribute"):
        load_plugin("missing-colon")
    with pytest.raises(ValidationError, match="could not import"):
        load_plugin("no_such_plugin_module_xyz:Plugin")
    with pytest.raises(ValidationError, match="not found"):
        load_plugin("json:does_not_exist")


async def test_delivery_receipts_are_separate_from_task_execution(tmp_path: Path) -> None:
    service = ControlService(tmp_path / "deliveries.db", workers=1)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(prompt="hello delivery", harness="mock", workspace=str(tmp_path))
        )
        done = await service.wait_for_task(task.id, timeout=10)
        assert done.status is TaskStatus.COMPLETED
        deliveries = service.list_deliveries(task_id=task.id)
        assert len(deliveries) == 1
        first = deliveries[0]
        assert first.kind == "result"
        assert first.status is DeliveryStatus.PENDING
        assert first.attempt == 1
        assert first.payload["text"] == "Echo: hello delivery"

        metrics = service.metrics()
        assert metrics["tasks"]["total"] == 1
        assert metrics["tasks"]["by_status"] == {"completed": 1}
        assert metrics["tasks"]["total_tokens"] > 0
        assert metrics["deliveries"] == {"pending": 1}

        delivered = await service.ack_delivery(first.id, receipt="chat-message-42")
        assert delivered.status is DeliveryStatus.DELIVERED
        assert delivered.receipt == "chat-message-42"
        assert delivered.delivered_at is not None
        with pytest.raises(ConflictError, match="already delivered"):
            await service.ack_delivery(first.id)

        second_task = await service.submit(
            TaskRequest(prompt="hello failure", harness="mock", workspace=str(tmp_path))
        )
        await service.wait_for_task(second_task.id, timeout=10)
        second = service.list_deliveries(task_id=second_task.id)[0]
        failed = await service.fail_delivery(second.id, reason="channel unavailable")
        assert failed.status is DeliveryStatus.FAILED
        assert failed.failure_reason == "channel unavailable"
        with pytest.raises(ConflictError, match="retry"):
            await service.ack_delivery(second.id)
        retried = await service.retry_delivery(second.id)
        assert retried.status is DeliveryStatus.PENDING
        acked = await service.ack_delivery(second.id, receipt="ok")
        assert acked.status is DeliveryStatus.DELIVERED

        # Delivery operations never re-run the agent task.
        attempts = service.list_events(task_id=second_task.id)
        started = [event for event in attempts if event.type == "task.started"]
        assert len(started) == 1
        metrics = service.metrics()
        assert metrics["deliveries"] == {"delivered": 2}
    finally:
        await service.stop()
