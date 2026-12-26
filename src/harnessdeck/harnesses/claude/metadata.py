"""Static identity and capability card of the Claude Agent SDK adapter."""

from __future__ import annotations

from ...core.enums.operations.capability import Capability
from ...core.enums.operations.host_capability import HostCapability
from ...core.models.harness.harness_info import HarnessInfo
from .support.constants import ADAPTER_VERSION

CLAUDE_HARNESS_INFO = HarnessInfo(
    name="claude",
    version=ADAPTER_VERSION,
    description="Claude Code agent runtime via the optional claude-agent-sdk package.",
    capabilities=frozenset(
        {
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
            Capability.BUDGETS,
            Capability.HOOKS,
        }
    ),
    optional_host_capabilities=frozenset({HostCapability.TOOL_APPROVAL}),
)

__all__ = ["CLAUDE_HARNESS_INFO"]
