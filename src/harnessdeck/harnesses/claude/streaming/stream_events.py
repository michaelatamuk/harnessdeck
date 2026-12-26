"""Map Claude partial stream events into answer/reasoning deltas and usage."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.events.output.output_channel import OutputChannel
from ....core.events.output.output_event import OutputEvent
from ....core.events.output.output_kind import OutputKind
from ....core.events.output.output_operation import OutputOperation
from ....runtime.supervision.emitter import Emit
from .turn_state import ClaudeTurnState


class ClaudeStreamEventHandler:
    """Handle raw Anthropic API stream events emitted by Claude."""

    async def handle(self, message: Any, state: ClaudeTurnState, emit: Emit) -> None:
        event = message.event if isinstance(message.event, Mapping) else {}
        kind = event.get("type")
        if kind == "content_block_delta":
            await self._handle_delta(event.get("delta"), state, emit)
            return
        if kind == "message_start":
            message_data = event.get("message")
            if isinstance(message_data, Mapping):
                self.accumulate_usage(state, message_data.get("usage"))
                model = message_data.get("model")
                if isinstance(model, str) and model:
                    state.model = model
            return
        if kind == "message_delta":
            self.accumulate_usage(state, event.get("usage"))

    @staticmethod
    async def _handle_delta(delta: Any, state: ClaudeTurnState, emit: Emit) -> None:
        if not isinstance(delta, Mapping):
            return
        delta_type = delta.get("type")
        if delta_type == "text_delta":
            text = delta.get("text")
            if isinstance(text, str) and text:
                state.streamed_text = True
                state.text_deltas.append(text)
                await emit(_delta_event("answer", OutputChannel.ANSWER, text))
            return
        if delta_type == "thinking_delta":
            thinking = delta.get("thinking")
            if isinstance(thinking, str) and thinking:
                state.streamed_reasoning = True
                await emit(_delta_event("reasoning", OutputChannel.REASONING, thinking))

    @staticmethod
    def accumulate_usage(state: ClaudeTurnState, usage: Any) -> None:
        if not isinstance(usage, Mapping):
            return
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        if isinstance(input_tokens, int) and not isinstance(input_tokens, bool):
            state.streamed_input_tokens = max(state.streamed_input_tokens, input_tokens)
        if isinstance(output_tokens, int) and not isinstance(output_tokens, bool):
            state.streamed_output_tokens = max(state.streamed_output_tokens, output_tokens)


def _delta_event(output_id: str, channel: OutputChannel, content: str) -> OutputEvent:
    return OutputEvent(
        output_id=output_id,
        kind=OutputKind.TEXT,
        channel=channel,
        operation=OutputOperation.DELTA,
        content=content,
    )


__all__ = ["ClaudeStreamEventHandler"]
