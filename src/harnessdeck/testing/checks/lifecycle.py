"""Lifecycle, stream-lease, and stop checks for the conformance suite."""

from __future__ import annotations

import asyncio

from ...core import (
    TERMINAL_TURN_PHASES,
    Harness,
    HarnessAdapter,
    HarnessInput,
    HarnessState,
    StateChanged,
    StateError,
)
from ..assertions import assert_harness_state, assert_turn_invariants
from ..conformance import ConformanceProfile


async def check_protocols_and_initial_state(profile: ConformanceProfile) -> None:
    """Adapter and harness satisfy protocols with a clean initial state."""

    scenario = profile.scenario("plain")
    adapter = scenario.adapter
    assert isinstance(adapter, HarnessAdapter)
    harness = adapter.create()
    assert isinstance(harness, Harness)
    assert harness.info.name == profile.harness_name
    assert harness.state is HarnessState.NEW
    assert harness.native_session_id is None
    assert await harness.export_checkpoint() is None


async def check_start_stop_is_idempotent(profile: ConformanceProfile) -> None:
    """Start/stop are idempotent and the observation stream closes once."""

    scenario = profile.scenario("plain")
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        assert_harness_state(harness, HarnessState.IDLE)
        assert harness.native_session_id
        try:
            await harness.start(scenario.context)
        except StateError:
            pass
        else:
            raise AssertionError("second start should raise StateError")
    finally:
        await harness.stop()
    await harness.stop()
    assert_harness_state(harness, HarnessState.STOPPED)

    events = [envelope async for envelope in harness.events()]
    assert events, "start/stop should produce observable state changes"
    assert isinstance(events[0].payload, StateChanged)
    assert events[0].payload.current is HarnessState.IDLE
    assert isinstance(events[-1].payload, StateChanged)
    assert events[-1].payload.current is HarnessState.STOPPED
    assert events[-1].sequence > events[0].sequence
    assert [envelope async for envelope in harness.events()] == []
    try:
        await harness.send(HarnessInput("too late"))
    except StateError:
        pass
    else:
        raise AssertionError("send after stop should raise StateError")


async def check_stop_before_start(profile: ConformanceProfile) -> None:
    """Stop before start is a clean terminal cycle."""

    scenario = profile.scenario("plain")
    harness = scenario.adapter.create()
    await harness.stop()
    await harness.stop()
    assert_harness_state(harness, HarnessState.STOPPED)
    events = [envelope async for envelope in harness.events()]
    assert len(events) == 1
    assert isinstance(events[0].payload, StateChanged)
    assert events[0].payload.previous is HarnessState.NEW
    assert events[0].payload.current is HarnessState.STOPPED
    try:
        await harness.start(scenario.context)
    except StateError:
        pass
    else:
        raise AssertionError("start after stop-before-start should raise StateError")


async def check_concurrent_stop_is_serialized(profile: ConformanceProfile) -> None:
    """Concurrent stop calls produce one terminal event and a stopped state."""

    scenario = profile.scenario("slow")
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        await asyncio.gather(harness.stop(), harness.stop(), harness.stop())
        assert_harness_state(harness, HarnessState.STOPPED)
        events = [envelope async for envelope in harness.events()]
        terminals = [
            envelope
            for envelope in events
            if getattr(envelope.payload, "phase", None) in TERMINAL_TURN_PHASES
        ]
        assert len(terminals) == 1
        lifecycle = [envelope for envelope in events if envelope.turn_id == receipt.turn_id]
        if lifecycle:
            assert_turn_invariants(lifecycle, receipt.turn_id)
        stopped = [
            event
            for event in events
            if isinstance(event.payload, StateChanged)
            and event.payload.current is HarnessState.STOPPED
        ]
        assert len(stopped) == 1
    finally:
        profile.release_slow()
        await harness.stop()


async def check_event_stream_has_single_consumer_lease(profile: ConformanceProfile) -> None:
    """The event stream rejects a second consumer while one holds the lease."""

    scenario = profile.scenario("slow")
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        stream = harness.events()
        await anext(stream)
        second = harness.turn_events(receipt.turn_id)
        try:
            await anext(second)
        except StateError:
            pass
        else:
            raise AssertionError("second event consumer should raise StateError")
        finally:
            await stream.aclose()  # type: ignore[attr-defined]
    finally:
        profile.release_slow()
        await harness.stop()

    rest = [envelope async for envelope in harness.events()]
    assert rest and isinstance(rest[-1].payload, StateChanged)
    assert rest[-1].payload.current is HarnessState.STOPPED


__all__ = [
    "check_concurrent_stop_is_serialized",
    "check_event_stream_has_single_consumer_lease",
    "check_protocols_and_initial_state",
    "check_start_stop_is_idempotent",
    "check_stop_before_start",
]
