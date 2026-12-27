"""Fake host-tool execution for the fake Claude client."""

from __future__ import annotations

import re
from typing import Any


async def run_tool(client: Any, prompt: str, lowered: str, model: str) -> list[Any] | None:
    sdk = client._sdk
    options = client.options
    mcp_servers = getattr(options, "mcp_servers", None) or {}
    server = mcp_servers.get("harnessdeck") if isinstance(mcp_servers, dict) else None
    tools = server.get("tools") if isinstance(server, dict) else None
    if not tools:
        return None
    wanted = "explode" if "explode" in lowered else "add"
    tool = next((item for item in tools if item.name == wanted), tools[0])
    if tool.name == "explode":
        arguments: dict[str, Any] = {}
    else:
        match = re.search(r"\badd\s+(\d+)\s+and\s+(\d+)", prompt)
        arguments = (
            {"a": int(match.group(1)), "b": int(match.group(2))}
            if match
            else {"a": 1, "b": 2}
        )
    full_name = f"mcp__harnessdeck__{tool.name}"
    messages: list[Any] = [
        sdk["AssistantMessage"](
            content=[sdk["ToolUseBlock"](id="toolu_1", name=full_name, input=arguments)],
            model=model,
            session_id=client.session_id,
        )
    ]
    allowed = list(getattr(options, "allowed_tools", None) or [])
    can_use_tool = getattr(options, "can_use_tool", None)
    if can_use_tool is not None and full_name not in allowed:
        context = sdk["ToolPermissionContext"](tool_use_id="toolu_1")
        permission = await can_use_tool(full_name, arguments, context)
        if client._interrupted.is_set():
            return [*messages, plain_result(client, "interrupted", model=model)]
        if permission.behavior == "deny":
            message = permission.message or "Permission denied"
            messages.extend(
                [
                    sdk["UserMessage"](
                        content=[
                            sdk["ToolResultBlock"](
                                tool_use_id="toolu_1", content=message, is_error=True
                            )
                        ]
                    ),
                    sdk["AssistantMessage"](
                        content=[sdk["TextBlock"]("The tool call was denied.")],
                        model=model,
                        session_id=client.session_id,
                    ),
                    plain_result(client, "The tool call was denied.", model=model),
                ]
            )
            return messages
    result = await tool.handler(arguments)
    content = result.get("content") or []
    text = str(content[0].get("text", "")) if content and isinstance(content[0], dict) else ""
    is_error = bool(result.get("is_error"))
    final = f"Tool failed: {text}" if is_error else f"The answer is {text}."
    messages.extend(
        [
            sdk["UserMessage"](
                content=[
                    sdk["ToolResultBlock"](
                        tool_use_id="toolu_1", content=text, is_error=is_error
                    )
                ]
            ),
            sdk["AssistantMessage"](
                content=[sdk["TextBlock"](final)],
                model=model,
                session_id=client.session_id,
            ),
            plain_result(client, final, model=model),
        ]
    )
    return messages


def plain_result(client: Any, text: str, *, model: str) -> Any:
    return client._sdk["ResultMessage"](
        subtype="success",
        duration_ms=12,
        duration_api_ms=8,
        is_error=False,
        num_turns=1,
        session_id=client.session_id or "",
        stop_reason="end_turn",
        total_cost_usd=0.000123,
        usage={"input_tokens": 5, "output_tokens": 3, "total_tokens": 8},
        result=text,
        model_usage={model: {"inputTokens": 5, "outputTokens": 3}},
    )


__all__ = ["plain_result", "run_tool"]
