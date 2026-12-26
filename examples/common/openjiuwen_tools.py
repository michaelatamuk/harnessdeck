"""openJiuwen-specific tools, rails, and logging used by example profiles."""

from __future__ import annotations

from typing import Any

from harnessdeck.harnesses.openjiuwen import OpenJiuwenLogging


def prepare_openjiuwen_logging() -> None:
    """Silence openJiuwen import-time stdout logs before importing native tools."""

    OpenJiuwenLogging.apply(console_logs=False)


def make_add_tool() -> Any:
    """Native openJiuwen tool that adds two numbers."""

    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    card = ToolCard(
        name="add",
        description="Add two numbers and return their sum.",
        input_params={
            "type": "object",
            "properties": {
                "a": {"type": "number", "description": "First addend"},
                "b": {"type": "number", "description": "Second addend"},
            },
            "required": ["a", "b"],
        },
    )
    return LocalFunction(card=card, func=lambda a, b: a + b)


def make_deploy_tool() -> Any:
    """Native openJiuwen tool used by the approvals and interrupt examples."""

    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    card = ToolCard(
        name="deploy",
        description="Deploy the current build to a target environment.",
        input_params={
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Environment name"},
            },
            "required": ["target"],
        },
    )
    return LocalFunction(card=card, func=lambda target: f"deployed to {target}")


def make_record_color_tool() -> Any:
    """Native openJiuwen tool intercepted by the ask-user example rail."""

    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    card = ToolCard(
        name="record_color",
        description="Record the user's favorite color.",
        input_params={"type": "object", "properties": {}},
    )

    def _record(**kwargs: Any) -> str:
        return "favorite color recorded"

    return LocalFunction(card=card, func=_record)


def make_permission_interrupt_rail(
    *,
    owner: str = "harnessdeck.examples.permission",
    message: str = "Approve native openJiuwen tool call?",
) -> Any:
    """Native rail that raises a permission interrupt on every tool call."""

    from .openjiuwen_rails import PermissionInterruptRail

    return PermissionInterruptRail(owner=owner, message=message)


def make_ask_user_interrupt_rail(
    *,
    tool_name: str = "record_color",
    question: str = "What is your favorite color?",
    owner: str = "harnessdeck.examples.ask_user",
) -> Any:
    """Native rail that pauses a tool call to ask the host user a question."""

    from .openjiuwen_rails import AskUserInterruptRail

    return AskUserInterruptRail(tool_name=tool_name, question=question, owner=owner)


__all__ = [
    "make_add_tool",
    "make_ask_user_interrupt_rail",
    "make_deploy_tool",
    "make_permission_interrupt_rail",
    "make_record_color_tool",
    "prepare_openjiuwen_logging",
]
