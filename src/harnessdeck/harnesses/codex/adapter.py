"""Factory and capability declaration for Codex app-server harnesses."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .config import CodexConfig
from .harness import CodexHarness
from .metadata import CODEX_HARNESS_INFO


class CodexAdapter:
    """Factory for Codex CLI harnesses."""

    info = CODEX_HARNESS_INFO

    def create(self, config: Mapping[str, Any] | None = None) -> CodexHarness:
        return CodexHarness(CodexConfig.from_mapping(config))


__all__ = ["CodexAdapter"]
