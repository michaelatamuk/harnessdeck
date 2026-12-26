"""Map complete Claude messages (assistant/user/system/result) into events."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.events.activity.tool_event import ToolEvent
from ....core.events.envelope.raw_event import RawEvent
from ....core.events.lifecycle.lifecycle_phase import LifecyclePhase
from ....core.events.output.output_channel import OutputChannel
from ....core.events.output.output_event import OutputEvent
from ....core.events.output.output_kind import OutputKind
from ....core.events.output.output_operation import OutputOperation
from ....runtime.supervision.emitter import Emit
from ..support.constants import MCP_TOOL_PREFIX
from ..support.serialization import json_safe, parse_tool_result_text, safe_error_message
from .turn_state import ClaudeTurnState


class ClaudeMessageMapper:
    """Translate AssistantMessage/UserMessage/SystemMessage/ResultMessage."""

    def __init__(self, sdk: dict[str, Any]) -> None:
        self._sdk = sdk

    @staticmethod
    def normalize_tool_name(name: str) -> str:
        if name.startswith(MCP_TOOL_PREFIX):
            return name[len(MCP_TOOL_PREFIX) :]
        return name

    async def handle(self, message: Any, state: ClaudeTurnState, emit: Emit) -> None:
        sdk = self._sdk
        if isinstance(message, sdk["SystemMessage"]):
            await self._system(message, state, emit)
        elif isinstance(message, sdk["AssistantMessage"]):
            await self._assistant(message, state, emit)
        elif isinstance(message, sdk["UserMessage"]):
            await self._user(message, state, emit)
        elif isinstance(message, sdk["ResultMessage"]):
            self._result(message, state)
        else:
            await emit(
                RawEvent(
                    harness="claude",
                    name=type(message).__name__,
                    data={"type": type(message).__name__},
                )
            )

    async def _system(self, message: Any, state: ClaudeTurnState, emit: Emit) -> None:
        data = message.data if isinstance(message.data, Mapping) else {}
        session_id = data.get("session_id")
        if isinstance(session_id, str) and session_id:
            state.session_id = session_id
        model = data.get("model")
        if isinstance(model, str) and model:
            state.model = model
        await emit(
            RawEvent(
                harness="claude",
                name=f"system.{message.subtype}",
                data={"subtype": message.subtype, "session_id": session_id},
            )
        )

    async def _assistant(self, message: Any, state: ClaudeTurnState, emit: Emit) -> None:
        model = getattr(message, "model", None)
        if isinstance(model, str) and model:
            state.model = model
        session_id = getattr(message, "session_id", None)
        if isinstance(session_id, str) and session_id:
            state.session_id = session_id
        for block in getattr(message, "content", None) or ():
            if isinstance(block, self._sdk["TextBlock"]):
                await self._text(block.text, state, emit)
            elif isinstance(block, self._sdk["ThinkingBlock"]):
                await self._thinking(block.thinking, state, emit)
            elif isinstance(block, self._sdk["ToolUseBlock"]):
                await self._tool_use(block, state, emit)
            elif isinstance(block, self._sdk["ToolResultBlock"]):
                await self._tool_result(block, state, emit)

    async def _text(self, text: Any, state: ClaudeTurnState, emit: Emit) -> None:
        if not isinstance(text, str) or not text:
            return
        state.assistant_texts.append(text)
        if state.streamed_text:
            return
        state.streamed_text = True
        state.text_deltas.append(text)
        await emit(
            OutputEvent(
                output_id="answer",
                kind=OutputKind.TEXT,
                channel=OutputChannel.ANSWER,
                operation=OutputOperation.DELTA,
                content=text,
            )
        )

    async def _thinking(self, thinking: Any, state: ClaudeTurnState, emit: Emit) -> None:
        if not isinstance(thinking, str) or not thinking or state.streamed_reasoning:
            return
        state.streamed_reasoning = True
        await emit(
            OutputEvent(
                output_id="reasoning",
                kind=OutputKind.TEXT,
                channel=OutputChannel.REASONING,
                operation=OutputOperation.DELTA,
                content=thinking,
            )
        )

    async def _tool_use(self, block: Any, state: ClaudeTurnState, emit: Emit) -> None:
        call_id = str(block.id)
        if call_id in state.tool_started:
            return
        state.tool_started.add(call_id)
        name = self.normalize_tool_name(str(block.name))
        state.tool_names[call_id] = name
        arguments = block.input if isinstance(block.input, Mapping) else {}
        await emit(
            ToolEvent(
                tool_call_id=call_id,
                name=name,
                phase=LifecyclePhase.STARTED,
                arguments=dict(arguments),
            )
        )

    async def _user(self, message: Any, state: ClaudeTurnState, emit: Emit) -> None:
        content = getattr(message, "content", None)
        if isinstance(content, (list, tuple)):
            for block in content:
                if isinstance(block, self._sdk["ToolResultBlock"]):
                    await self._tool_result(block, state, emit)

    async def _tool_result(self, block: Any, state: ClaudeTurnState, emit: Emit) -> None:
        call_id = str(block.tool_use_id)
        if call_id in state.tool_finished or call_id not in state.tool_started:
            return
        state.tool_finished.add(call_id)
        name = state.tool_names.get(call_id, "tool")
        if block.is_error:
            raw = block.content if isinstance(block.content, str) else str(block.content or "")
            error = safe_error_message(raw) or "tool failed"
            await emit(
                ToolEvent(
                    tool_call_id=call_id,
                    name=name,
                    phase=LifecyclePhase.FAILED,
                    error=error,
                )
            )
            return
        await emit(
            ToolEvent(
                tool_call_id=call_id,
                name=name,
                phase=LifecyclePhase.COMPLETED,
                result=json_safe(parse_tool_result_text(block.content)),
            )
        )

    @staticmethod
    def _result(message: Any, state: ClaudeTurnState) -> None:
        state.result_message = message
        session_id = getattr(message, "session_id", None)
        if isinstance(session_id, str) and session_id:
            state.session_id = session_id
        if state.model is None:
            model_usage = getattr(message, "model_usage", None)
            if isinstance(model_usage, Mapping) and model_usage:
                state.model = str(next(iter(model_usage)))


__all__ = ["ClaudeMessageMapper"]
