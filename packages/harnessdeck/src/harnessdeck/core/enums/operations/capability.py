"""``Capability`` enumeration."""

from enum import StrEnum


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
    DELETE_SESSION = "delete_session"
    MCP_TOOLS = "mcp_tools"
    HOST_TOOLS = "host_tools"
    HOOKS = "hooks"
    MODEL_SELECTION = "model_selection"
    MODEL_DISCOVERY = "model_discovery"
    STRUCTURED_OUTPUT = "structured_output"
    BUDGETS = "budgets"
