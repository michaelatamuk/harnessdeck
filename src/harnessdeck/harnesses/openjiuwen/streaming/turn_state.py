"""Per-turn state accumulated from openJiuwen stream frames."""

from __future__ import annotations

from dataclasses import dataclass, field

from ....core.models.turn.usage import Usage
from .interaction_request import OpenJiuwenInteractionRequest


@dataclass(slots=True)
class OpenJiuwenTurnState:
    answer_parts: list[str] = field(default_factory=list)
    reasoning_parts: list[str] = field(default_factory=list)
    answer_output: str | None = None
    result_type: str | None = None
    termination_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    interactions: list[OpenJiuwenInteractionRequest] = field(default_factory=list)

    @property
    def usage(self) -> Usage:
        return Usage(input_tokens=self.input_tokens, output_tokens=self.output_tokens)

    @property
    def streamed_answer(self) -> str:
        return "".join(self.answer_parts)

    def add_interaction(self, request: OpenJiuwenInteractionRequest) -> None:
        if any(existing.interrupt_id == request.interrupt_id for existing in self.interactions):
            return
        self.interactions.append(request)

    def reset_round(self) -> None:
        """Clear per-stream fields before resuming after handled interactions."""

        self.answer_output = None
        self.result_type = None
        self.termination_reason = None
        self.interactions.clear()
