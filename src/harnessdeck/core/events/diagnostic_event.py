"""``DiagnosticEvent`` event payload."""

from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class DiagnosticEvent:
    level: str
    message: str
    code: str | None = None

    TYPE: ClassVar[str] = "diagnostic"
