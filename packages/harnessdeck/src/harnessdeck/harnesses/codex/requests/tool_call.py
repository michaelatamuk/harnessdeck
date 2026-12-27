"""Handle ``item/tool/call`` dynamic tool requests for portable HostTools."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.turn_aborted import TurnAborted
from ..app_server.rpc import CodexRpcError
from ..streaming.tool_events import (
    coerce_call_arguments,
    ensure_tool_started,
    finish_tool,
)
from ..support.serialization import compact_json, safe_error_message

if TYPE_CHECKING:
    from ..connection import CodexConnection

DYNAMIC_TOOL_CALL = "item/tool/call"


class CodexDynamicToolBridge:
    """Execute one dynamic tool call with optional host approval."""

    def __init__(self, connection: CodexConnection) -> None:
        self._connection = connection

    async def handle(self, params: Mapping[str, Any]) -> dict[str, Any]:
        binding = self._connection.active_binding
        if binding is None:
            raise CodexRpcError(-32000, "no active codex turn")
        state = binding.state
        emit = binding.emit
        call_id = str(params.get("callId") or f"codex-tool-{uuid.uuid4().hex[:12]}")
        tool_name = str(params.get("tool") or "")
        arguments = coerce_call_arguments(params.get("arguments"))
        await ensure_tool_started(state, emit, call_id, tool_name, arguments)
        tool = self._connection.tools.get(tool_name)
        if tool is None:
            error = f"unknown dynamic tool: {tool_name or '<empty>'}"
            await finish_tool(state, emit, call_id, tool_name, error=error)
            return {"success": False, "errorMessage": error}
        if self._connection.config.require_tool_approval:
            try:
                response = await self._connection.harness.request_approval(
                    tool_call_id=call_id,
                    tool_name=tool.name,
                    arguments=arguments,
                    reason="Codex dynamic tool call requires approval",
                )
            except TurnAborted:
                return {"success": False, "errorMessage": "approval cancelled"}
            if not response.approved:
                error = f"approval denied: {response.reason or 'approval denied'}"
                await finish_tool(state, emit, call_id, tool.name, error=error)
                return {"success": False, "errorMessage": error}
        try:
            result = await tool.invoke(arguments)
        except Exception as exc:
            error = safe_error_message(exc)
            if self._connection.active_binding is binding:
                await finish_tool(state, emit, call_id, tool.name, error=error)
            return {"success": False, "errorMessage": error}
        still_active = self._connection.active_binding is binding
        text = result if isinstance(result, str) else compact_json(result)
        if still_active:
            await finish_tool(state, emit, call_id, tool.name, result=result)
        return {"success": True, "contentItems": [{"type": "inputText", "text": text}]}


__all__ = ["DYNAMIC_TOOL_CALL", "CodexDynamicToolBridge"]
