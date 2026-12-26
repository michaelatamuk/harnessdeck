"""Union of all normalized event payloads."""

from typing import TypeAlias

from .diagnostic_event import DiagnosticEvent
from .item_event import ItemEvent
from .output_event import OutputEvent
from .raw_event import RawEvent
from .state_changed import StateChanged
from .tool_event import ToolEvent
from .turn_lifecycle import TurnLifecycle
from .usage_event import UsageEvent

EventPayload: TypeAlias = (
    StateChanged
    | TurnLifecycle
    | OutputEvent
    | ToolEvent
    | ItemEvent
    | UsageEvent
    | DiagnosticEvent
    | RawEvent
)
