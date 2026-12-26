"""Extract text, reasoning, usage, and tool data from DeepSeek events."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from ..support.serialization import safe_error_message


def extract_message_text(message: Mapping[str, Any]) -> str:
    content = message.get("content")
    if not isinstance(content, Sequence) or isinstance(content, (str, bytes)):
        return ""
    parts: list[str] = []
    for block in content:
        if isinstance(block, Mapping) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                parts.append(text)
    return "".join(parts)


def extract_stream_chunks(stream: Any) -> tuple[list[str], list[str]]:
    """Return (text_delta_chunks, reasoning_delta_chunks) from a stream record list."""

    text_chunks: list[str] = []
    reasoning_chunks: list[str] = []
    if not isinstance(stream, Sequence) or isinstance(stream, (str, bytes)):
        return text_chunks, reasoning_chunks
    for record in stream:
        if not isinstance(record, Mapping):
            continue
        kind = record.get("type")
        if kind == "text-chunks":
            text_chunks.extend(_texts(record.get("texts")))
        elif kind == "reasoning-chunks":
            reasoning_chunks.extend(_texts(record.get("texts")))
        elif kind == "chunk":
            chunk = record.get("chunk")
            if isinstance(chunk, Mapping):
                chunk_type = chunk.get("type")
                if chunk_type == "text-delta":
                    value = chunk.get("text")
                    if isinstance(value, str):
                        text_chunks.append(value)
                elif chunk_type == "reasoning-delta":
                    value = chunk.get("text")
                    if isinstance(value, str):
                        reasoning_chunks.append(value)
    return text_chunks, reasoning_chunks


def message_text_chunks(message: Mapping[str, Any]) -> list[str]:
    content = message.get("content")
    if not isinstance(content, Sequence) or isinstance(content, (str, bytes)):
        return []
    chunks: list[str] = []
    for block in content:
        if isinstance(block, Mapping) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str) and text:
                chunks.append(text)
    return chunks


def token_usage_from(raw: Any) -> tuple[int, int, int]:
    if not isinstance(raw, Mapping):
        return 0, 0, 0
    input_tokens = _int(raw.get("inputTokens"))
    input_tokens += _int(raw.get("cacheReadTokens"))
    input_tokens += _int(raw.get("cacheWriteTokens"))
    output_tokens = _int(raw.get("outputTokens"))
    total_tokens = _int(raw.get("totalTokens"))
    if total_tokens == 0:
        total_tokens = input_tokens + output_tokens
    return input_tokens, output_tokens, total_tokens


def normalize_tool_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return {}
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return {"raw": raw}
        return dict(parsed) if isinstance(parsed, Mapping) else {"value": parsed}
    if raw is None:
        return {}
    return {"value": raw}


def tool_result_from_event(data: Mapping[str, Any]) -> tuple[str, Any]:
    """Return ``(call_id, result_or_error)`` for a ``tool/result`` event."""

    message = data.get("message")
    message_map = message if isinstance(message, Mapping) else {}
    source = message_map.get("source")
    source_map = source if isinstance(source, Mapping) else {}
    call_id = str(
        message_map.get("toolCallId")
        or source_map.get("callId")
        or data.get("callId")
        or "deepseek-tool"
    )
    content = message_map.get("content")
    text_parts: list[str] = []
    if isinstance(content, Sequence) and not isinstance(content, (str, bytes)):
        for block in content:
            if isinstance(block, Mapping) and block.get("type") == "text":
                value = block.get("text")
                if isinstance(value, str):
                    text_parts.append(value)
    text = "".join(text_parts)
    is_error = bool(message_map.get("isError"))
    error = data.get("error")
    if is_error or isinstance(error, Mapping):
        if isinstance(error, Mapping):
            reason = error.get("reason") or error.get("message") or error.get("code")
            message_text = safe_error_message(str(reason)) if reason else "deepseek tool failed"
        else:
            message_text = safe_error_message(text) if text else "deepseek tool failed"
        return call_id, ("error", message_text)
    stripped = text.strip()
    if not stripped:
        return call_id, ("result", "")
    try:
        return call_id, ("result", json.loads(stripped))
    except json.JSONDecodeError:
        return call_id, ("result", text)


def _texts(values: Any) -> list[str]:
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        return []
    return [item for item in values if isinstance(item, str)]


def _int(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0


__all__ = [
    "extract_message_text",
    "extract_stream_chunks",
    "message_text_chunks",
    "normalize_tool_arguments",
    "token_usage_from",
    "tool_result_from_event",
]
