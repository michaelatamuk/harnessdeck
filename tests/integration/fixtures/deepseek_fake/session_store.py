"""Session storage helpers for the fake DeepSeek Harness runtime."""

from __future__ import annotations

from typing import Any

from .state import FakeDeepSeekState


def create_session(
    state: FakeDeepSeekState,
    session_id: str,
    *,
    cwd: str,
    provider: str,
    model: str,
) -> dict[str, Any]:
    session: dict[str, Any] = {
        "id": session_id,
        "cwd": cwd,
        "origin": cwd,
        "events": [],
        "prompts": [],
        "turns": 0,
        "seq": 0,
        "provider": provider,
        "model": model,
    }
    state.sessions[session_id] = session
    return session


def require_session(state: FakeDeepSeekState, session_id: str) -> dict[str, Any]:
    session = state.sessions.get(session_id)
    if session is None:
        raise KeyError(session_id)
    return session


def append_event(
    session: dict[str, Any], event_type: str, data: dict[str, Any], *, event_time: float
) -> dict[str, Any]:
    seq = int(session.get("seq", 0)) + 1
    session["seq"] = seq
    event: dict[str, Any] = {"type": event_type, "seq": seq, "time": event_time, "data": data}
    events = session.setdefault("events", [])
    if isinstance(events, list):
        events.append(event)
    return event


__all__ = ["append_event", "create_session", "require_session"]
