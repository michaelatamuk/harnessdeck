"""Map Codex thread tool items and dynamic tool requests to ToolEvents."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from ....core.events.activity.tool_event import ToolEvent
from ....core.events.lifecycle.lifecycle_phase import LifecyclePhase
from ....runtime.supervision.emitter import Emit
from ..support.serialization import (
    content_items_text,
    json_safe,
    parse_tool_result_text,
    safe_error_message,
)
from .turn_state import CodexTurnState

TOOL_ITEM_KINDS = frozenset(
    {"commandExecution", "fileChange", "mcpToolCall", "dynamicToolCall", "webSearch"}
)
_NAMES = {
    "commandExecution": "command_execution",
    "fileChange": "file_change",
    "webSearch": "web_search",
}


async def ensure_tool_started(
    state: CodexTurnState,
    emit: Emit,
    tool_call_id: str,
    name: str,
    arguments: Mapping[str, Any] | None = None,
) -> None:
    """Emit one STARTED ToolEvent per call id."""

    if tool_call_id in state.tool_started:
        return
    state.tool_started.add(tool_call_id)
    state.tool_names.setdefault(tool_call_id, name)
    await emit(
        ToolEvent(
            tool_call_id=tool_call_id,
            name=name,
            phase=LifecyclePhase.STARTED,
            arguments=dict(arguments or {}),
        )
    )


async def finish_tool(
    state: CodexTurnState,
    emit: Emit,
    tool_call_id: str,
    name: str,
    *,
    result: Any = None,
    error: str | None = None,
) -> None:
    """Emit one terminal ToolEvent per call id; duplicates are ignored."""

    if tool_call_id in state.tool_finished:
        return
    if tool_call_id not in state.tool_started:
        await ensure_tool_started(state, emit, tool_call_id, name, {})
    state.tool_finished.add(tool_call_id)
    resolved_name = state.tool_names.get(tool_call_id, name)
    if error is not None:
        await emit(
            ToolEvent(
                tool_call_id=tool_call_id,
                name=resolved_name,
                phase=LifecyclePhase.FAILED,
                error=error,
            )
        )
        return
    await emit(
        ToolEvent(
            tool_call_id=tool_call_id,
            name=resolved_name,
            phase=LifecyclePhase.COMPLETED,
            result=result,
        )
    )


class CodexToolEventMapper:
    """Translate started/completed tool ThreadItems into ToolEvents."""

    async def item_started(
        self, item: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        kind = str(item.get("type", ""))
        if kind not in TOOL_ITEM_KINDS:
            return
        await ensure_tool_started(
            state,
            emit,
            _item_id(item),
            tool_name(item, kind),
            tool_arguments(item),
        )

    async def item_completed(
        self, item: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        kind = str(item.get("type", ""))
        if kind not in TOOL_ITEM_KINDS:
            return
        call_id = _item_id(item)
        name = tool_name(item, kind)
        if call_id not in state.tool_started:
            await ensure_tool_started(state, emit, call_id, name, tool_arguments(item))
        if call_id in state.tool_finished:
            return
        error = _error_text(item, kind)
        if error is not None:
            await finish_tool(state, emit, call_id, name, error=error)
            return
        await finish_tool(state, emit, call_id, name, result=_result_value(item, kind))


def tool_name(item: Mapping[str, Any], kind: str) -> str:
    if kind in {"dynamicToolCall", "mcpToolCall"}:
        tool = item.get("tool")
        if isinstance(tool, str) and tool:
            return tool
    return _NAMES.get(kind, kind)


def tool_arguments(item: Mapping[str, Any]) -> dict[str, Any]:
    kind = str(item.get("type", ""))
    if kind == "commandExecution":
        result: dict[str, Any] = {}
        if item.get("command") is not None:
            result["command"] = json_safe(item.get("command"))
        if item.get("cwd") is not None:
            result["cwd"] = item.get("cwd")
        return result
    if kind == "fileChange":
        return {"changes": json_safe(item.get("changes") or [])}
    if kind == "webSearch":
        result = {"query": item.get("query")}
        if item.get("action") is not None:
            result["action"] = json_safe(item.get("action"))
        return result
    raw = item.get("arguments")
    if isinstance(raw, Mapping):
        return _json_dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {"value": raw}
        return _json_dict(parsed) if isinstance(parsed, Mapping) else {"value": json_safe(parsed)}
    if raw is None:
        return {}
    return {"value": json_safe(raw)}


def _json_dict(value: Mapping[str, Any]) -> dict[str, Any]:
    return {str(key): json_safe(item) for key, item in value.items()}


def coerce_call_arguments(raw: Any) -> dict[str, Any]:
    """Normalize ``item/tool/call`` arguments into keyword arguments."""

    if isinstance(raw, Mapping):
        return _json_dict(raw)
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return {}
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return {}
        return _json_dict(parsed) if isinstance(parsed, Mapping) else {}
    return {}


def _item_id(item: Mapping[str, Any]) -> str:
    value = item.get("id")
    return str(value) if value else "codex-item"


def _error_text(item: Mapping[str, Any], kind: str) -> str | None:
    status = str(item.get("status", "") or "").lower()
    if kind == "dynamicToolCall":
        if item.get("success") is False or status in {"failed", "declined", "error"}:
            text = content_items_text(item.get("contentItems"))
            return safe_error_message(text) if text else "dynamic tool call failed"
        return None
    if kind == "mcpToolCall":
        error = item.get("error")
        if error is not None or status in {"failed", "declined", "error"}:
            if isinstance(error, Mapping):
                message = error.get("message") or error.get("error") or "mcp tool call failed"
            else:
                message = error or "mcp tool call failed"
            return safe_error_message(str(message))
        return None
    if kind == "commandExecution":
        if status == "declined":
            return "command declined"
        if status in {"failed", "error"}:
            output = item.get("aggregatedOutput")
            if isinstance(output, str) and output.strip():
                return safe_error_message(output)
            exit_code = item.get("exitCode")
            return f"command failed with exit code {exit_code}" if exit_code is not None else "command failed"
        return None
    if kind == "fileChange":
        if status == "declined":
            return "file change declined"
        if status in {"failed", "error"}:
            error = item.get("error")
            return safe_error_message(str(error)) if error else "file change failed"
        return None
    return None


def _result_value(item: Mapping[str, Any], kind: str) -> Any:
    if kind == "commandExecution":
        return json_safe(
            {"exit_code": item.get("exitCode"), "output": item.get("aggregatedOutput")}
        )
    if kind == "fileChange":
        return json_safe({"changes": item.get("changes") or []})
    if kind == "webSearch":
        return json_safe({"query": item.get("query"), "action": item.get("action")})
    if kind == "dynamicToolCall":
        if item.get("structuredContent") is not None:
            return json_safe(item.get("structuredContent"))
        return parse_tool_result_text(item.get("contentItems"))
    if kind == "mcpToolCall":
        return json_safe(item.get("result"))
    return None


__all__ = [
    "TOOL_ITEM_KINDS",
    "CodexToolEventMapper",
    "coerce_call_arguments",
    "ensure_tool_started",
    "finish_tool",
    "tool_arguments",
    "tool_name",
]
