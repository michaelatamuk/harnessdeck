"""Static identity and capability card of the DeepSeek Harness adapter."""

from __future__ import annotations

from ...core.enums.operations.capability import Capability
from ...core.enums.operations.host_capability import HostCapability
from ...core.models.harness.harness_info import HarnessInfo
from .support.constants import ADAPTER_VERSION, SUPPORTED_SDK_VERSION

DEEPSEEK_HARNESS_INFO = HarnessInfo(
    name="deepseek",
    version=ADAPTER_VERSION,
    description=(
        "DeepSeek Harness (DSH) developer-preview SDK runtime adapter "
        f"(pinned deepseek-harness-sdk {SUPPORTED_SDK_VERSION})."
    ),
    capabilities=frozenset(
        {
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.MCP_TOOLS,
        }
    ),
    optional_host_capabilities=frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    ),
)

__all__ = ["DEEPSEEK_HARNESS_INFO"]
