"""``Usage`` value object."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Usage:
    """Token and optional cost accounting for one turn."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_micros: int = 0
    currency: str | None = None

    def __post_init__(self) -> None:
        if self.total_tokens == 0 and (self.input_tokens or self.output_tokens):
            object.__setattr__(self, "total_tokens", self.input_tokens + self.output_tokens)
