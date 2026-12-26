"""Factory and capability declaration for generic ACP harnesses."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .config import AcpConfig
from .harness import AcpHarness
from .metadata import ACP_HARNESS_INFO


class AcpAdapter:
    """Factory for generic Agent Client Protocol (ACP v1) harnesses."""

    info = ACP_HARNESS_INFO

    def create(self, config: Mapping[str, Any] | None = None) -> AcpHarness:
        return AcpHarness(AcpConfig.from_mapping(config))


__all__ = ["AcpAdapter"]
