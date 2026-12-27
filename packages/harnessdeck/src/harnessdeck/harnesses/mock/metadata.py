"""Static capability card for the mock harness."""

from __future__ import annotations

from ...core.enums.operations.capability import Capability
from ...core.enums.operations.host_capability import HostCapability
from ...core.models.harness.harness_info import HarnessInfo

MOCK_HARNESS_INFO = HarnessInfo(
    name="mock",
    version="0.1.0",
    description="Deterministic in-memory harness for tests, demos, and contract checks.",
    capabilities=frozenset(
        {
            Capability.STEER,
            Capability.GRACEFUL_ABORT,
            Capability.FORCE_ABORT,
            Capability.PAUSE_RESUME,
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.DELETE_SESSION,
            Capability.HOST_TOOLS,
            Capability.MODEL_SELECTION,
            Capability.MODEL_DISCOVERY,
        }
    ),
    optional_host_capabilities=frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    ),
)

__all__ = ["MOCK_HARNESS_INFO"]
