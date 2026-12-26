"""``OutputEvent`` event payload."""

from dataclasses import dataclass
from typing import Any, ClassVar

from .output_channel import OutputChannel
from .output_kind import OutputKind
from .output_operation import OutputOperation


@dataclass(frozen=True, slots=True)
class OutputEvent:
    output_id: str
    kind: OutputKind
    channel: OutputChannel
    operation: OutputOperation
    content: Any
    index: int = 0

    TYPE: ClassVar[str] = "output"
