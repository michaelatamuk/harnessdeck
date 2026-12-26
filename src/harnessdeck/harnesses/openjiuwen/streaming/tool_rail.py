"""Agent rail that mirrors openJiuwen tool lifecycle onto the session stream."""

from __future__ import annotations

import uuid
from typing import Any

from ..support.constants import TOOL_CALL_FRAME, TOOL_ERROR_FRAME, TOOL_RESULT_FRAME
from ..support.serialization import json_safe, safe_error_message


def make_tool_rail(sdk: dict[str, Any]) -> Any:
    """Create a rail that mirrors tool lifecycle onto the session stream."""

    AgentRail: Any = sdk["AgentRail"]
    ToolCallInputs = sdk["ToolCallInputs"]
    OutputSchema = sdk["OutputSchema"]

    class _ToolObservationRail(AgentRail):  # type: ignore[misc]
        priority = 5

        def __init__(self) -> None:
            self._fallback_ids: dict[tuple[str, int], str] = {}

        def _call_id(self, inputs: Any, *, create: bool) -> str:
            tool_call = getattr(inputs, "tool_call", None)
            call_id = getattr(tool_call, "id", None)
            if isinstance(call_id, str) and call_id:
                return call_id
            key = (str(getattr(inputs, "tool_name", "tool")), int(getattr(inputs, "react_iteration", 0) or 0))
            if create or key not in self._fallback_ids:
                self._fallback_ids[key] = f"call-{uuid.uuid4().hex[:8]}"
            return self._fallback_ids[key]

        async def before_tool_call(self, ctx: Any) -> None:
            session = ctx.session
            inputs = ctx.inputs
            if session is None or not isinstance(inputs, ToolCallInputs):
                return
            await session.write_stream(
                OutputSchema(
                    type=TOOL_CALL_FRAME,
                    index=0,
                    payload={
                        "tool_call_id": self._call_id(inputs, create=True),
                        "tool_name": getattr(inputs, "tool_name", "tool"),
                        "tool_args": json_safe(getattr(inputs, "tool_args", None)),
                    },
                )
            )

        async def after_tool_call(self, ctx: Any) -> None:
            session = ctx.session
            inputs = ctx.inputs
            if session is None or not isinstance(inputs, ToolCallInputs):
                return
            await session.write_stream(
                OutputSchema(
                    type=TOOL_RESULT_FRAME,
                    index=0,
                    payload={
                        "tool_call_id": self._call_id(inputs, create=False),
                        "tool_name": getattr(inputs, "tool_name", "tool"),
                        "tool_result": json_safe(getattr(inputs, "tool_result", None)),
                    },
                )
            )

        async def on_tool_exception(self, ctx: Any) -> None:
            session = ctx.session
            inputs = ctx.inputs
            if session is None or not isinstance(inputs, ToolCallInputs):
                return
            exception = getattr(ctx, "exception", None)
            error = (
                safe_error_message(exception)
                if exception is not None
                else "tool execution failed"
            )
            await session.write_stream(
                OutputSchema(
                    type=TOOL_ERROR_FRAME,
                    index=0,
                    payload={
                        "tool_call_id": self._call_id(inputs, create=False),
                        "tool_name": getattr(inputs, "tool_name", "tool"),
                        "error": error,
                    },
                )
            )

    return _ToolObservationRail()
