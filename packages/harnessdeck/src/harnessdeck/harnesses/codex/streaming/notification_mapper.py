"""Map Codex app-server notifications into normalized HarnessDeck events."""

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
from .tool_events import TOOL_ITEM_KINDS, CodexToolEventMapper
from .turn_state import CodexTurnState
from .usage_mapper import usage_from_notification

_IGNORED_NOTIFICATIONS = frozenset(
    {
        "thread/started",
        "turn/started",
        "thread/status/changed",
        "serverRequest/resolved",
    }
)


class CodexNotificationMapper:
    """Translate Codex JSON-RPC notifications into events and turn state."""

    def __init__(self) -> None:
        self._tools = CodexToolEventMapper()

    async def handle(
        self, method: str, params: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        if method == "item/agentMessage/delta":
            await self._answer_delta(params, state, emit)
        elif method in {"item/reasoning/textDelta", "item/reasoning/summaryTextDelta"}:
            await self._reasoning_delta(params, state, emit)
        elif method == "item/started":
            await self._item_started(params, state, emit)
        elif method == "item/completed":
            await self._item_completed(params, state, emit)
        elif method == "thread/tokenUsage/updated":
            usage, total_after = usage_from_notification(params, state.usage_baseline)
            state.usage = usage
            if total_after is not None:
                state.usage_total_after = total_after
        elif method == "turn/completed":
            turn = params.get("turn")
            state.turn_completed = turn if isinstance(turn, Mapping) else {}
            if isinstance(turn, Mapping) and isinstance(turn.get("id"), str):
                state.turn_id = turn["id"]
        elif method == "error":
            error = params.get("error")
            if isinstance(error, Mapping):
                state.last_error = dict(error)
        elif method == "model/rerouted":
            from_model = params.get("fromModel")
            to_model = params.get("toModel")
            if isinstance(to_model, str) and to_model:
                state.rerouted_from = from_model if isinstance(from_model, str) else None
                state.model = to_model
            await emit(_raw(method, params))
        elif method in _IGNORED_NOTIFICATIONS:
            return
        else:
            await emit(_raw(method, params))

    async def _answer_delta(
        self, params: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        delta = params.get("delta")
        if not isinstance(delta, str) or not delta:
            return
        item_id = str(params.get("itemId") or "agentMessage")
        state.text_deltas.append(delta)
        state.deltas_by_item.setdefault(item_id, []).append(delta)
        await emit(_delta("answer", OutputChannel.ANSWER, delta))

    async def _reasoning_delta(
        self, params: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        delta = params.get("delta")
        if not isinstance(delta, str) or not delta:
            return
        item_id = str(params.get("itemId") or "reasoning")
        state.reasoning_streamed_items.add(item_id)
        await emit(_delta("reasoning", OutputChannel.REASONING, delta))

    async def _item_started(
        self, params: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        item = params.get("item")
        if not isinstance(item, Mapping):
            return
        kind = str(item.get("type", ""))
        if kind in TOOL_ITEM_KINDS:
            await self._tools.item_started(item, state, emit)
            return
        if kind in {"agentMessage", "reasoning"}:
            return
        await emit(_item_raw(item, "started"))

    async def _item_completed(
        self, params: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        item = params.get("item")
        if not isinstance(item, Mapping):
            return
        kind = str(item.get("type", ""))
        if kind == "agentMessage":
            await self._agent_message_completed(item, state, emit)
            return
        if kind == "reasoning":
            await self._reasoning_completed(item, state, emit)
            return
        if kind in TOOL_ITEM_KINDS:
            await self._tools.item_completed(item, state, emit)
            return
        await emit(_item_raw(item, "completed"))

    async def _agent_message_completed(
        self, item: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        text = item.get("text")
        if not isinstance(text, str) or not text:
            return
        raw_phase = item.get("phase")
        phase = raw_phase if isinstance(raw_phase, str) and raw_phase else None
        state.assistant_messages.append((phase, text))
        item_id = str(item.get("id") or "")
        if item_id in state.deltas_by_item:
            return
        if not text:
            return
        state.text_deltas.append(text)
        state.deltas_by_item.setdefault(item_id or "agentMessage", []).append(text)
        await emit(_delta("answer", OutputChannel.ANSWER, text))

    async def _reasoning_completed(
        self, item: Mapping[str, Any], state: CodexTurnState, emit: Emit
    ) -> None:
        item_id = str(item.get("id") or "")
        if item_id in state.reasoning_streamed_items:
            return
        for key in ("content", "summary"):
            values = item.get(key)
            if not isinstance(values, list):
                continue
            text = "".join(value for value in values if isinstance(value, str))
            if text:
                state.reasoning_streamed_items.add(item_id)
                await emit(_delta("reasoning", OutputChannel.REASONING, text))
                return


def _delta(output_id: str, channel: OutputChannel, content: str) -> OutputEvent:
    return OutputEvent(
        output_id=output_id,
        kind=OutputKind.TEXT,
        channel=channel,
        operation=OutputOperation.DELTA,
        content=content,
    )


def _raw(method: str, params: Mapping[str, Any]) -> RawEvent:
    return RawEvent(
        harness="codex",
        name=method.replace("/", "."),
        data=json_safe(dict(params)),
    )


def _item_raw(item: Mapping[str, Any], phase: str) -> RawEvent:
    kind = str(item.get("type") or "unknown")
    summary: dict[str, Any] = {"id": item.get("id"), "type": item.get("type")}
    for key in ("status", "tool", "query", "plan", "text"):
        if key in item:
            summary[key] = json_safe(item.get(key))
    return RawEvent(harness="codex", name=f"item.{kind}.{phase}", data=summary)


__all__ = ["CodexNotificationMapper"]
