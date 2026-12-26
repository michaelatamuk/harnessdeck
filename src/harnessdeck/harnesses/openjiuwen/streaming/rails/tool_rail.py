"""Agent rail that mirrors openJiuwen tool lifecycle onto the session stream."""

from __future__ import annotations

from typing import Any

from ...support.constants import TOOL_CALL_FRAME, TOOL_ERROR_FRAME, TOOL_RESULT_FRAME
from ...support.serialization import json_safe, safe_error_message
from .tool_stream_state import OpenJiuwenToolStreamState


def make_tool_rail(sdk: dict[str, Any], state: OpenJiuwenToolStreamState | None = None) -> Any:
    """Create a rail that mirrors tool lifecycle onto the session stream."""

    AgentRail: Any = sdk["AgentRail"]
    ToolCallInputs = sdk["ToolCallInputs"]
    OutputSchema = sdk["OutputSchema"]
    stream_state = state if state is not None else OpenJiuwenToolStreamState()

    class _ToolObservationRail(AgentRail):  # type: ignore[misc]
        priority = 5

        async def before_tool_call(self, ctx: Any) -> None:
            session = ctx.session
            inputs = ctx.inputs
            if session is None or not isinstance(inputs, ToolCallInputs):
                return
            call_id = stream_state.call_id(inputs, create=True)
            if call_id in stream_state.started:
                return
            stream_state.started.add(call_id)
            await session.write_stream(
                OutputSchema(
                    type=TOOL_CALL_FRAME,
                    index=0,
                    payload={
                        "tool_call_id": call_id,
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
            call_id = stream_state.call_id(inputs, create=False)
            if (
                call_id in stream_state.denied
                or call_id in stream_state.failed
                or call_id not in stream_state.started
            ):
                return
            await session.write_stream(
                OutputSchema(
                    type=TOOL_RESULT_FRAME,
                    index=0,
                    payload={
                        "tool_call_id": call_id,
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
            call_id = stream_state.call_id(inputs, create=False)
            if (
                call_id in stream_state.denied
                or call_id in stream_state.failed
                or call_id not in stream_state.started
            ):
                return
            stream_state.failed.add(call_id)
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
                        "tool_call_id": call_id,
                        "tool_name": getattr(inputs, "tool_name", "tool"),
                        "error": error,
                    },
                )
            )

    return _ToolObservationRail()
