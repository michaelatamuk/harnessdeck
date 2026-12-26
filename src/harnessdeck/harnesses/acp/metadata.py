"""Static identity and capability card of the generic ACP adapter."""

from __future__ import annotations

from ...core.enums.operations.capability import Capability
from ...core.enums.operations.host_capability import HostCapability
from ...core.models.harness.harness_info import HarnessInfo
from .support.constants import ADAPTER_VERSION

ACP_HARNESS_INFO = HarnessInfo(
    name="acp",
    version=ADAPTER_VERSION,
    description=(
        "Generic Agent Client Protocol (ACP v1) adapter over stdio JSON-RPC "
        "for compatible coding agents."
    ),
    capabilities=frozenset(
        {
            Capability.GRACEFUL_ABORT,
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.DELETE_SESSION,
            Capability.MCP_TOOLS,
        }
    ),
    optional_host_capabilities=frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    ),
)

__all__ = ["ACP_HARNESS_INFO"]
