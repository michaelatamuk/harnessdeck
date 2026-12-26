"""Mutable state collected while mapping one Claude turn."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ClaudeTurnState:
    """Per-turn accumulators for Claude messages."""

    session_id: str | None = None
    model: str | None = None
    streamed_text: bool = False
    streamed_reasoning: bool = False
    text_deltas: list[str] = field(default_factory=list)
    assistant_texts: list[str] = field(default_factory=list)
    tool_started: set[str] = field(default_factory=set)
    tool_finished: set[str] = field(default_factory=set)
    tool_names: dict[str, str] = field(default_factory=dict)
    streamed_input_tokens: int = 0
    streamed_output_tokens: int = 0
    result_message: Any = None


__all__ = ["ClaudeTurnState"]
