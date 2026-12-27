"""Factory and capability declaration for Claude Agent SDK harnesses."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .config import ClaudeConfig
from .harness import ClaudeHarness
from .metadata import CLAUDE_HARNESS_INFO


class ClaudeAdapter:
    """Factory for Claude Agent SDK harnesses."""

    info = CLAUDE_HARNESS_INFO

    def create(self, config: Mapping[str, Any] | None = None) -> ClaudeHarness:
        return ClaudeHarness(ClaudeConfig.from_mapping(config))


__all__ = ["ClaudeAdapter"]
