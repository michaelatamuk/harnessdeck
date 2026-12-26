"""``RawEvent`` event payload."""

from dataclasses import dataclass
from typing import Any, ClassVar


@dataclass(frozen=True, slots=True)
class RawEvent:
    """Harness-native payload, preserved without interpretation."""

    harness: str
    name: str
    data: Any = None

    TYPE: ClassVar[str] = "raw"
