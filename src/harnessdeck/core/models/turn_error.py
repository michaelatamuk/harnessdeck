"""``TurnError`` value object."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class TurnError:
    """Safe, structured error attached to a failed turn."""

    message: str
    code: str = "harness_error"
    category: str = "harness"
    retryable: bool = False
    details: Mapping[str, Any] = field(default_factory=dict)
