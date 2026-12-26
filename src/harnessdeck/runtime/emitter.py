"""Type alias for emitting normalized events from an adapter turn hook."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from ..core.events.event_payload import EventPayload

Emit = Callable[[EventPayload], Awaitable[None]]

__all__ = ["Emit"]
