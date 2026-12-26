"""Wrap host hook callbacks and emit redacted hook observations."""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from typing import Any

from ....core.events.envelope.raw_event import RawEvent
from ....runtime.supervision.emitter import Emit


class ClaudeHookBridge:
    """Build Claude HookMatcher entries and optionally emit hook observations."""

    def __init__(self, sdk: dict[str, Any], hooks: Mapping[str, tuple[Any, ...]] | None) -> None:
        self._sdk = sdk
        self._hooks = hooks
        self._emit: Emit | None = None

    def set_emit(self, emit: Emit | None) -> None:
        self._emit = emit

    def build(self) -> dict[str, Any] | None:
        if not self._hooks:
            return None
        result: dict[str, Any] = {}
        for event, callbacks in self._hooks.items():
            wrapped = [self._wrap(event, callback) for callback in callbacks]
            result[event] = [self._sdk["HookMatcher"](hooks=wrapped)]
        return result

    def _wrap(self, event: str, callback: Any) -> Any:
        async def _hook(input_data: Any, tool_use_id: str | None, context: Any) -> Any:
            result = callback(input_data, tool_use_id, context)
            if inspect.isawaitable(result):
                result = await result
            emit = self._emit
            if emit is not None:
                await emit(
                    RawEvent(
                        harness="claude",
                        name="hook",
                        data={"event": event, "tool_use_id": tool_use_id},
                    )
                )
            return result

        return _hook


__all__ = ["ClaudeHookBridge"]
