"""Pause/resume and unsupported-operation conformance checks."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from ...core import (
    AbortMode,
    Capability,
    DeliveryMode,
    HarnessInput,
    HarnessState,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    StateError,
    TurnPhase,
    UnsupportedCapabilityError,
)
from ..assertions import (
    assert_harness_state,
    assert_turn_invariants,
    collect_turn,
    terminal_of,
)
from ..conformance import ConformanceProfile


async def _expect(exc_type: type[BaseException], call: Callable[[], Awaitable[object]]) -> None:
    try:
        await call()
    except exc_type:
        return
    raise AssertionError(f"expected {exc_type.__name__}")


async def _wait_running(harness: object, timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if getattr(harness, "state", None) is HarnessState.RUNNING:
            return
        await asyncio.sleep(0.005)
    raise AssertionError("timed out waiting for harness to enter RUNNING")


async def _wait_first_delta(seen: list[object], timeout: float = 20.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if any(
            isinstance(item.payload, OutputEvent)  # type: ignore[attr-defined]
            and item.payload.channel is OutputChannel.ANSWER  # type: ignore[attr-defined]
            and item.payload.operation is OutputOperation.DELTA  # type: ignore[attr-defined]
            for item in seen
        ):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for the first streamed answer delta")


async def check_operations_fail_loudly_when_unavailable(profile: ConformanceProfile) -> None:
    """Unsupported operations or invalid idle operations raise clear errors."""

    scenario = profile.scenario("plain")
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        if harness.info.supports(Capability.PAUSE_RESUME):
            await _expect(StateError, harness.pause)
            await _expect(StateError, harness.resume)
        else:
            await _expect(UnsupportedCapabilityError, harness.pause)
            await _expect(UnsupportedCapabilityError, harness.resume)
        if harness.info.supports(Capability.GRACEFUL_ABORT):
            await _expect(StateError, harness.abort)
        else:
            await _expect(UnsupportedCapabilityError, harness.abort)
        if harness.info.supports(Capability.STEER):
            await _expect(
                StateError,
                lambda: harness.send(
                    HarnessInput("steer with no active turn"), mode=DeliveryMode.STEER
                ),
            )
    finally:
        await harness.stop()


async def check_pause_resume_suspends_and_continues(profile: ConformanceProfile) -> None:
    """When advertised, pause stops event emission and resume completes the turn."""

    scenario = profile.scenario("slow")
    if not scenario.adapter.info.supports(Capability.PAUSE_RESUME):
        return
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        seen: list[object] = []

        async def _collect() -> list[object]:
            async for envelope in harness.turn_events(receipt.turn_id):
                seen.append(envelope)
            return seen

        collecting = asyncio.create_task(_collect())
        await _wait_first_delta(seen)
        await harness.pause()
        assert_harness_state(harness, HarnessState.PAUSED)
        await asyncio.sleep(0.03)
        paused_count = len(seen)
        await asyncio.sleep(0.05)
        assert len(seen) == paused_count, "turn emitted events while paused"
        await _expect(StateError, harness.pause)
        await _expect(StateError, lambda: harness.send(HarnessInput("not accepted while paused")))

        await harness.resume()
        assert_harness_state(harness, HarnessState.RUNNING)
        events = await asyncio.wait_for(collecting, timeout=10)
        assert_turn_invariants(events, receipt.turn_id)  # type: ignore[arg-type]
        terminal = terminal_of(events)  # type: ignore[arg-type]
        assert terminal.phase is TurnPhase.FINISHED
        assert_harness_state(harness, HarnessState.IDLE)
    finally:
        profile.release_slow()
        await harness.stop()


async def check_abort_while_paused_ends_turn(profile: ConformanceProfile) -> None:
    """When advertised, abort while paused ends the turn and recovers."""

    scenario = profile.scenario("slow")
    if not scenario.adapter.info.supports(Capability.PAUSE_RESUME):
        return
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=10))
        await _wait_running(harness)
        await harness.pause()
        assert_harness_state(harness, HarnessState.PAUSED)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=10)
        assert_turn_invariants(events, receipt.turn_id)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert_harness_state(harness, HarnessState.IDLE)

        recovery = profile.scenario("plain")
        follow_up = await harness.send(HarnessInput(recovery.prompt))
        after = await collect_turn(harness, follow_up.turn_id, timeout=10)
        assert terminal_of(after).phase is TurnPhase.FINISHED
    finally:
        await harness.stop()


async def check_stop_while_paused_finishes_cycle(profile: ConformanceProfile) -> None:
    """When advertised, stop while paused terminates the turn and the harness."""

    scenario = profile.scenario("slow")
    if not scenario.adapter.info.supports(Capability.PAUSE_RESUME):
        return
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        collecting = asyncio.create_task(collect_turn(harness, receipt.turn_id, timeout=10))
        await _wait_running(harness)
        await harness.pause()
        await harness.stop()
        assert_harness_state(harness, HarnessState.STOPPED)
        events = await asyncio.wait_for(collecting, timeout=10)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert getattr(harness, "active_turn", None) is None
    finally:
        await harness.stop()


__all__ = [
    "check_abort_while_paused_ends_turn",
    "check_operations_fail_loudly_when_unavailable",
    "check_pause_resume_suspends_and_continues",
    "check_stop_while_paused_finishes_cycle",
]
