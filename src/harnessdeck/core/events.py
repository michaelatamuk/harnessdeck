"""Normalized event model and JSON codec.

Every harness emits one ordered stream of ``EventEnvelope`` objects. Provider
specific payloads are carried inside ``RawEvent`` instead of leaking arbitrary
objects into the public contract.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar, TypeAlias

from .enums import HarnessState, TurnStatus
from .errors import ProtocolError
from .models import TurnError, TurnResult, Usage


class OutputKind(StrEnum):
    TEXT = "text"
    STRUCTURED = "structured"


class OutputChannel(StrEnum):
    ANSWER = "answer"
    REASONING = "reasoning"
    SYSTEM = "system"


class OutputOperation(StrEnum):
    DELTA = "delta"
    SNAPSHOT = "snapshot"
    FINAL = "final"


class LifecyclePhase(StrEnum):
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    ABORTED = "aborted"


class TurnPhase(StrEnum):
    STARTED = "started"
    FINISHED = "finished"
    ABORTED = "aborted"
    FAILED = "failed"


TERMINAL_TURN_PHASES = frozenset({TurnPhase.FINISHED, TurnPhase.ABORTED, TurnPhase.FAILED})


@dataclass(frozen=True, slots=True)
class StateChanged:
    previous: HarnessState
    current: HarnessState

    TYPE: ClassVar[str] = "state"


@dataclass(frozen=True, slots=True)
class TurnLifecycle:
    phase: TurnPhase
    result: TurnResult | None = None

    TYPE: ClassVar[str] = "turn"


@dataclass(frozen=True, slots=True)
class OutputEvent:
    output_id: str
    kind: OutputKind
    channel: OutputChannel
    operation: OutputOperation
    content: Any
    index: int = 0

    TYPE: ClassVar[str] = "output"


@dataclass(frozen=True, slots=True)
class ToolEvent:
    tool_call_id: str
    name: str
    phase: LifecyclePhase
    arguments: Mapping[str, Any] | None = None
    result: Any = None
    error: str | None = None

    TYPE: ClassVar[str] = "tool"


@dataclass(frozen=True, slots=True)
class ItemEvent:
    """Lifecycle of a provider item such as a step, plan, or subagent."""

    item_id: str
    item_type: str
    name: str
    phase: LifecyclePhase
    data: Mapping[str, Any] = field(default_factory=dict)

    TYPE: ClassVar[str] = "item"


@dataclass(frozen=True, slots=True)
class UsageEvent:
    usage: Usage

    TYPE: ClassVar[str] = "usage"


@dataclass(frozen=True, slots=True)
class DiagnosticEvent:
    level: str
    message: str
    code: str | None = None

    TYPE: ClassVar[str] = "diagnostic"


@dataclass(frozen=True, slots=True)
class RawEvent:
    """Provider-native payload, preserved without interpretation."""

    provider: str
    name: str
    data: Any = None

    TYPE: ClassVar[str] = "raw"


EventPayload: TypeAlias = (
    StateChanged
    | TurnLifecycle
    | OutputEvent
    | ToolEvent
    | ItemEvent
    | UsageEvent
    | DiagnosticEvent
    | RawEvent
)


@dataclass(frozen=True, slots=True)
class EventEnvelope:
    sequence: int
    timestamp: float
    agent_id: str
    host_session_id: str
    provider_session_id: str | None
    turn_id: str | None
    payload: EventPayload


def _usage_to_dict(usage: Usage) -> dict[str, Any]:
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
        "cost_micros": usage.cost_micros,
        "currency": usage.currency,
    }


def _usage_from_dict(data: Mapping[str, Any]) -> Usage:
    return Usage(
        input_tokens=int(data.get("input_tokens", 0)),
        output_tokens=int(data.get("output_tokens", 0)),
        total_tokens=int(data.get("total_tokens", 0)),
        cost_micros=int(data.get("cost_micros", 0)),
        currency=data.get("currency"),
    )


def _error_to_dict(error: TurnError | None) -> dict[str, Any] | None:
    if error is None:
        return None
    return {
        "message": error.message,
        "code": error.code,
        "category": error.category,
        "retryable": error.retryable,
        "details": dict(error.details),
    }


def _error_from_dict(data: Mapping[str, Any] | None) -> TurnError | None:
    if data is None:
        return None
    return TurnError(
        message=str(data["message"]),
        code=str(data.get("code", "provider_error")),
        category=str(data.get("category", "provider")),
        retryable=bool(data.get("retryable", False)),
        details=dict(data.get("details") or {}),
    )


def _result_to_dict(result: TurnResult | None) -> dict[str, Any] | None:
    if result is None:
        return None
    return {
        "status": result.status.value,
        "final_text": result.final_text,
        "structured_output": result.structured_output,
        "usage": _usage_to_dict(result.usage),
        "finish_reason": result.finish_reason,
        "error": _error_to_dict(result.error),
        "duration_ms": result.duration_ms,
        "messages": [dict(message) for message in result.messages],
        "metadata": dict(result.metadata),
    }


def _result_from_dict(data: Mapping[str, Any] | None) -> TurnResult | None:
    if data is None:
        return None
    return TurnResult(
        status=TurnStatus(data["status"]),
        final_text=data.get("final_text"),
        structured_output=data.get("structured_output"),
        usage=_usage_from_dict(data.get("usage") or {}),
        finish_reason=data.get("finish_reason"),
        error=_error_from_dict(data.get("error")),
        duration_ms=data.get("duration_ms"),
        messages=tuple(dict(item) for item in (data.get("messages") or ())),
        metadata=dict(data.get("metadata") or {}),
    )


def payload_to_dict(payload: EventPayload) -> dict[str, Any]:
    """Serialize one event payload to a tagged JSON-safe dictionary."""

    if isinstance(payload, StateChanged):
        return {
            "type": payload.TYPE,
            "previous": payload.previous.value,
            "current": payload.current.value,
        }
    if isinstance(payload, TurnLifecycle):
        return {
            "type": payload.TYPE,
            "phase": payload.phase.value,
            "result": _result_to_dict(payload.result),
        }
    if isinstance(payload, OutputEvent):
        return {
            "type": payload.TYPE,
            "output_id": payload.output_id,
            "kind": payload.kind.value,
            "channel": payload.channel.value,
            "operation": payload.operation.value,
            "content": payload.content,
            "index": payload.index,
        }
    if isinstance(payload, ToolEvent):
        return {
            "type": payload.TYPE,
            "tool_call_id": payload.tool_call_id,
            "name": payload.name,
            "phase": payload.phase.value,
            "arguments": dict(payload.arguments) if payload.arguments is not None else None,
            "result": payload.result,
            "error": payload.error,
        }
    if isinstance(payload, ItemEvent):
        return {
            "type": payload.TYPE,
            "item_id": payload.item_id,
            "item_type": payload.item_type,
            "name": payload.name,
            "phase": payload.phase.value,
            "data": dict(payload.data),
        }
    if isinstance(payload, UsageEvent):
        return {"type": payload.TYPE, "usage": _usage_to_dict(payload.usage)}
    if isinstance(payload, DiagnosticEvent):
        return {
            "type": payload.TYPE,
            "level": payload.level,
            "message": payload.message,
            "code": payload.code,
        }
    if isinstance(payload, RawEvent):
        return {
            "type": payload.TYPE,
            "provider": payload.provider,
            "name": payload.name,
            "data": payload.data,
        }
    raise TypeError(f"unsupported event payload: {type(payload).__name__}")


def payload_from_dict(data: Mapping[str, Any]) -> EventPayload:
    """Deserialize one tagged payload, rejecting unknown types."""

    kind = data.get("type")
    if kind == StateChanged.TYPE:
        return StateChanged(HarnessState(data["previous"]), HarnessState(data["current"]))
    if kind == TurnLifecycle.TYPE:
        return TurnLifecycle(TurnPhase(data["phase"]), _result_from_dict(data.get("result")))
    if kind == OutputEvent.TYPE:
        return OutputEvent(
            output_id=str(data["output_id"]),
            kind=OutputKind(data["kind"]),
            channel=OutputChannel(data["channel"]),
            operation=OutputOperation(data["operation"]),
            content=data.get("content"),
            index=int(data.get("index", 0)),
        )
    if kind == ToolEvent.TYPE:
        arguments = data.get("arguments")
        return ToolEvent(
            tool_call_id=str(data["tool_call_id"]),
            name=str(data["name"]),
            phase=LifecyclePhase(data["phase"]),
            arguments=dict(arguments) if arguments is not None else None,
            result=data.get("result"),
            error=data.get("error"),
        )
    if kind == ItemEvent.TYPE:
        return ItemEvent(
            item_id=str(data["item_id"]),
            item_type=str(data["item_type"]),
            name=str(data["name"]),
            phase=LifecyclePhase(data["phase"]),
            data=dict(data.get("data") or {}),
        )
    if kind == UsageEvent.TYPE:
        return UsageEvent(_usage_from_dict(data["usage"]))
    if kind == DiagnosticEvent.TYPE:
        return DiagnosticEvent(
            level=str(data["level"]),
            message=str(data["message"]),
            code=data.get("code"),
        )
    if kind == RawEvent.TYPE:
        return RawEvent(provider=str(data["provider"]), name=str(data["name"]), data=data.get("data"))
    raise ProtocolError(f"unknown event payload type: {kind!r}")


def event_to_dict(envelope: EventEnvelope) -> dict[str, Any]:
    """Serialize an event envelope for storage or a wire protocol."""

    return {
        "sequence": envelope.sequence,
        "timestamp": envelope.timestamp,
        "agent_id": envelope.agent_id,
        "host_session_id": envelope.host_session_id,
        "provider_session_id": envelope.provider_session_id,
        "turn_id": envelope.turn_id,
        "event": payload_to_dict(envelope.payload),
    }


def event_from_dict(data: Mapping[str, Any]) -> EventEnvelope:
    """Deserialize an event envelope produced by ``event_to_dict``."""

    try:
        payload = payload_from_dict(data["event"])
        envelope = EventEnvelope(
            sequence=int(data["sequence"]),
            timestamp=float(data["timestamp"]),
            agent_id=str(data["agent_id"]),
            host_session_id=str(data["host_session_id"]),
            provider_session_id=data.get("provider_session_id"),
            turn_id=data.get("turn_id"),
            payload=payload,
        )
    except ProtocolError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise ProtocolError(f"invalid event envelope: {exc}") from exc
    if envelope.sequence < 1:
        raise ProtocolError("event sequence must be positive")
    return envelope


__all__ = [
    "TERMINAL_TURN_PHASES",
    "DiagnosticEvent",
    "EventEnvelope",
    "EventPayload",
    "ItemEvent",
    "LifecyclePhase",
    "OutputChannel",
    "OutputEvent",
    "OutputKind",
    "OutputOperation",
    "RawEvent",
    "StateChanged",
    "ToolEvent",
    "TurnLifecycle",
    "TurnPhase",
    "UsageEvent",
    "event_from_dict",
    "event_to_dict",
    "payload_from_dict",
    "payload_to_dict",
]
