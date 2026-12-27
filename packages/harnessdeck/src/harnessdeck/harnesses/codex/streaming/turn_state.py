"""Mutable state collected while mapping one Codex turn."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.models.turn.usage import Usage


@dataclass(slots=True)
class CodexTurnState:
    """Per-turn accumulators for Codex notifications."""

    thread_id: str | None = None
    turn_id: str | None = None
    model: str | None = None
    effort: str | None = None
    rerouted_from: str | None = None
    text_deltas: list[str] = field(default_factory=list)
    deltas_by_item: dict[str, list[str]] = field(default_factory=dict)
    assistant_messages: list[tuple[str | None, str]] = field(default_factory=list)
    reasoning_streamed_items: set[str] = field(default_factory=set)
    tool_names: dict[str, str] = field(default_factory=dict)
    tool_started: set[str] = field(default_factory=set)
    tool_finished: set[str] = field(default_factory=set)
    usage: Usage = field(default_factory=Usage)
    usage_baseline: tuple[int, int, int] | None = None
    usage_total_after: tuple[int, int, int] | None = None
    turn_completed: Mapping[str, Any] | None = None
    last_error: Mapping[str, Any] | None = None
    fatal_error: HarnessTurnError | None = None

    def final_text(self) -> str | None:
        """Return the authoritative assistant answer for this turn."""

        if self.assistant_messages:
            final_phase = [
                text
                for phase, text in self.assistant_messages
                if phase == "final_answer" and text
            ]
            if final_phase:
                return final_phase[-1]
            non_empty = [text for _, text in self.assistant_messages if text]
            if non_empty:
                return non_empty[-1]
        if self.text_deltas:
            return "".join(self.text_deltas)
        return None


__all__ = ["CodexTurnState"]
