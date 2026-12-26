"""Mutable state for one accepted turn."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

from ...core.enums.operations.abort_mode import AbortMode
from ...core.enums.operations.delivery_mode import DeliveryMode
from ...core.models.harness.harness_input import HarnessInput


@dataclass(slots=True)
class ActiveTurn:
    """Mutable per-turn state shared with adapter hooks."""

    turn_id: str
    message_id: str
    content: HarnessInput
    accepted_mode: DeliveryMode
    started_at: float = field(default_factory=time.monotonic)
    abort_event: asyncio.Event = field(default_factory=asyncio.Event)
    abort_mode: AbortMode | None = None
    started_emitted: bool = False
    terminal_emitted: bool = False
    adapter_state: dict[str, Any] = field(default_factory=dict)


__all__ = ["ActiveTurn"]
