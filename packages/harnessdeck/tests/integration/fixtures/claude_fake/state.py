"""Mutable state shared by fake Claude clients and SDK helpers."""

from __future__ import annotations

import asyncio
from typing import Any


class FakeClaudeState:
    def __init__(self) -> None:
        self.options: list[Any] = []
        self.prompts: list[str] = []
        self.sessions: dict[str, dict[str, Any]] = {}
        self.deleted_sessions: list[str] = []
        self.model_changes: list[str] = []
        self.interrupts: int = 0
        self.release_slow: asyncio.Event = asyncio.Event()
        self.hook_calls: list[tuple[str, str | None]] = []
        self.server_info: dict[str, Any] | None = None

    def reset_slow(self) -> None:
        self.release_slow = asyncio.Event()


__all__ = ["FakeClaudeState"]
