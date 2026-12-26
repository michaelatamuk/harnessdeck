"""Per-turn state accumulated from openJiuwen stream frames."""

from __future__ import annotations

from dataclasses import dataclass, field

from ....core.models.turn.usage import Usage


@dataclass(slots=True)
class OpenJiuwenTurnState:
    answer_parts: list[str] = field(default_factory=list)
    reasoning_parts: list[str] = field(default_factory=list)
    answer_output: str | None = None
    result_type: str | None = None
    termination_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def usage(self) -> Usage:
        return Usage(input_tokens=self.input_tokens, output_tokens=self.output_tokens)

    @property
    def streamed_answer(self) -> str:
        return "".join(self.answer_parts)
