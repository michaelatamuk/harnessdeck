"""``UsageEvent`` event payload."""

from dataclasses import dataclass
from typing import ClassVar

from ..models.usage import Usage


@dataclass(frozen=True, slots=True)
class UsageEvent:
    usage: Usage

    TYPE: ClassVar[str] = "usage"
