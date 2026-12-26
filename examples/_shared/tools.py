"""Portable ``HostTool`` demo tools shared by all examples."""

from __future__ import annotations

from typing import Any

from harnessdeck import HostTool


def make_add_tool() -> HostTool:
    """Add two numbers."""

    def _add(a: float, b: float) -> float:
        return a + b

    return HostTool(
        name="add",
        description="Add two numbers and return their sum.",
        input_schema={
            "type": "object",
            "properties": {
                "a": {"type": "number", "description": "First addend"},
                "b": {"type": "number", "description": "Second addend"},
            },
            "required": ["a", "b"],
        },
        handler=_add,
    )


def make_deploy_tool() -> HostTool:
    """Deploy to a target environment."""

    def _deploy(target: str) -> str:
        return f"deployed to {target}"

    return HostTool(
        name="deploy",
        description="Deploy the current build to a target environment.",
        input_schema={
            "type": "object",
            "properties": {"target": {"type": "string", "description": "Environment name"}},
            "required": ["target"],
        },
        handler=_deploy,
    )


def make_record_color_tool() -> HostTool:
    """Record the user's favorite color."""

    def _record(**_kwargs: Any) -> str:
        return "favorite color recorded"

    return HostTool(
        name="record_color",
        description="Record the user's favorite color.",
        input_schema={"type": "object", "properties": {}},
        handler=_record,
    )


__all__ = ["make_add_tool", "make_deploy_tool", "make_record_color_tool"]
