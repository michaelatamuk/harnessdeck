"""Static identity and capability card of the Codex app-server adapter."""

from __future__ import annotations

from ...core.enums.operations.capability import Capability
from ...core.enums.operations.host_capability import HostCapability
from ...core.models.harness.harness_info import HarnessInfo
from .support.constants import ADAPTER_VERSION

CODEX_HARNESS_INFO = HarnessInfo(
    name="codex",
    version=ADAPTER_VERSION,
    description="Codex CLI agent runtime over the codex app-server JSON-RPC protocol.",
    capabilities=frozenset(
        {
            Capability.STEER,
            Capability.GRACEFUL_ABORT,
            Capability.FORCE_ABORT,
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.DELETE_SESSION,
            Capability.HOST_TOOLS,
            Capability.MCP_TOOLS,
            Capability.MODEL_SELECTION,
            Capability.MODEL_DISCOVERY,
            Capability.STRUCTURED_OUTPUT,
        }
    ),
    optional_host_capabilities=frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    ),
)

__all__ = ["CODEX_HARNESS_INFO"]
