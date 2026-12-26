"""``ToolEvent`` event payload."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

from ..lifecycle.lifecycle_phase import LifecyclePhase


@dataclass(frozen=True, slots=True)
class ToolEvent:
    tool_call_id: str
    name: str
    phase: LifecyclePhase
    arguments: Mapping[str, Any] | None = None
    result: Any = None
    error: str | None = None

    TYPE: ClassVar[str] = "tool"
