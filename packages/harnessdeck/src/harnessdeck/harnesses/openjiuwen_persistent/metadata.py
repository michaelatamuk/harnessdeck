"""Static identity and capability card of the openJiuwen PersistentAgent adapter."""

from __future__ import annotations

from ...core.enums.operations.capability import Capability
from ...core.enums.operations.host_capability import HostCapability
from ...core.models.harness.harness_info import HarnessInfo

ADAPTER_VERSION = "0.1.0"

OPENJIUWEN_PERSISTENT_HARNESS_INFO = HarnessInfo(
    name="openjiuwen-persistent",
    version=ADAPTER_VERSION,
    description=(
        "openJiuwen PersistentAgent with a SQLite host state store "
        "(optional openJiuwen dependency)."
    ),
    capabilities=frozenset(
        {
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

__all__ = ["ADAPTER_VERSION", "OPENJIUWEN_PERSISTENT_HARNESS_INFO"]
