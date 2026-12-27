"""Fake app-server tests for Codex process lifecycle, crashes, and aborts."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from harnessdeck import (
    AbortMode,
    ConfigurationError,
    DeliveryMode,
    HarnessInput,
    HarnessState,
    HarnessTurnError,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    Runtime,
    TurnPhase,
)
from harnessdeck.core import UsageEvent
from harnessdeck.testing.assertions import collect_turn, terminal_of
from tests.integration.codex.helpers import (
    codex_config,
    make_context,
    read_fake_state,
    wait_for_answer_delta,
)


async def test_force_abort_kills_process_and_next_turn_resumes_thread(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        native_id = harness.native_session_id
        first = await harness.send(HarnessInput("hello before force abort"))
        first_events = await collect_turn(harness, first.turn_id, timeout=20)
        first_terminal = terminal_of(first_events)
        assert first_terminal.phase is TurnPhase.FINISHED
        slow = await harness.send(HarnessInput("slow working request"))
        seen: list[object] = []

        async def _collect() -> list[object]:
            async for envelope in harness.turn_events(slow.turn_id):
                seen.append(envelope)
            return seen

        collecting = asyncio.create_task(_collect())
        await wait_for_answer_delta(seen)
        await harness.abort(mode=AbortMode.FORCE)
        abort_events = await asyncio.wait_for(collecting, timeout=20)
        assert terminal_of(abort_events).phase is TurnPhase.ABORTED
        assert harness.state is HarnessState.IDLE
        assert harness.native_session_id == native_id

        after = await harness.send(HarnessInput("hello after force abort"))
        after_events = await collect_turn(harness, after.turn_id, timeout=20)
        after_terminal = terminal_of(after_events)
        assert after_terminal.phase is TurnPhase.FINISHED
        assert after_terminal.result is not None
        assert after_terminal.result.final_text == "Hello from fake!"
        usage_events = [e for e in after_events if isinstance(e.payload, UsageEvent)]
        assert usage_events and usage_events[-1].payload.usage.total_tokens == 8
        assert harness.native_session_id == native_id
        state = read_fake_state(codex_state_file)
        assert list(state["threads"].keys()) == [native_id]
        methods = [item["method"] for item in state["requests"]]
        assert methods.count("thread/resume") >= 1
        assert methods.count("thread/start") == 1
    finally:
        await harness.stop()


async def test_process_crash_mid_turn_fails_and_recovers_via_resume(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        native_id = harness.native_session_id
        crashed = await harness.send(HarnessInput("crash-now please"))
        crash_events = await collect_turn(harness, crashed.turn_id, timeout=20)
        crash_terminal = terminal_of(crash_events)
        assert crash_terminal.phase is TurnPhase.FAILED
        assert crash_terminal.result is not None
        assert crash_terminal.result.error is not None
        assert crash_terminal.result.error.code == "codex_error"
        assert "exited" in crash_terminal.result.error.message
        assert harness.state is HarnessState.IDLE
        assert harness.native_session_id == native_id

        recovery = await harness.send(HarnessInput("hello after crash"))
        recovery_events = await collect_turn(harness, recovery.turn_id, timeout=20)
        recovery_terminal = terminal_of(recovery_events)
        assert recovery_terminal.phase is TurnPhase.FINISHED
        assert recovery_terminal.result is not None
        assert recovery_terminal.result.final_text == "Hello from fake!"
        state = read_fake_state(codex_state_file)
        assert list(state["threads"].keys()) == [native_id]
    finally:
        await harness.stop()


async def test_old_fake_codex_version_is_rejected(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    config = codex_config(codex_state_file)
    config["env"] = {
        **dict(config["env"]),
        "HARNESSDECK_FAKE_CODEX_VERSION": "0.170.0",
    }
    harness = Runtime().registry.create("codex", config)
    try:
        with pytest.raises(HarnessTurnError) as exc_info:
            await harness.start(make_context())
        assert exc_info.value.code == "codex_version_unsupported"
        assert "0.170.0" in exc_info.value.message
        assert "0.180.0" in exc_info.value.message
    finally:
        await harness.stop()


async def test_missing_codex_binary_is_configuration_error(
    tmp_path: Path, codex_state_file: Path
) -> None:
    missing = tmp_path / "missing-codex-binary.exe"
    harness = Runtime().registry.create(
        "codex", codex_config(codex_state_file, codex_bin=str(missing))
    )
    try:
        with pytest.raises(ConfigurationError, match="codex executable not found"):
            await harness.start(make_context())
    finally:
        await harness.stop()


async def test_immediate_graceful_abort_does_not_start_server_turn(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        receipt = await harness.send(HarnessInput("slow working request"))
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await collect_turn(harness, receipt.turn_id, timeout=10)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert harness.state is HarnessState.IDLE
        state = read_fake_state(codex_state_file)
        assert state["requests"]
        assert not [
            item for item in state["requests"] if item.get("method") == "turn/start"
        ]
        recovery = await harness.send(HarnessInput("hello after immediate graceful abort"))
        recovery_events = await collect_turn(harness, recovery.turn_id, timeout=20)
        recovery_terminal = terminal_of(recovery_events)
        assert recovery_terminal.phase is TurnPhase.FINISHED
        assert recovery_terminal.result is not None
        assert recovery_terminal.result.final_text == "Hello from fake!"
    finally:
        await harness.stop()


async def test_immediate_force_abort_skips_turn_and_resumes_on_next_turn(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        native_id = harness.native_session_id
        receipt = await harness.send(HarnessInput("slow working request"))
        await harness.abort(mode=AbortMode.FORCE)
        events = await collect_turn(harness, receipt.turn_id, timeout=10)
        assert terminal_of(events).phase is TurnPhase.ABORTED
        assert harness.state is HarnessState.IDLE
        state = read_fake_state(codex_state_file)
        assert not [
            item for item in state["requests"] if item.get("method") == "turn/start"
        ]
        recovery = await harness.send(HarnessInput("hello after immediate force abort"))
        recovery_events = await collect_turn(harness, recovery.turn_id, timeout=20)
        recovery_terminal = terminal_of(recovery_events)
        assert recovery_terminal.phase is TurnPhase.FINISHED
        assert recovery_terminal.result is not None
        assert recovery_terminal.result.final_text == "Hello from fake!"
        assert harness.native_session_id == native_id
        state = read_fake_state(codex_state_file)
        assert list(state["threads"]) == [native_id]
        methods = [item["method"] for item in state["requests"]]
        assert methods.count("turn/start") == 1
        assert methods.count("thread/start") == 1
        assert methods.count("thread/resume") >= 1
    finally:
        await harness.stop()


async def test_reconnect_fallback_to_new_thread_updates_native_session_id(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        old_id = harness.native_session_id
        assert old_id is not None
        crashed = await harness.send(HarnessInput("crash-now please"))
        crash_events = await collect_turn(harness, crashed.turn_id, timeout=20)
        assert terminal_of(crash_events).phase is TurnPhase.FAILED
        # Simulate the crashed thread having disappeared before reconnect.
        state = read_fake_state(codex_state_file)
        state["threads"].pop(old_id)
        codex_state_file.write_text(json.dumps(state), encoding="utf-8")
        recovery = await harness.send(HarnessInput("hello after thread loss"))
        recovery_events = await collect_turn(harness, recovery.turn_id, timeout=20)
        recovery_terminal = terminal_of(recovery_events)
        assert recovery_terminal.phase is TurnPhase.FINISHED
        assert harness.native_session_id is not None
        assert harness.native_session_id != old_id
        assert harness.native_session_id == harness._connection.thread_id
        checkpoint = await harness.export_checkpoint()
        assert checkpoint is not None
        assert checkpoint.native_session_id == harness.native_session_id
        state = read_fake_state(codex_state_file)
        assert set(state["threads"]) == {harness.native_session_id}
    finally:
        await harness.stop()


async def test_steer_is_accepted_and_reflected_in_result(
    codex_fake_launcher: None, codex_state_file: Path
) -> None:
    harness = Runtime().registry.create("codex", codex_config(codex_state_file))
    await harness.start(make_context())
    try:
        receipt = await harness.send(HarnessInput("slow working request"))
        seen: list[object] = []

        async def _collect() -> list[object]:
            async for envelope in harness.turn_events(receipt.turn_id):
                seen.append(envelope)
            return seen

        collecting = asyncio.create_task(_collect())
        await wait_for_answer_delta(seen)
        steer = await harness.send(
            HarnessInput("FOCUS-ON-TESTS please"), mode=DeliveryMode.STEER
        )
        assert steer.accepted_mode is DeliveryMode.STEER
        assert steer.turn_id == receipt.turn_id
        events = await asyncio.wait_for(collecting, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        assert "FOCUS-ON-TESTS" in (terminal.result.final_text or "")
        deltas = [
            e.payload.content
            for e in events
            if isinstance(e.payload, OutputEvent)
            and e.payload.channel is OutputChannel.ANSWER
            and e.payload.operation is OutputOperation.DELTA
        ]
        assert "".join(deltas) == terminal.result.final_text
    finally:
        await harness.stop()
