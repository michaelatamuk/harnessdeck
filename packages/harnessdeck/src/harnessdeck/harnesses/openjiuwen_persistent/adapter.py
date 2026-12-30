"""Factory for the openJiuwen PersistentAgent harness adapter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..openjiuwen.config import OpenJiuwenConfig
from .harness import OpenJiuwenPersistentHarness
from .metadata import OPENJIUWEN_PERSISTENT_HARNESS_INFO


class OpenJiuwenPersistentAdapter:
    """Factory for openJiuwen PersistentAgent harnesses."""

    info = OPENJIUWEN_PERSISTENT_HARNESS_INFO

    def create(self, config: Mapping[str, Any] | None = None) -> OpenJiuwenPersistentHarness:
        return OpenJiuwenPersistentHarness(OpenJiuwenConfig.from_mapping(config))


__all__ = ["OpenJiuwenPersistentAdapter"]
