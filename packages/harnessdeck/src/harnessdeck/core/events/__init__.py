"""Normalized event model and JSON codec."""

from .activity import ItemEvent, ToolEvent
from .codec import event_from_dict, event_to_dict, payload_from_dict, payload_to_dict
from .envelope import EventEnvelope, EventPayload, RawEvent
from .lifecycle import (
    TERMINAL_TURN_PHASES,
    LifecyclePhase,
    StateChanged,
    TurnLifecycle,
    TurnPhase,
)
from .output import OutputChannel, OutputEvent, OutputKind, OutputOperation
from .telemetry import DiagnosticEvent, UsageEvent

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
