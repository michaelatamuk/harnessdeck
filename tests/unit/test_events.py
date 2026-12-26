from __future__ import annotations

import json

import pytest

from harnessdeck.core import (
    DiagnosticEvent,
    EventEnvelope,
    HarnessState,
    ItemEvent,
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    OutputKind,
    OutputOperation,
    ProtocolError,
    RawEvent,
    StateChanged,
    ToolEvent,
    TurnError,
    TurnLifecycle,
    TurnPhase,
    TurnResult,
    TurnStatus,
    Usage,
    UsageEvent,
    event_from_dict,
    event_to_dict,
)


def _envelope(sequence: int, payload, turn_id: str | None = "turn-1") -> EventEnvelope:
    return EventEnvelope(
        sequence=sequence,
        timestamp=1_750_000_000.25 + sequence,
        agent_id="agent-1",
        host_session_id="session-1",
        provider_session_id="native-1",
        turn_id=turn_id,
        payload=payload,
    )


def _payloads() -> list[object]:
    completed = TurnResult(
        status=TurnStatus.COMPLETED,
        final_text="done",
        structured_output={"answer": 42},
        usage=Usage(input_tokens=10, output_tokens=4, cost_micros=250, currency="USD"),
        finish_reason="end_turn",
        duration_ms=125,
        messages=({"role": "assistant", "content": "done"},),
        metadata={"model": "mock-smart"},
    )
    failed = TurnResult(
        status=TurnStatus.FAILED,
        error=TurnError(
            message="safe failure",
            code="mock_failure",
            category="provider",
            retryable=True,
            details={"field": "value"},
        ),
        usage=Usage(),
        finish_reason="failed",
        duration_ms=3,
    )
    return [
        StateChanged(HarnessState.NEW, HarnessState.IDLE),
        TurnLifecycle(TurnPhase.STARTED),
        TurnLifecycle(TurnPhase.FINISHED, completed),
        TurnLifecycle(TurnPhase.FAILED, failed),
        OutputEvent(
            output_id="answer",
            kind=OutputKind.TEXT,
            channel=OutputChannel.ANSWER,
            operation=OutputOperation.DELTA,
            content="hel",
            index=0,
        ),
        OutputEvent(
            output_id="reasoning",
            kind=OutputKind.STRUCTURED,
            channel=OutputChannel.REASONING,
            operation=OutputOperation.SNAPSHOT,
            content={"steps": [1, 2]},
            index=1,
        ),
        ToolEvent(
            tool_call_id="call-1",
            name="search",
            phase=LifecyclePhase.STARTED,
            arguments={"query": "hello"},
        ),
        ToolEvent(
            tool_call_id="call-1",
            name="search",
            phase=LifecyclePhase.COMPLETED,
            result={"hits": [1, 2]},
        ),
        ToolEvent(tool_call_id="call-2", name="guarded", phase=LifecyclePhase.FAILED, error="denied"),
        ItemEvent(
            item_id="sub-1",
            item_type="subagent",
            name="researcher",
            phase=LifecyclePhase.COMPLETED,
            data={"turns": 2},
        ),
        UsageEvent(Usage(input_tokens=3, output_tokens=5, cost_micros=10, currency="EUR")),
        DiagnosticEvent(level="warning", message="slow provider", code="slow"),
        RawEvent(provider="mock", name="native/chunk", data={"raw": [1, 2, 3]}),
    ]


def test_every_payload_round_trips_through_json() -> None:
    for index, payload in enumerate(_payloads(), start=1):
        envelope = _envelope(index, payload, turn_id=None if index == 1 else "turn-1")
        encoded = event_to_dict(envelope)
        decoded = event_from_dict(json.loads(json.dumps(encoded, ensure_ascii=False)))
        assert decoded == envelope
        assert event_to_dict(decoded) == encoded


def test_unknown_payload_type_is_rejected() -> None:
    with pytest.raises(ProtocolError):
        event_from_dict(
            {
                "sequence": 1,
                "timestamp": 1.0,
                "agent_id": "a",
                "host_session_id": "s",
                "provider_session_id": None,
                "turn_id": None,
                "event": {"type": "invented"},
            }
        )


def test_malformed_envelope_is_rejected() -> None:
    with pytest.raises(ProtocolError):
        event_from_dict({"sequence": 1})
    with pytest.raises(ProtocolError):
        event_from_dict(
            {
                "sequence": 0,
                "timestamp": 1.0,
                "agent_id": "a",
                "host_session_id": "s",
                "provider_session_id": None,
                "turn_id": None,
                "event": {"type": "turn", "phase": "started", "result": None},
            }
        )
