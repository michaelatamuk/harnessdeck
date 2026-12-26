"""Map ACP ``session/update`` payloads to HarnessDeck events."""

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
from .tool_mapper import handle_tool_call, handle_tool_call_update
from .turn_state import AcpTurnState


class AcpNotificationMapper:
    """Translate one ACP session update into normalized HarnessDeck payloads."""

    async def handle_update(
        self, update: Mapping[str, Any], state: AcpTurnState, emit: Emit
    ) -> None:
        kind = update.get("sessionUpdate")
        if kind == "agent_message_chunk":
            await self._message_chunk(update, state, emit, "answer")
        elif kind == "agent_thought_chunk":
            await self._message_chunk(update, state, emit, "reasoning")
        elif kind == "user_message_chunk":
            await emit(
                RawEvent(
                    harness="acp",
                    name="acp.user_message_chunk",
                    data=json_safe(dict(update)),
                )
            )
        elif kind == "tool_call":
            await handle_tool_call(state, emit, update)
        elif kind == "tool_call_update":
            await handle_tool_call_update(state, emit, update)
        elif kind == "usage_update":
            self._usage_update(update, state)
        elif kind == "plan":
            await emit(
                RawEvent(
                    harness="acp",
                    name="acp.plan",
                    data={"entries": json_safe(update.get("entries") or [])},
                )
            )
        elif kind == "current_mode_update":
            current = update.get("currentModeId")
            if isinstance(current, str) and current:
                state.mode = current
            await self._raw_update(update, emit)
        else:
            await self._raw_update(update, emit)

    async def _message_chunk(
        self,
        update: Mapping[str, Any],
        state: AcpTurnState,
        emit: Emit,
        channel_name: str,
    ) -> None:
        content = update.get("content")
        if isinstance(content, Mapping) and content.get("type") == "text":
            text = content.get("text")
            if isinstance(text, str):
                if text:
                    if channel_name == "answer":
                        state.answer_chunks.append(text)
                        await emit(_delta("answer", OutputChannel.ANSWER, text))
                    else:
                        state.reasoning_emitted = True
                        await emit(_delta("reasoning", OutputChannel.REASONING, text))
                return
        await emit(
            RawEvent(
                harness="acp",
                name=f"acp.{update.get('sessionUpdate', 'message_chunk')}",
                data=json_safe(dict(update)),
            )
        )

    def _usage_update(self, update: Mapping[str, Any], state: AcpTurnState) -> None:
        used = update.get("used")
        size = update.get("size")
        if (
            isinstance(used, int)
            and not isinstance(used, bool)
            and used >= 0
            and isinstance(size, int)
            and not isinstance(size, bool)
            and size >= 0
        ):
            state.usage_used = used
            state.usage_size = size
            state.has_usage = True
        cost = update.get("cost")
        if isinstance(cost, Mapping):
            amount = cost.get("amount")
            currency = cost.get("currency")
            if (
                isinstance(amount, (int, float))
                and not isinstance(amount, bool)
                and amount >= 0
                and isinstance(currency, str)
                and currency
            ):
                state.cost_micros = round(float(amount) * 1_000_000)
                state.currency = currency
                state.has_usage = True

    async def _raw_update(self, update: Mapping[str, Any], emit: Emit) -> None:
        kind = update.get("sessionUpdate")
        name = kind if isinstance(kind, str) and kind else "unknown"
        await emit(
            RawEvent(
                harness="acp",
                name=f"acp.{name}",
                data=json_safe(dict(update)),
            )
        )


def _delta(output_id: str, channel: OutputChannel, content: str) -> OutputEvent:
    return OutputEvent(
        output_id=output_id,
        kind=OutputKind.TEXT,
        channel=channel,
        operation=OutputOperation.DELTA,
        content=content,
    )


__all__ = ["AcpNotificationMapper"]
