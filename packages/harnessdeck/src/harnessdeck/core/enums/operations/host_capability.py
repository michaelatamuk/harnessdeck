"""``HostCapability`` enumeration."""

from enum import StrEnum


class HostCapability(StrEnum):
    """Services the host must or may provide to a harness."""

    TOOL_APPROVAL = "tool_approval"
    USER_INPUT = "user_input"
    MCP_ELICITATION = "mcp_elicitation"
    DYNAMIC_TOOL_CALL = "dynamic_tool_call"
    CHECKPOINT_SINK = "checkpoint_sink"
    MODEL_REQUEST_OBSERVATION = "model_request_observation"
