"""Structural protocol for a harness adapter factory."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

from ..models.harness.harness_info import HarnessInfo
from .harness import Harness


@runtime_checkable
class HarnessAdapter(Protocol):
    """Factory and capability declaration for one harness adapter."""

    @property
    def info(self) -> HarnessInfo:
        """Static identity of harnesses created by this adapter."""
        ...

    def create(self, config: Mapping[str, Any] | None = None) -> Harness:
        """Validate adapter-owned config and return an unstarted harness."""
        ...
