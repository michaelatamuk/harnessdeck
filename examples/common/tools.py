"""Portable host tools shared by general examples across harnesses."""

from __future__ import annotations

from typing import Any

from harnessdeck import HostTool


def make_add_tool() -> HostTool:
    """Portable add tool usable by any ``HOST_TOOLS``-capable adapter."""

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
    """Portable deploy tool used by the approvals and native-interrupt examples."""

    def _deploy(target: str) -> str:
        return f"deployed to {target}"

    return HostTool(
        name="deploy",
        description="Deploy the current build to a target environment.",
        input_schema={
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Environment name"},
            },
            "required": ["target"],
        },
        handler=_deploy,
    )


def make_record_color_tool() -> HostTool:
    """Portable tool intercepted by the openJiuwen ask-user example rail."""

    def _record(**_kwargs: Any) -> str:
        return "favorite color recorded"

    return HostTool(
        name="record_color",
        description="Record the user's favorite color.",
        input_schema={"type": "object", "properties": {}},
        handler=_record,
    )


__all__ = ["make_add_tool", "make_deploy_tool", "make_record_color_tool"]
