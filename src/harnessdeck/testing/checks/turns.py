"""Turn streaming, follow-up, steering, abort, and failure conformance checks."""

from __future__ import annotations

import asyncio
from typing import Any

from ...core import (
    TERMINAL_TURN_PHASES,
    AbortMode,
    Capability,
    DeliveryMode,
    HarnessInput,
    HarnessState,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    StateChanged,
    TurnLifecycle,
    TurnPhase,
    UsageEvent,
)
from ..assertions import (
    answer_deltas,
    assert_harness_state,
    assert_turn_invariants,
    collect_turn,
    final_outputs,
    terminal_of,
)
from ..conformance import ConformanceProfile


async def check_text_turn_streams_and_completes(profile: ConformanceProfile) -> None:
    """A plain prompt streams deltas, final output, usage, and a terminal result."""

    scenario = profile.scenario("plain")
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        assert receipt.accepted_mode is DeliveryMode.AUTO
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        result = terminal.result
        assert result.final_text is not None and result.final_text.strip()
        if scenario.expected_text is not None:
            assert result.final_text == scenario.expected_text
        assert result.usage.total_tokens > 0
        deltas = answer_deltas(events)
        assert deltas, "expected streamed answer deltas"
        assert "".join(deltas) == result.final_text
        finals = final_outputs(events)
        assert finals and finals[0].content == result.final_text
        assert any(isinstance(envelope.payload, UsageEvent) for envelope in events)
        assert_harness_state(harness, HarnessState.IDLE)
    finally:
        await harness.stop()


async def check_follow_up_turns_do_not_interleave(profile: ConformanceProfile) -> None:
    """A follow-up sent during an active turn runs after it without interleaving."""

    scenario = profile.scenario("plain")
    assert scenario.follow_up_prompt is not None
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        first = await harness.send(HarnessInput(scenario.prompt))
        second = await harness.send(HarnessInput(scenario.follow_up_prompt))
        assert first.accepted_mode is DeliveryMode.AUTO
        assert second.accepted_mode is DeliveryMode.FOLLOW_UP
        assert first.turn_id != second.turn_id

        cursor = harness.events()

        async def _collect_both() -> list[Any]:
            seen: list[Any] = []
            terminal_turns: set[str] = set()
            async for envelope in cursor:
                seen.append(envelope)
                payload = envelope.payload
                if isinstance(payload, TurnLifecycle) and payload.phase in TERMINAL_TURN_PHASES:
                    if envelope.turn_id is not None:
                        terminal_turns.add(envelope.turn_id)
                    if terminal_turns == {first.turn_id, second.turn_id}:
                        break
            return seen

        events = await asyncio.wait_for(_collect_both(), timeout=20)
        await cursor.aclose()  # type: ignore[attr-defined]

        by_turn: dict[str, list[Any]] = {}
        for envelope in events:
            if envelope.turn_id in {first.turn_id, second.turn_id}:
                by_turn.setdefault(envelope.turn_id, []).append(envelope)

        expected_texts = [
            (first.turn_id, scenario.expected_text),
            (second.turn_id, scenario.follow_up_expected_text),
        ]
        for turn_id, expected in expected_texts:
            turn_events = by_turn[turn_id]
            assert_turn_invariants(turn_events, turn_id)
            terminal = terminal_of(turn_events)
            assert terminal.phase is TurnPhase.FINISHED
            assert terminal.result is not None
            if expected is not None:
                assert terminal.result.final_text == expected

        first_end = max(envelope.sequence for envelope in by_turn[first.turn_id])
        second_start = min(envelope.sequence for envelope in by_turn[second.turn_id])
        assert first_end < second_start, "follow-up turn interleaved with the first turn"
        assert_harness_state(harness, HarnessState.IDLE)
    finally:
        await harness.stop()


async def check_failed_turn_is_structured_and_recovers(profile: ConformanceProfile) -> None:
    """A failed turn is structured, leaves the session IDLE, and can recover."""

    scenario = profile.scenario("failure")
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FAILED
        assert terminal.result is not None and terminal.result.error is not None
        if scenario.error_codes:
            assert terminal.result.error.code in scenario.error_codes, terminal.result.error
        assert terminal.result.error.message
        assert_harness_state(harness, HarnessState.IDLE)

        recovery = profile.scenario("plain")
        next_receipt = await harness.send(HarnessInput(recovery.prompt))
        next_events = await collect_turn(harness, next_receipt.turn_id, timeout=20)
        next_terminal = terminal_of(next_events)
        assert next_terminal.phase is TurnPhase.FINISHED
        assert next_terminal.result is not None
        if recovery.expected_text is not None:
            assert next_terminal.result.final_text == recovery.expected_text
    finally:
        profile.release_slow()
        await harness.stop()


async def check_steer_is_applied_to_active_turn(profile: ConformanceProfile) -> None:
    """Steering during an active turn is accepted and reflected in the result."""

    scenario = profile.scenario("steer")
    if not scenario.adapter.info.supports(Capability.STEER):
        return
    assert scenario.steer_prompt is not None
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        first = await harness.send(HarnessInput(scenario.prompt))
        seen: list[Any] = []

        async def _collect() -> list[Any]:
            async for envelope in harness.turn_events(first.turn_id):
                seen.append(envelope)
            return seen

        collecting = asyncio.create_task(_collect())
        await _wait_for_answer_delta(seen)
        steer = await harness.send(
            HarnessInput(scenario.steer_prompt), mode=DeliveryMode.STEER
        )
        assert steer.accepted_mode is DeliveryMode.STEER
        assert steer.turn_id == first.turn_id
        profile.release_slow()
        events = await asyncio.wait_for(collecting, timeout=20)
        assert_turn_invariants(events, first.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None
        final_text = terminal.result.final_text or ""
        if scenario.steer_expected_contains is not None:
            assert scenario.steer_expected_contains in final_text
        assert "".join(answer_deltas(events)).endswith(final_text)
        assert_harness_state(harness, HarnessState.IDLE)
    finally:
        profile.release_slow()
        await harness.stop()


async def check_abort_cancels_active_turn_and_continues(profile: ConformanceProfile) -> None:
    """Graceful abort produces an ABORTED terminal turn and the session recovers."""

    scenario = profile.scenario("slow")
    if not scenario.adapter.info.supports(Capability.GRACEFUL_ABORT):
        return
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        receipt = await harness.send(HarnessInput(scenario.prompt))
        seen: list[Any] = []

        async def _collect() -> list[Any]:
            async for envelope in harness.turn_events(receipt.turn_id):
                seen.append(envelope)
            return seen

        collecting = asyncio.create_task(_collect())
        await _wait_for_answer_delta(seen)
        await harness.abort(mode=AbortMode.GRACEFUL)
        events = await asyncio.wait_for(collecting, timeout=20)
        assert_turn_invariants(events, receipt.turn_id)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.ABORTED
        assert_harness_state(harness, HarnessState.IDLE)

        recovery = profile.scenario("plain")
        follow_up = await harness.send(HarnessInput(recovery.prompt))
        after = await collect_turn(harness, follow_up.turn_id, timeout=20)
        after_terminal = terminal_of(after)
        assert after_terminal.phase is TurnPhase.FINISHED
        assert after_terminal.result is not None
        if recovery.expected_text is not None:
            assert after_terminal.result.final_text == recovery.expected_text
    finally:
        profile.release_slow()
        await harness.stop()


async def check_stop_during_active_turn_aborts_and_closes(
    profile: ConformanceProfile,
) -> None:
    """Stop aborts the active turn, drops queued turns, and closes the stream."""

    scenario = profile.scenario("slow")
    harness = scenario.adapter.create()
    await harness.start(scenario.context)
    try:
        first = await harness.send(HarnessInput(scenario.prompt))
        queued = await harness.send(HarnessInput("queued follow-up"))
        assert queued.accepted_mode is DeliveryMode.FOLLOW_UP
        await harness.stop()
        assert_harness_state(harness, HarnessState.STOPPED)
        profile.release_slow()

        events = [envelope async for envelope in harness.events()]
        lifecycle = [
            envelope for envelope in events if isinstance(envelope.payload, TurnLifecycle)
        ]
        phases = [
            envelope.payload.phase
            for envelope in lifecycle
            if isinstance(envelope.payload, TurnLifecycle)
        ]
        assert phases[:2] == [TurnPhase.STARTED, TurnPhase.ABORTED]
        assert [envelope.turn_id for envelope in lifecycle[:2]] == [
            first.turn_id,
            first.turn_id,
        ]
        assert isinstance(events[-1].payload, StateChanged)
        assert events[-1].payload.current is HarnessState.STOPPED
        sequences = [envelope.sequence for envelope in events]
        assert sequences == sorted(sequences) and len(set(sequences)) == len(sequences)
        assert not any(envelope.turn_id == queued.turn_id for envelope in events)
    finally:
        profile.release_slow()
        await harness.stop()


async def _wait_for_answer_delta(seen: list[Any], *, timeout: float = 20.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if any(
            isinstance(item.payload, OutputEvent)
            and item.payload.channel is OutputChannel.ANSWER
            and item.payload.operation is OutputOperation.DELTA
            for item in seen
        ):
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out waiting for the first streamed answer delta")


__all__ = [
    "check_abort_cancels_active_turn_and_continues",
    "check_failed_turn_is_structured_and_recovers",
    "check_follow_up_turns_do_not_interleave",
    "check_steer_is_applied_to_active_turn",
    "check_stop_during_active_turn_aborts_and_closes",
    "check_text_turn_streams_and_completes",
]
