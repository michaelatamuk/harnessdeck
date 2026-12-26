"""Tool allowlist and host-approval policy rail for the openJiuwen adapter."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...support.constants import TOOL_ERROR_FRAME
from ...support.serialization import parse_tool_args
from .tool_stream_state import OpenJiuwenToolStreamState


def make_tool_policy_rail(
    sdk: dict[str, Any],
    state: OpenJiuwenToolStreamState,
    *,
    harness: Any,
    require_approval: bool,
    allowed_tools: tuple[str, ...] | None,
    exempt_tools: frozenset[str] = frozenset(),
) -> Any:
    """Create a rail enforcing the optional allowlist and host approval gate."""

    AgentRail: Any = sdk["AgentRail"]
    ToolCallInputs = sdk["ToolCallInputs"]
    ToolMessage = sdk["ToolMessage"]

    class _ToolPolicyRail(AgentRail):  # type: ignore[misc]
        priority = 4

        async def before_tool_call(self, ctx: Any) -> None:
            inputs = ctx.inputs
            if not isinstance(inputs, ToolCallInputs):
                return
            tool_name = str(getattr(inputs, "tool_name", "tool") or "tool")
            if tool_name in exempt_tools:
                return
            call_id = state.call_id(inputs, create=True)
            if call_id in state.denied:
                _deny(ctx, call_id, tool_name, "tool call was denied")
                return
            if allowed_tools is not None and tool_name not in allowed_tools:
                await _deny_and_emit(
                    ctx, call_id, tool_name, f"tool denied: {tool_name} is not in allowed_tools"
                )
                return
            if require_approval and call_id not in state.approved:
                parsed = parse_tool_args(getattr(inputs, "tool_args", None))
                arguments = dict(parsed) if isinstance(parsed, Mapping) else {"value": parsed}
                response = await harness.request_approval(
                    tool_call_id=call_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    reason="openjiuwen tool requires host approval",
                    cancel_on_abort=False,
                )
                if response.approved:
                    state.approved.add(call_id)
                    return
                await _deny_and_emit(
                    ctx,
                    call_id,
                    tool_name,
                    f"approval denied: {response.reason or 'denied'}",
                )

    async def _deny_and_emit(ctx: Any, call_id: str, tool_name: str, message: str) -> None:
        state.denied.add(call_id)
        session = ctx.session
        if session is not None:
            await session.write_stream(
                sdk["OutputSchema"](
                    type=TOOL_ERROR_FRAME,
                    index=0,
                    payload={
                        "tool_call_id": call_id,
                        "tool_name": tool_name,
                        "error": message,
                    },
                )
            )
        _deny(ctx, call_id, tool_name, message)

    def _deny(ctx: Any, call_id: str, tool_name: str, message: str) -> None:
        tool_message = ToolMessage(content=message, tool_call_id=call_id)
        ctx.inputs.tool_result = message
        ctx.inputs.tool_msg = tool_message
        skip_requests = ctx.extra.get("_skip_tool_calls")
        if not isinstance(skip_requests, dict):
            skip_requests = {}
            ctx.extra["_skip_tool_calls"] = skip_requests
        skip_requests[call_id] = True

    return _ToolPolicyRail()


__all__ = ["make_tool_policy_rail"]
