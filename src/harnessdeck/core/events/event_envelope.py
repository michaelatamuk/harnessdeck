"""Ordered event envelope shared by all harnesses."""

from dataclasses import dataclass

from .event_payload import EventPayload


@dataclass(frozen=True, slots=True)
class EventEnvelope:
    sequence: int
    timestamp: float
    agent_id: str
    host_session_id: str
    native_session_id: str | None
    turn_id: str | None
    payload: EventPayload
