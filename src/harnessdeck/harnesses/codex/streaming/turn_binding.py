"""Per-turn notification queue binding shared by transport and turn runner."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ....runtime.supervision.emitter import Emit
from .turn_state import CodexTurnState

CLOSED_METHOD = "__closed__"


@dataclass(slots=True)
class CodexTurnBinding:
    """Route notifications and interaction callbacks for one active turn."""

    state: CodexTurnState
    emit: Emit
    queue: asyncio.Queue[tuple[str, dict[str, Any]]] = field(default_factory=asyncio.Queue)
    turn_ready: asyncio.Event = field(default_factory=asyncio.Event)

    def push(self, method: str, params: Mapping[str, Any] | None = None) -> None:
        self.queue.put_nowait((method, dict(params or {})))

    def push_closed(self, code: int, message: str) -> None:
        self.queue.put_nowait((CLOSED_METHOD, {"code": code, "message": message}))


__all__ = ["CLOSED_METHOD", "CodexTurnBinding"]
