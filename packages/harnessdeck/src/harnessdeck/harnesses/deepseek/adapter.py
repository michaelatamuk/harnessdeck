"""Factory and capability declaration for DeepSeek Harness harnesses."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .config import DeepSeekConfig
from .harness import DeepSeekHarness
from .metadata import DEEPSEEK_HARNESS_INFO


class DeepSeekAdapter:
    """Factory for DeepSeek Harness SDK harnesses."""

    info = DEEPSEEK_HARNESS_INFO

    def create(self, config: Mapping[str, Any] | None = None) -> DeepSeekHarness:
        return DeepSeekHarness(DeepSeekConfig.from_mapping(config))


__all__ = ["DeepSeekAdapter"]
