"""``TurnResult`` value object."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ...enums.lifecycle.turn_status import TurnStatus
from .turn_error import TurnError
from .usage import Usage


@dataclass(frozen=True, slots=True)
class TurnResult:
    """Terminal outcome of one turn."""

    status: TurnStatus
    final_text: str | None = None
    structured_output: Mapping[str, Any] | None = None
    usage: Usage = field(default_factory=Usage)
    finish_reason: str | None = None
    error: TurnError | None = None
    duration_ms: int | None = None
    messages: tuple[Mapping[str, Any], ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)
