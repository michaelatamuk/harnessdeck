"""Unit tests for the openJiuwen Runner lease and process-global ownership."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest

import harnessdeck.harnesses.openjiuwen.support.runner_lease as lease_module
from harnessdeck import HarnessTurnError
from harnessdeck.harnesses.openjiuwen.support.logging import OpenJiuwenLogging
from harnessdeck.harnesses.openjiuwen.support.runner_lease import (
    OpenJiuwenRunnerLease as Lease,
)


class _FakeRunner:
    def __init__(self) -> None:
        self.start_calls = 0
        self.stop_calls = 0
        self.start_result = True
        self.start_error: Exception | None = None
        self.stop_error: Exception | None = None
        self.root_task_group: Any = None
        self.start_gate: asyncio.Event | None = None

    def get_root_task_group(self) -> Any:
        return self.root_task_group

    async def start(self) -> bool:
        self.start_calls += 1
        if self.start_gate is not None:
            await self.start_gate.wait()
        if self.start_error is not None:
            raise self.start_error
        if self.start_result:
            self.root_task_group = object()
        return self.start_result

    async def stop(self) -> bool:
        self.stop_calls += 1
        if self.stop_error is not None:
            raise self.stop_error
        self.root_task_group = None
        return True


@pytest.fixture
def lease() -> Iterator[type[Lease]]:
    saved = (Lease._loop, Lease._lock, Lease._count, Lease._owned, Lease._logging_snapshot)
    Lease._loop = None
    Lease._lock = None
    Lease._count = 0
    Lease._owned = False
    Lease._logging_snapshot = None
    try:
        yield Lease
    finally:
        Lease._loop, Lease._lock, Lease._count, Lease._owned, Lease._logging_snapshot = saved


def _install(monkeypatch: pytest.MonkeyPatch) -> tuple[_FakeRunner, list[tuple[str, Any]]]:
    runner = _FakeRunner()
    log_events: list[tuple[str, Any]] = []

    def _apply(cls: Any, **kwargs: Any) -> dict[str, Any]:
        log_events.append(("apply", kwargs))
        return {"snapshot": True}

    def _restore(cls: Any, snapshot: Any) -> None:
        log_events.append(("restore", snapshot))

    monkeypatch.setattr(lease_module, "load_openjiuwen_sdk", lambda: {"Runner": runner})
    monkeypatch.setattr(OpenJiuwenLogging, "apply", classmethod(_apply))
    monkeypatch.setattr(OpenJiuwenLogging, "restore", classmethod(_restore))
    return runner, log_events


async def test_lease_starts_once_and_stops_after_last_release(
    lease: type[Lease], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, log_events = _install(monkeypatch)
    await lease.acquire(console_logs=False, log_dir="logs-dir")
    await lease.acquire(console_logs=True, log_dir=None)
    assert runner.start_calls == 1
    assert log_events == [("apply", {"console_logs": False, "log_dir": "logs-dir"})]

    await lease.release()
    assert runner.stop_calls == 0
    assert log_events[-1][0] == "apply"

    await lease.release()
    assert runner.stop_calls == 1
    assert log_events[-1] == ("restore", {"snapshot": True})
    assert lease._count == 0
    assert lease._owned is False


async def test_lease_wraps_start_false_and_cleans_up_logging(
    lease: type[Lease], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, log_events = _install(monkeypatch)
    runner.start_result = False
    with pytest.raises(HarnessTurnError) as excinfo:
        await lease.acquire()
    assert excinfo.value.code == "openjiuwen_runner_start_failed"
    assert excinfo.value.category == "startup"
    assert runner.start_calls == 1
    assert log_events[-1][0] == "restore"
    assert lease._count == 0
    assert lease._owned is False

    runner.start_result = True
    await lease.acquire()
    assert runner.start_calls == 2
    await lease.release()
    assert runner.stop_calls == 1


async def test_lease_wraps_start_exception(
    lease: type[Lease], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, log_events = _install(monkeypatch)
    runner.start_error = RuntimeError("start exploded")
    with pytest.raises(HarnessTurnError) as excinfo:
        await lease.acquire()
    assert excinfo.value.code == "openjiuwen_runner_start_failed"
    assert "start exploded" not in excinfo.value.message
    assert log_events[-1][0] == "restore"
    assert lease._count == 0


async def test_lease_cancellation_during_acquire_restores_logging(
    lease: type[Lease], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, log_events = _install(monkeypatch)
    runner.start_gate = asyncio.Event()
    task = asyncio.create_task(lease.acquire())
    for _ in range(100):
        if runner.start_calls == 1:
            break
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert log_events[-1][0] == "restore"
    assert lease._count == 0
    assert lease._owned is False

    runner.start_gate = None
    await lease.acquire()
    assert runner.start_calls == 2
    await lease.release()
    assert runner.stop_calls == 1


async def test_lease_shares_external_runner_without_stopping_it(
    lease: type[Lease], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, log_events = _install(monkeypatch)
    external = object()
    runner.root_task_group = external
    await lease.acquire()
    await lease.acquire()
    await lease.release()
    await lease.release()
    assert runner.start_calls == 0
    assert runner.stop_calls == 0
    assert runner.root_task_group is external
    assert log_events[-1][0] == "restore"


async def test_lease_restores_logging_even_if_stop_raises(
    lease: type[Lease], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, log_events = _install(monkeypatch)
    await lease.acquire()
    runner.stop_error = RuntimeError("stop failed")
    with pytest.raises(RuntimeError, match="stop failed"):
        await lease.release()
    assert log_events[-1] == ("restore", {"snapshot": True})
    assert lease._count == 0
    assert lease._owned is False


def test_lease_resets_between_event_loops(monkeypatch: pytest.MonkeyPatch) -> None:
    saved = (Lease._loop, Lease._lock, Lease._count, Lease._owned, Lease._logging_snapshot)
    Lease._loop = None
    Lease._lock = None
    Lease._count = 0
    Lease._owned = False
    Lease._logging_snapshot = None
    runner, _ = _install(monkeypatch)

    async def _cycle() -> None:
        await Lease.acquire()
        await Lease.release()

    try:
        asyncio.run(_cycle())
        asyncio.run(_cycle())
        assert runner.start_calls == 2
        assert runner.stop_calls == 2
    finally:
        Lease._loop, Lease._lock, Lease._count, Lease._owned, Lease._logging_snapshot = saved


def test_atexit_best_effort_stops_owned_runner(
    lease: type[Lease], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, log_events = _install(monkeypatch)

    async def _leak() -> None:
        await Lease.acquire()

    asyncio.run(_leak())
    assert Lease._count == 1
    lease._best_effort_stop()
    assert runner.stop_calls == 1
    assert log_events[-1] == ("restore", {"snapshot": True})
    assert Lease._count == 0
    assert Lease._owned is False

    lease._best_effort_stop()
    assert runner.stop_calls == 1
