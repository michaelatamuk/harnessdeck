"""Fake runtime tests for DeepSeek process lifecycle and unsupported operations."""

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
    TurnLifecycle,
    TurnPhase,
    UnsupportedCapabilityError,
)
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.deepseek.helpers import (
    deepseek_config,
    make_context,
    read_fake_state,
    requests_for,
    wait_for_answer_delta,
)


async def test_stop_during_slow_turn_aborts_and_closes_process(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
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

        state = read_fake_state(deepseek_state_file)
        assert len(requests_for(state, "shutdown")) == 1
        session = state["sessions"][str(harness.native_session_id)]
        assert "turn/end" not in [event["type"] for event in session["events"]]
    finally:
        await harness.stop()


async def test_unavailable_operations_raise_unsupported_capability(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    harness = Runtime().registry.create("deepseek", deepseek_config(deepseek_state_file))
    info = harness.info
    assert not info.supports(Capability.GRACEFUL_ABORT)
    assert not info.supports(Capability.FORCE_ABORT)
    assert not info.supports(Capability.STEER)
    assert not info.supports(Capability.PAUSE_RESUME)
    assert not info.supports(Capability.DELETE_SESSION)
    assert not info.supports(Capability.MODEL_DISCOVERY)
    assert not info.supports(Capability.MODEL_SELECTION)
    assert not info.supports(Capability.HOST_TOOLS)
    await harness.start(make_context())
    try:
        with pytest.raises(UnsupportedCapabilityError):
            await harness.abort(mode=AbortMode.GRACEFUL)
        with pytest.raises(UnsupportedCapabilityError):
            await harness.abort(mode=AbortMode.FORCE)
        with pytest.raises(UnsupportedCapabilityError):
            await harness.pause()
        with pytest.raises(UnsupportedCapabilityError):
            await harness.resume()
        with pytest.raises(UnsupportedCapabilityError):
            await harness.delete_session()
        with pytest.raises(UnsupportedCapabilityError):
            await harness.list_models()
        with pytest.raises(UnsupportedCapabilityError):
            await harness.set_model(ModelSelection(model="deepseek-v4-pro"))
        with pytest.raises(UnsupportedCapabilityError):
            await harness.send(HarnessInput("steer with no active turn"), mode=DeliveryMode.STEER)

        # The session is still healthy and can complete a normal turn.
        receipt = await harness.send(HarnessInput("hello after unsupported calls"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert terminal.result.final_text == "Hello from fake!"
        assert harness.state is HarnessState.IDLE
    finally:
        await harness.stop()


async def test_registry_and_thread_metadata_defaults(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> None:
    runtime = Runtime()
    assert "deepseek" in runtime.harnesses()
    infos = runtime.infos()
    assert infos["deepseek"].name == "deepseek"
    harness = runtime.registry.create("deepseek", deepseek_config(deepseek_state_file))
    assert await harness.thread_metadata() is None
    await harness.start(make_context())
    try:
        assert await harness.thread_metadata() is None
    finally:
        await harness.stop()
    assert await harness.thread_metadata() is None
