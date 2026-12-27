"""Unit tests for the portable HostTool contract."""

from __future__ import annotations

from typing import Any

import pytest

from harnessdeck import HostTool


def _add(a: int, b: int) -> int:
    return a + b


async def _async_add(a: int, b: int) -> int:
    return a + b


async def test_host_tool_invokes_sync_handler_and_normalizes_name() -> None:
    tool = HostTool(
        name="  add  ",
        description="Add numbers.",
        handler=_add,
        input_schema={"type": "object", "properties": {"a": {"type": "number"}}},
    )
    assert tool.name == "add"
    assert await tool.invoke({"a": 2, "b": 5}) == 7


async def test_host_tool_supports_sync_and_async_handlers() -> None:
    sync_tool = HostTool(name="add", description="Add", handler=_add)
    async_tool = HostTool(name="async_add", description="Add async", handler=_async_add)
    assert await sync_tool.invoke({"a": 2, "b": 3}) == 5
    assert await async_tool.invoke({"a": 2, "b": 3}) == 5


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": "  ", "description": "", "handler": _add},
        {"name": "x", "description": 5, "handler": _add},
        {"name": "x", "description": "", "handler": "not-callable"},
        {"name": "x", "description": "", "handler": _add, "input_schema": ["not", "a", "mapping"]},
    ],
)
def test_host_tool_rejects_invalid_definitions(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        HostTool(**kwargs)


async def test_host_tool_propagates_handler_errors() -> None:
    def _explode(**kwargs: Any) -> None:
        raise ValueError("tool failed")

    tool = HostTool(name="explode", description="Fail", handler=_explode)
    with pytest.raises(ValueError, match="tool failed"):
        await tool.invoke({})
