"""Factory and capability declaration for the openJiuwen DeepAgent adapter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..openjiuwen.config import OpenJiuwenConfig
from .harness import OpenJiuwenDeepHarness
from .metadata import OPENJIUWEN_DEEP_HARNESS_INFO


class OpenJiuwenDeepAdapter:
    """Factory for openJiuwen DeepAgent harnesses."""

    info = OPENJIUWEN_DEEP_HARNESS_INFO

    def create(self, config: Mapping[str, Any] | None = None) -> OpenJiuwenDeepHarness:
        return OpenJiuwenDeepHarness(OpenJiuwenConfig.from_mapping(config))


__all__ = ["OpenJiuwenDeepAdapter"]
