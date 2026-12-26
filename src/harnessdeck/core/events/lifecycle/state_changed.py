"""``StateChanged`` event payload."""

from dataclasses import dataclass
from typing import ClassVar

from ...enums.lifecycle.harness_state import HarnessState


@dataclass(frozen=True, slots=True)
class StateChanged:
    previous: HarnessState
    current: HarnessState

    TYPE: ClassVar[str] = "state"
