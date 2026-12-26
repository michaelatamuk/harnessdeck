"""Core enumerations shared by every HarnessDeck harness adapter."""

from __future__ import annotations

from enum import StrEnum


class HarnessState(StrEnum):
    """Lifecycle state of one harness instance."""

    NEW = "new"
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    FAILED = "failed"


class Capability(StrEnum):
    """Operations a harness adapter may advertise.

    Callers must check ``adapter.info.supports(capability)`` before using an
    optional operation. Adapters must raise ``UnsupportedCapabilityError`` when
    an operation is not implemented; they must never silently approximate it.
    """

    STEER = "steer"
    GRACEFUL_ABORT = "graceful_abort"
    FORCE_ABORT = "force_abort"
    PAUSE_RESUME = "pause_resume"
    CHECKPOINT = "checkpoint"
    PERSISTENT_SESSION = "persistent_session"
    MCP_TOOLS = "mcp_tools"
    HOST_TOOLS = "host_tools"
    HOOKS = "hooks"
    MODEL_SELECTION = "model_selection"
    MODEL_DISCOVERY = "model_discovery"
    STRUCTURED_OUTPUT = "structured_output"
    BUDGETS = "budgets"


class HostCapability(StrEnum):
    """Services the host must or may provide to a harness."""

    TOOL_APPROVAL = "tool_approval"
    USER_INPUT = "user_input"
    MCP_ELICITATION = "mcp_elicitation"
    DYNAMIC_TOOL_CALL = "dynamic_tool_call"
    CHECKPOINT_SINK = "checkpoint_sink"
    MODEL_REQUEST_OBSERVATION = "model_request_observation"


class DeliveryMode(StrEnum):
    """How an input should be delivered to a running harness."""

    AUTO = "auto"
    STEER = "steer"
    FOLLOW_UP = "follow_up"


class AbortMode(StrEnum):
    """How aggressively an active turn should be stopped."""

    GRACEFUL = "graceful"
    FORCE = "force"


class ResumePolicy(StrEnum):
    """How ``start`` treats a supplied checkpoint."""

    NEW = "new"
    IF_AVAILABLE = "if_available"
    REQUIRE = "require"


class TurnStatus(StrEnum):
    """Terminal status of a turn."""

    COMPLETED = "completed"
    ABORTED = "aborted"
    FAILED = "failed"
