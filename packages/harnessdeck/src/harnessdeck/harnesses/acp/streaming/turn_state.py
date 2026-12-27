"""Mutable state collected while mapping one ACP turn."""

from __future__ import annotations

from dataclasses import dataclass, field

from ....core.errors.harness.harness_turn_error import HarnessTurnError


@dataclass(slots=True)
class AcpTurnState:
    """Per-turn accumulators for ACP session updates."""

    session_id: str
    answer_chunks: list[str] = field(default_factory=list)
    reasoning_emitted: bool = False
    tool_names: dict[str, str] = field(default_factory=dict)
    tool_started: set[str] = field(default_factory=set)
    tool_finished: set[str] = field(default_factory=set)
    usage_used: int = 0
    usage_size: int = 0
    cost_micros: int = 0
    currency: str | None = None
    has_usage: bool = False
    fatal_error: HarnessTurnError | None = None
    prompt_error: HarnessTurnError | None = None
    stop_reason: str | None = None
    mode: str | None = None

    def final_text(self) -> str | None:
        joined = "".join(self.answer_chunks)
        return joined if joined else None


__all__ = ["AcpTurnState"]
