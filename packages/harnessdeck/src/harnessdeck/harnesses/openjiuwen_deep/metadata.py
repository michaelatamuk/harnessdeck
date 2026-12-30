"""Static identity and capability card of the openJiuwen DeepAgent adapter."""

from __future__ import annotations

from ...core.enums.operations.capability import Capability
from ...core.enums.operations.host_capability import HostCapability
from ...core.models.harness.harness_info import HarnessInfo

ADAPTER_VERSION = "0.1.0"

OPENJIUWEN_DEEP_HARNESS_INFO = HarnessInfo(
    name="openjiuwen-deep",
    version=ADAPTER_VERSION,
    description="openJiuwen DeepAgent via the openJiuwen Python SDK (optional dependency).",
    capabilities=frozenset(
        {
            Capability.GRACEFUL_ABORT,
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.DELETE_SESSION,
            Capability.HOST_TOOLS,
            Capability.MCP_TOOLS,
            Capability.STRUCTURED_OUTPUT,
        }
    ),
    optional_host_capabilities=frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    ),
)

__all__ = ["ADAPTER_VERSION", "OPENJIUWEN_DEEP_HARNESS_INFO"]
