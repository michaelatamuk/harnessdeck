"""``TurnLifecycle`` event payload."""

from dataclasses import dataclass
from typing import ClassVar

from ...models.turn.turn_result import TurnResult
from .turn_phase import TurnPhase


@dataclass(frozen=True, slots=True)
class TurnLifecycle:
    phase: TurnPhase
    result: TurnResult | None = None

    TYPE: ClassVar[str] = "turn"
