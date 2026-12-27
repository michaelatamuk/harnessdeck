"""Reusable assertions and event collection for adapter conformance tests."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from ..core.enums import HarnessState, TurnStatus
from ..core.events import (
    TERMINAL_TURN_PHASES,
    EventEnvelope,
    OutputChannel,
    OutputEvent,
    OutputOperation,
    TurnLifecycle,
    TurnPhase,
)
from ..core.models import TurnResult
from ..core.protocols import Harness


async def collect_turn(harness: Harness, turn_id: str, *, timeout: float = 5.0) -> list[EventEnvelope]:
    """Collect all events for one turn, failing if the turn does not finish."""

    async def _collect() -> list[EventEnvelope]:
        return [envelope async for envelope in harness.turn_events(turn_id)]

    return await asyncio.wait_for(_collect(), timeout=timeout)


def terminal_of(events: Sequence[EventEnvelope]) -> TurnLifecycle:
    """Return the single terminal lifecycle payload of a turn."""

    last = events[-1].payload
    assert isinstance(last, TurnLifecycle), f"last event is not turn lifecycle: {last!r}"
    assert last.phase in TERMINAL_TURN_PHASES, f"last phase is not terminal: {last.phase!r}"
    assert last.result is not None, "terminal event must carry a TurnResult"
    return last


def answer_text(result: TurnResult | None, events: Sequence[EventEnvelope]) -> str:
    """Return the authoritative answer text for a turn."""

    if result is not None and result.final_text:
        return result.final_text
    return "".join(
        str(envelope.payload.content)
        for envelope in events
        if isinstance(envelope.payload, OutputEvent)
        and envelope.payload.channel is OutputChannel.ANSWER
        and isinstance(envelope.payload.content, str)
    )


def assert_harness_state(harness: Harness, expected: HarnessState) -> None:
    """Assert a harness is in ``expected`` without narrowing the caller's variable."""

    assert harness.state is expected, f"expected harness state {expected.value}, got {harness.state.value}"


def assert_turn_invariants(events: Sequence[EventEnvelope], turn_id: str) -> None:
    """Assert ordering, single-terminal, and identity invariants for one turn."""

    assert events, "turn produced no events"
    lifecycle = [envelope.payload for envelope in events if isinstance(envelope.payload, TurnLifecycle)]
    assert lifecycle, "turn has no lifecycle events"
    assert isinstance(lifecycle[0], TurnLifecycle) and lifecycle[0].phase is TurnPhase.STARTED
    started_count = sum(
        1 for item in lifecycle if isinstance(item, TurnLifecycle) and item.phase is TurnPhase.STARTED
    )
    assert started_count == 1
    terminals = [
        item
        for item in lifecycle
        if isinstance(item, TurnLifecycle) and item.phase in TERMINAL_TURN_PHASES
    ]
    assert len(terminals) == 1, f"expected exactly one terminal, got {[t.phase for t in terminals]}"
    assert all(envelope.turn_id == turn_id for envelope in events), "turn view leaked another turn"
    sequences = [envelope.sequence for envelope in events]
    assert sequences == sorted(sequences) and len(set(sequences)) == len(sequences)
    assert all(envelope.agent_id and envelope.host_session_id for envelope in events)
    last = events[-1].payload
    assert isinstance(last, TurnLifecycle) and last.phase in TERMINAL_TURN_PHASES
    assert last.result is not None
    expected = {
        TurnPhase.FINISHED: TurnStatus.COMPLETED,
        TurnPhase.ABORTED: TurnStatus.ABORTED,
        TurnPhase.FAILED: TurnStatus.FAILED,
    }[last.phase]
    assert last.result.status is expected
    assert last.result.duration_ms is not None and last.result.duration_ms >= 0


def answer_deltas(events: Sequence[EventEnvelope]) -> list[str]:
    """Return answer delta chunks in event order."""

    return [
        str(envelope.payload.content)
        for envelope in events
        if isinstance(envelope.payload, OutputEvent)
        and envelope.payload.channel is OutputChannel.ANSWER
        and envelope.payload.operation is OutputOperation.DELTA
        and isinstance(envelope.payload.content, str)
    ]


def final_outputs(events: Sequence[EventEnvelope]) -> list[OutputEvent]:
    """Return FINAL output events in event order."""

    return [
        envelope.payload
        for envelope in events
        if isinstance(envelope.payload, OutputEvent)
        and envelope.payload.operation is OutputOperation.FINAL
    ]


__all__ = [
    "answer_deltas",
    "answer_text",
    "assert_harness_state",
    "assert_turn_invariants",
    "collect_turn",
    "final_outputs",
    "terminal_of",
]
