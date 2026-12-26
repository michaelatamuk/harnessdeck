"""``UserInputRequest`` declaration."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class UserInputRequest:
    """A request for free-form user input or answers to structured questions."""

    request_id: str
    prompt: str
    questions: tuple[Mapping[str, Any], ...] = ()
    metadata: Mapping[str, Any] = field(default_factory=dict)
