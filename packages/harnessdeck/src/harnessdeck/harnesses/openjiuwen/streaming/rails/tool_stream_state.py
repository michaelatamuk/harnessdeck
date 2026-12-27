"""Shared tool-call identity state for the openJiuwen stream rails."""

from __future__ import annotations

import uuid
from typing import Any


class OpenJiuwenToolStreamState:
    """Track stable tool-call IDs, emitted starts, approvals, and denials per turn."""

    def __init__(self) -> None:
        self._fallback_ids: dict[tuple[str, int], str] = {}
        self.started: set[str] = set()
        self.approved: set[str] = set()
        self.denied: set[str] = set()
        self.failed: set[str] = set()

    def call_id(self, inputs: Any, *, create: bool) -> str:
        tool_call = getattr(inputs, "tool_call", None)
        call_id = getattr(tool_call, "id", None)
        if isinstance(call_id, str) and call_id:
            return call_id
        key = (str(getattr(inputs, "tool_name", "tool")), int(getattr(inputs, "react_iteration", 0) or 0))
        if create or key not in self._fallback_ids:
            self._fallback_ids[key] = f"call-{uuid.uuid4().hex[:8]}"
        return self._fallback_ids[key]


__all__ = ["OpenJiuwenToolStreamState"]
