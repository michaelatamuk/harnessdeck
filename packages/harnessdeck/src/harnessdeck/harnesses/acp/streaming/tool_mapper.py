"""Map ACP tool call/update payloads to HarnessDeck tool lifecycle events."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ....core.events.activity.tool_event import ToolEvent
from ....core.events.envelope.raw_event import RawEvent
from ....core.events.lifecycle.lifecycle_phase import LifecyclePhase
from ....runtime.supervision.emitter import Emit
from ..support.serialization import json_safe, safe_error_message
from .turn_state import AcpTurnState


def normalize_tool_arguments(raw_input: Any) -> dict[str, Any]:
    if isinstance(raw_input, Mapping):
        return {str(key): json_safe(value) for key, value in raw_input.items()}
    if raw_input is None:
        return {}
    return {"value": json_safe(raw_input)}


def tool_call_id(update: Mapping[str, Any]) -> str:
    raw = update.get("toolCallId")
    if isinstance(raw, str) and raw.strip():
        return raw
    return "acp-tool-call"


def tool_display_name(state: AcpTurnState, update: Mapping[str, Any], call_id: str) -> str:
    raw_name = update.get("name")
    if isinstance(raw_name, str) and raw_name.strip():
        return raw_name.strip()
    existing = state.tool_names.get(call_id)
    if existing:
        return existing
    raw_title = update.get("title")
    if isinstance(raw_title, str) and raw_title.strip():
        return raw_title.strip()
    return "acp-tool"


async def ensure_started(
    state: AcpTurnState,
    emit: Emit,
    call_id: str,
    name: str,
    arguments: Mapping[str, Any] | None = None,
) -> None:
    if call_id in state.tool_started:
        return
    state.tool_started.add(call_id)
    state.tool_names[call_id] = name
    await emit(
        ToolEvent(
            tool_call_id=call_id,
            name=name,
            phase=LifecyclePhase.STARTED,
            arguments=dict(arguments or {}),
        )
    )


async def finish_tool(
    state: AcpTurnState,
    emit: Emit,
    call_id: str,
    name: str,
    *,
    result: Any = None,
    error: str | None = None,
) -> None:
    if call_id in state.tool_finished:
        return
    if call_id not in state.tool_started:
        await ensure_started(state, emit, call_id, name, {})
    state.tool_finished.add(call_id)
    resolved_name = state.tool_names.get(call_id, name)
    if error is not None:
        await emit(
            ToolEvent(
                tool_call_id=call_id,
                name=resolved_name,
                phase=LifecyclePhase.FAILED,
                error=error,
            )
        )
        return
    await emit(
        ToolEvent(
            tool_call_id=call_id,
            name=resolved_name,
            phase=LifecyclePhase.COMPLETED,
            result=result,
        )
    )


async def handle_tool_call(
    state: AcpTurnState, emit: Emit, update: Mapping[str, Any]
) -> None:
    call_id = tool_call_id(update)
    name = tool_display_name(state, update, call_id)
    arguments = normalize_tool_arguments(update.get("rawInput"))
    await ensure_started(state, emit, call_id, name, arguments)
    status = update.get("status")
    if status == "completed":
        await finish_tool(state, emit, call_id, name, result=extract_tool_result(update))
    elif status == "failed":
        await finish_tool(state, emit, call_id, name, error=extract_tool_error(update))


async def handle_tool_call_update(
    state: AcpTurnState, emit: Emit, update: Mapping[str, Any]
) -> None:
    call_id = tool_call_id(update)
    name = tool_display_name(state, update, call_id)
    if call_id not in state.tool_started:
        await ensure_started(
            state, emit, call_id, name, normalize_tool_arguments(update.get("rawInput"))
        )
    elif call_id in state.tool_names:
        state.tool_names[call_id] = name
    status = update.get("status")
    if status == "completed":
        await finish_tool(state, emit, call_id, name, result=extract_tool_result(update))
        return
    if status == "failed":
        await finish_tool(state, emit, call_id, name, error=extract_tool_error(update))
        return
    if call_id not in state.tool_finished:
        await emit(
            RawEvent(harness="acp", name="acp.tool_call_update", data=json_safe(dict(update)))
        )


def extract_tool_result(update: Mapping[str, Any]) -> Any:
    if "rawOutput" in update and update.get("rawOutput") is not None:
        return json_safe(update.get("rawOutput"))
    content = update.get("content")
    if not isinstance(content, Sequence) or isinstance(content, (str, bytes)):
        return None
    items: list[Any] = []
    texts: list[str] = []
    all_text = True
    for item in content:
        if not isinstance(item, Mapping):
            all_text = False
            continue
        kind = item.get("type")
        if kind == "content":
            inner = item.get("content")
            if isinstance(inner, Mapping) and inner.get("type") == "text":
                text = inner.get("text")
                if isinstance(text, str):
                    texts.append(text)
                    items.append({"type": "text", "text": text})
                    continue
            all_text = False
            items.append({"type": "content", "content": json_safe(inner)})
        elif kind == "diff":
            all_text = False
            items.append(
                {
                    "type": "diff",
                    "path": str(item.get("path") or ""),
                    "oldText": item.get("oldText"),
                    "newText": str(item.get("newText") or ""),
                }
            )
        elif kind == "terminal":
            all_text = False
            items.append({"type": "terminal", "terminalId": str(item.get("terminalId") or "")})
        elif kind == "session":
            all_text = False
            items.append({"type": "session", "sessionId": str(item.get("sessionId") or "")})
        else:
            all_text = False
            items.append(json_safe(item))
    if not items:
        return None
    if all_text:
        return "".join(texts)
    return items


def extract_tool_error(update: Mapping[str, Any]) -> str:
    result = extract_tool_result(update)
    if isinstance(result, str) and result.strip():
        return safe_error_message(result)
    raw_title = update.get("title")
    if isinstance(raw_title, str) and raw_title.strip():
        return safe_error_message(raw_title)
    return "ACP tool call failed"


__all__ = [
    "ensure_started",
    "extract_tool_error",
    "extract_tool_result",
    "finish_tool",
    "handle_tool_call",
    "handle_tool_call_update",
    "normalize_tool_arguments",
    "tool_call_id",
    "tool_display_name",
]
