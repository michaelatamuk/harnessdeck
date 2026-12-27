"""Fake ACP agent tests for process lifecycle and unsupported operations."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from harnessdeck import (
    AbortMode,
    Capability,
    DeliveryMode,
    HarnessInput,
    HarnessState,
    ModelSelection,
    Runtime,
    StateChanged,
    StateError,
    TurnLifecycle,
    TurnPhase,
    UnsupportedCapabilityError,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.acp.helpers import (
    acp_config,
    make_context,
    read_fake_state,
    requests_for,
    wait_for_answer_delta,
)


async def test_stop_during_slow_turn_aborts_and_closes_process(
    acp_state_file: Path,
) -> None:
    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    await harness.start(make_context())
    try:
        receipt = await harness.send(HarnessInput("slow working request"))
        seen: list[Any] = []

        async def _collect() -> list[Any]:
            async for envelope in harness.turn_events(receipt.turn_id):
                seen.append(envelope)
            return seen

        collecting = asyncio.create_task(_collect())
        await wait_for_answer_delta(seen, timeout=20)
        assert harness.state is HarnessState.RUNNING
        await harness.stop()
        assert harness.state is HarnessState.STOPPED
        events = await asyncio.wait_for(collecting, timeout=20)
        lifecycle = [
            envelope.payload
            for envelope in events
            if isinstance(envelope.payload, TurnLifecycle)
        ]
        assert [item.phase for item in lifecycle] == [TurnPhase.STARTED, TurnPhase.ABORTED]
        streamed = [envelope async for envelope in harness.events()]
        assert streamed
        assert isinstance(streamed[-1].payload, StateChanged)
        assert streamed[-1].payload.current is HarnessState.STOPPED
        state = read_fake_state(acp_state_file)
        assert requests_for(state, "session/cancel")
        session = state["sessions"][str(harness.native_session_id)]
        assert session["turns"] == 1
    finally:
        await harness.stop()


async def test_unavailable_operations_raise_expected_errors(acp_state_file: Path) -> None:
    harness = Runtime().registry.create("acp", acp_config(acp_state_file))
    info = harness.info
    assert info.supports(Capability.GRACEFUL_ABORT)
    assert not info.supports(Capability.FORCE_ABORT)
    assert not info.supports(Capability.STEER)
    assert not info.supports(Capability.PAUSE_RESUME)
    assert not info.supports(Capability.HOST_TOOLS)
    assert not info.supports(Capability.MODEL_DISCOVERY)
    assert not info.supports(Capability.MODEL_SELECTION)
    assert not info.supports(Capability.STRUCTURED_OUTPUT)
    assert not info.supports(Capability.BUDGETS)
    assert not info.supports(Capability.HOOKS)
    await harness.start(make_context())
    try:
        with pytest.raises(StateError):
            await harness.abort(mode=AbortMode.GRACEFUL)
        with pytest.raises(UnsupportedCapabilityError):
            await harness.abort(mode=AbortMode.FORCE)
        with pytest.raises(UnsupportedCapabilityError):
            await harness.pause()
        with pytest.raises(UnsupportedCapabilityError):
            await harness.resume()
        with pytest.raises(UnsupportedCapabilityError):
            await harness.list_models()
        with pytest.raises(UnsupportedCapabilityError):
            await harness.set_model(ModelSelection(model="fake-model-2"))
        with pytest.raises(UnsupportedCapabilityError):
            await harness.send(HarnessInput("steer"), mode=DeliveryMode.STEER)

        receipt = await harness.send(HarnessInput("hello after unsupported calls"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_registry_and_thread_metadata_defaults(acp_state_file: Path) -> None:
    runtime = Runtime()
    assert "acp" in runtime.harnesses()
    assert runtime.infos()["acp"].name == "acp"
    harness = runtime.registry.create("acp", acp_config(acp_state_file))
    assert await harness.thread_metadata() is None
    await harness.start(make_context())
    try:
        assert await harness.thread_metadata() is not None
    finally:
        await harness.stop()
    assert await harness.thread_metadata() is None
