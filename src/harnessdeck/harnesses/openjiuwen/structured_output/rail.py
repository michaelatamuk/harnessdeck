"""Finish an openJiuwen round as soon as structured output is captured."""

from __future__ import annotations

from typing import Any

from ..support.constants import STRUCTURED_OUTPUT_TOOL_NAME
from .capture import OpenJiuwenStructuredOutputCapture


def make_structured_output_rail(
    sdk: dict[str, Any], capture: OpenJiuwenStructuredOutputCapture
) -> Any:
    """End the ReAct round after a successful ``structured_output`` tool call."""

    AgentRail: Any = sdk["AgentRail"]
    ToolCallInputs = sdk["ToolCallInputs"]

    class _StructuredOutputFinishRail(AgentRail):  # type: ignore[misc]
        priority = 900

        async def after_tool_call(self, ctx: Any) -> None:
            inputs = ctx.inputs
            if not isinstance(inputs, ToolCallInputs):
                return
            if getattr(inputs, "tool_name", None) != STRUCTURED_OUTPUT_TOOL_NAME:
                return
            if getattr(ctx, "exception", None) is not None:
                return
            if capture.captured is None:
                return
            ctx.request_force_finish({"accepted": True})

    return _StructuredOutputFinishRail()


__all__ = ["make_structured_output_rail"]
