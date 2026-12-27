"""Factory and capability declaration for openJiuwen harness adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .config import OpenJiuwenConfig
from .harness import OpenJiuwenHarness
from .metadata import OPENJIUWEN_HARNESS_INFO


class OpenJiuwenAdapter:
    """Factory for openJiuwen ReActAgent harnesses."""

    info = OPENJIUWEN_HARNESS_INFO

    def create(self, config: Mapping[str, Any] | None = None) -> OpenJiuwenHarness:
        return OpenJiuwenHarness(OpenJiuwenConfig.from_mapping(config))
