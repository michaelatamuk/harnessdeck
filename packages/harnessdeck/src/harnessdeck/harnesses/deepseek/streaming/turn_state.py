"""Mutable state collected while mapping one DeepSeek turn."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError


@dataclass(slots=True)
class DeepSeekTurnState:
    """Per-turn accumulators for DeepSeek session notifications."""

    session_id: str | None = None
    turn_number: int | None = None
    provider: str | None = None
    model: str | None = None
    effort: str | None = None
    text_deltas: list[str] = field(default_factory=list)
    assistant_texts: list[str] = field(default_factory=list)
    reasoning_emitted: bool = False
    tool_names: dict[str, str] = field(default_factory=dict)
    tool_started: set[str] = field(default_factory=set)
    tool_finished: set[str] = field(default_factory=set)
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    turn_end_reason: Mapping[str, Any] | None = None
    fatal_error: HarnessTurnError | None = None
    last_seq: int = 0

    def add_usage(self, input_tokens: int, output_tokens: int, total_tokens: int) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.total_tokens += total_tokens or input_tokens + output_tokens


__all__ = ["DeepSeekTurnState"]
