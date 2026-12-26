"""Static identity and capability card of the openJiuwen harness adapter."""

from __future__ import annotations

from ...core.enums.capability import Capability
from ...core.models.harness_info import HarnessInfo
from .constants import ADAPTER_VERSION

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
            Capability.HOST_TOOLS,
            Capability.MCP_TOOLS,
        }
    ),
)

__all__ = ["OPENJIUWEN_HARNESS_INFO"]
