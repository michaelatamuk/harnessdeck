"""``ItemEvent`` event payload."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from ..lifecycle.lifecycle_phase import LifecyclePhase


@dataclass(frozen=True, slots=True)
class ItemEvent:
    """Lifecycle of a harness item such as a step, plan, or subagent."""

    item_id: str
    item_type: str
    name: str
    phase: LifecyclePhase
    data: Mapping[str, Any] = field(default_factory=dict)

    TYPE: ClassVar[str] = "item"
