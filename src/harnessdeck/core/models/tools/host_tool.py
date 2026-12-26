"""Portable host-provided tool declaration shared by harness adapters."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

_DEFAULT_SCHEMA: dict[str, Any] = {"type": "object", "properties": {}}


@dataclass(frozen=True, slots=True)
class HostTool:
    """A host tool that any ``HOST_TOOLS``-capable harness adapter can register.

    ``handler`` receives the tool arguments as keyword arguments and may be
    synchronous or asynchronous. The return value is passed through to the
    harness; adapters may serialize it for events.
    """

    name: str
    description: str
    handler: Callable[..., Any] = field(repr=False, compare=False)
    input_schema: Mapping[str, Any] = field(default_factory=lambda: dict(_DEFAULT_SCHEMA))

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("host tool name must be a non-empty string")
        if not isinstance(self.description, str):
            raise ValueError("host tool description must be a string")
        if not isinstance(self.input_schema, Mapping):
            raise ValueError("host tool input_schema must be a mapping")
        if not callable(self.handler):
            raise ValueError("host tool handler must be callable")
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "input_schema", dict(self.input_schema))

    async def invoke(self, arguments: Mapping[str, Any] | None = None) -> Any:
        """Call the handler with keyword arguments and await an awaitable result."""

        result = self.handler(**dict(arguments or {}))
        if inspect.isawaitable(result):
            return await result
        return result


__all__ = ["HostTool"]
