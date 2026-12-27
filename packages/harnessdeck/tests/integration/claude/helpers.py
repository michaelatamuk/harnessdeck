"""Shared scenario helpers for Claude adapter integration tests."""

from __future__ import annotations

from typing import Any

from harnessdeck import HarnessContext, HostTool


def make_context(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "claude-test",
        "workspace": ".",
        "instructions": "You are a test agent for HarnessDeck.",
    }
    values.update(overrides)
    return HarnessContext(**values)


def add_tool() -> HostTool:
    return HostTool(
        name="add",
        description="Add two numbers.",
        input_schema={
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
        handler=lambda a, b: a + b,
    )


__all__ = ["add_tool", "make_context"]
