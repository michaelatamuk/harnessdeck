"""Static identity and capability card of the openJiuwen harness adapter."""

from __future__ import annotations

from ...core.enums.operations.capability import Capability
from ...core.enums.operations.host_capability import HostCapability
from ...core.models.harness.harness_info import HarnessInfo
from .support.constants import ADAPTER_VERSION

OPENJIUWEN_HARNESS_INFO = HarnessInfo(
    name="openjiuwen",
    version=ADAPTER_VERSION,
    description="openJiuwen ReActAgent via the openJiuwen Python SDK (optional dependency).",
    capabilities=frozenset(
        {
            Capability.STEER,
            Capability.GRACEFUL_ABORT,
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.DELETE_SESSION,
            Capability.HOST_TOOLS,
            Capability.MCP_TOOLS,
            Capability.STRUCTURED_OUTPUT,
            Capability.MODEL_SELECTION,
            Capability.MODEL_DISCOVERY,
        }
    ),
    optional_host_capabilities=frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    ),
)

__all__ = ["OPENJIUWEN_HARNESS_INFO"]
