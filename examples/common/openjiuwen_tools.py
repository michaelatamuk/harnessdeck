"""openJiuwen-specific tool, rail, and logging helpers for example profiles."""

from __future__ import annotations

from typing import Any

from harnessdeck.harnesses.openjiuwen import OpenJiuwenLogging


def prepare_openjiuwen_logging() -> None:
    """Silence openJiuwen import-time stdout logs before importing native tools."""

    OpenJiuwenLogging.apply(console_logs=False)


def make_native_add_tool() -> Any:
    """Native openJiuwen LocalFunction tool used by the native-tools example."""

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
    "make_ask_user_interrupt_rail",
    "make_native_add_tool",
    "make_permission_interrupt_rail",
    "prepare_openjiuwen_logging",
]
