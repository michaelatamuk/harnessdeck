"""Hook callback mapping parsing for the Claude adapter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError

HOOK_EVENTS = frozenset(
    {
        "PreToolUse",
        "PostToolUse",
        "PostToolUseFailure",
        "UserPromptSubmit",
        "Stop",
        "SubagentStop",
        "PreCompact",
        "Notification",
        "SubagentStart",
        "PermissionRequest",
    }
)


def hooks(value: Any) -> Mapping[str, tuple[Any, ...]] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping) or not value:
        raise ConfigurationError("hooks must map hook event names to callback sequences")
    result: dict[str, tuple[Any, ...]] = {}
    for event, callbacks in value.items():
        if not isinstance(event, str) or event not in HOOK_EVENTS:
            raise ConfigurationError(
                f"hooks event must be one of: {', '.join(sorted(HOOK_EVENTS))}"
            )
        if isinstance(callbacks, (str, bytes)) or not isinstance(callbacks, Sequence):
            raise ConfigurationError(f"hooks.{event} must be a sequence of async callables")
        entries = tuple(callbacks)
        if not entries or any(not callable(item) for item in entries):
            raise ConfigurationError(f"hooks.{event} entries must be async callables")
        result[event] = entries
    return MappingProxyType(result)


__all__ = ["HOOK_EVENTS", "hooks"]
