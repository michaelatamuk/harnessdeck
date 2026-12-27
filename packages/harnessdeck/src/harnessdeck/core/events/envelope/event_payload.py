"""Union of all normalized event payloads."""

from typing import TypeAlias

from ..activity.item_event import ItemEvent
from ..activity.tool_event import ToolEvent
from ..lifecycle.state_changed import StateChanged
from ..lifecycle.turn_lifecycle import TurnLifecycle
from ..output.output_event import OutputEvent
from ..telemetry.diagnostic_event import DiagnosticEvent
from ..telemetry.usage_event import UsageEvent
from .raw_event import RawEvent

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
