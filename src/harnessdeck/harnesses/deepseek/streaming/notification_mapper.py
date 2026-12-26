"""Map DeepSeek SDK notifications and session events to HarnessDeck events."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.events.envelope.raw_event import RawEvent
from ....core.events.output.output_channel import OutputChannel
from ....core.events.output.output_event import OutputEvent
from ....core.events.output.output_kind import OutputKind
from ....core.events.output.output_operation import OutputOperation
from ....runtime.supervision.emitter import Emit
from ..support.serialization import json_safe
from .content_extractor import (
    extract_message_text,
    extract_stream_chunks,
    message_text_chunks,
    normalize_tool_arguments,
    token_usage_from,
    tool_result_from_event,
)
from .tool_events import ensure_started, finish
from .turn_state import DeepSeekTurnState

_IGNORED_EVENTS = frozenset(
    {
        "user/message",
        "system/message",
        "developer/message",
        "step/start",
        "step/end",
        "request/header",
        "request/context",
        "session/end-seed",
        "agent/inbox/spliced",
    }
)


class DeepSeekNotificationMapper:
    """Translate SDK notifications into normalized HarnessDeck payloads."""

    async def handle(
        self,
        notification: Any,
        root_session_id: str,
        state: DeepSeekTurnState,
        emit: Emit,
    ) -> None:
        method, payload = _split_notification(notification)
        if method == "session.event":
            await self._session_event(payload, root_session_id, state, emit)
        elif method in {"session.status", "session.query.completed", "user-question.cancelled"}:
            return
        elif method == "subagent.started":
            await emit(RawEvent(harness="deepseek", name="subagent.started", data=json_safe(payload)))
        elif method == "subagent.finished":
            await emit(RawEvent(harness="deepseek", name="subagent.finished", data=json_safe(payload)))
        else:
            await emit(
                RawEvent(
                    harness="deepseek",
                    name=f"deepseek.{method}",
                    data=json_safe(payload),
                )
            )

    async def _session_event(
        self,
        payload: Mapping[str, Any],
        root_session_id: str,
        state: DeepSeekTurnState,
        emit: Emit,
    ) -> None:
        session_id = payload.get("sessionId")
        event = payload.get("event")
        if not isinstance(event, Mapping):
            return
        event_type = str(event.get("type") or "")
        data = event.get("data")
        data_map = data if isinstance(data, Mapping) else {}
        seq = event.get("seq")
        if isinstance(seq, int) and not isinstance(seq, bool) and seq > state.last_seq:
            state.last_seq = seq
        if session_id != root_session_id:
            await emit(
                RawEvent(
                    harness="deepseek",
                    name="subagent.event",
                    data={
                        "session_id": session_id,
                        "event_type": event_type,
                        "seq": seq,
                        "data": json_safe(data_map),
                    },
                )
            )
            return
        if event_type == "assistant/message":
            await self._assistant_message(data_map, state, emit)
        elif event_type == "tool/call":
            await self._tool_call(data_map, state, emit)
        elif event_type == "tool/result":
            await self._tool_result(data_map, state, emit)
        elif event_type == "turn/start":
            turn = data_map.get("turn")
            if isinstance(turn, int) and not isinstance(turn, bool):
                state.turn_number = turn
        elif event_type == "turn/end":
            reason = data_map.get("reason")
            state.turn_end_reason = dict(reason) if isinstance(reason, Mapping) else {}
        elif event_type in _IGNORED_EVENTS:
            return
        else:
            await emit(
                RawEvent(
                    harness="deepseek",
                    name=f"deepseek.{event_type}",
                    data=json_safe(data_map),
                )
            )

    async def _assistant_message(
        self, data: Mapping[str, Any], state: DeepSeekTurnState, emit: Emit
    ) -> None:
        message = data.get("message")
        message_map = message if isinstance(message, Mapping) else {}
        source = message_map.get("source")
        if isinstance(source, Mapping):
            provider = source.get("provider")
            model = source.get("model")
            if isinstance(provider, str) and provider:
                state.provider = provider
            if isinstance(model, str) and model:
                state.model = model
        text_chunks, reasoning_chunks = extract_stream_chunks(data.get("stream"))
        if not text_chunks:
            text_chunks = message_text_chunks(message_map)
        for chunk in text_chunks:
            if not chunk:
                continue
            state.text_deltas.append(chunk)
            await emit(_delta("answer", OutputChannel.ANSWER, chunk))
        for chunk in reasoning_chunks:
            if not chunk:
                continue
            state.reasoning_emitted = True
            await emit(_delta("reasoning", OutputChannel.REASONING, chunk))
        text = extract_message_text(message_map)
        if text:
            state.assistant_texts.append(text)
        input_tokens, output_tokens, total_tokens = token_usage_from(data.get("usage"))
        state.add_usage(input_tokens, output_tokens, total_tokens)

    async def _tool_call(
        self, data: Mapping[str, Any], state: DeepSeekTurnState, emit: Emit
    ) -> None:
        call_id = str(data.get("callId") or "deepseek-tool")
        name = str(data.get("name") or "tool")
        state.tool_names[call_id] = name
        await ensure_started(
            state, emit, call_id, name, normalize_tool_arguments(data.get("arguments"))
        )

    async def _tool_result(
        self, data: Mapping[str, Any], state: DeepSeekTurnState, emit: Emit
    ) -> None:
        call_id, outcome = tool_result_from_event(data)
        name = state.tool_names.get(call_id, "tool")
        kind, value = outcome
        if kind == "error":
            await finish(state, emit, call_id, name, error=str(value))
        else:
            await finish(state, emit, call_id, name, result=value)


def _split_notification(notification: Any) -> tuple[str, Mapping[str, Any]]:
    if isinstance(notification, Mapping):
        method = notification.get("method")
        payload = notification.get("payload")
    else:
        method = getattr(notification, "method", None)
        payload = getattr(notification, "payload", None)
    return (
        str(method or ""),
        payload if isinstance(payload, Mapping) else {},
    )


def _delta(output_id: str, channel: OutputChannel, content: str) -> OutputEvent:
    return OutputEvent(
        output_id=output_id,
        kind=OutputKind.TEXT,
        channel=channel,
        operation=OutputOperation.DELTA,
        content=content,
    )


__all__ = ["DeepSeekNotificationMapper"]
