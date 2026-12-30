"""Mapping openJiuwen stream frames into normalized HarnessDeck events."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from ....core.enums.lifecycle.turn_status import TurnStatus
from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.events.activity.tool_event import ToolEvent
from ....core.events.envelope.raw_event import RawEvent
from ....core.events.lifecycle.lifecycle_phase import LifecyclePhase
from ....core.events.output.output_channel import OutputChannel
from ....core.events.output.output_event import OutputEvent
from ....core.events.output.output_kind import OutputKind
from ....core.events.output.output_operation import OutputOperation
from ....core.events.telemetry.usage_event import UsageEvent
from ....core.models.turn.turn_result import TurnResult
from ....runtime.supervision.emitter import Emit
from ..support.constants import (
    IGNORED_RAW_FRAMES,
    INTERACTION_FRAME,
    TOOL_CALL_FRAME,
    TOOL_ERROR_FRAME,
    TOOL_RESULT_FRAME,
)
from ..support.serialization import as_mapping, json_safe, parse_tool_args, shorten, usage_tokens
from .error_classifier import classify_openjiuwen_error
from .interaction_request import OpenJiuwenInteractionRequest
from .turn_state import OpenJiuwenTurnState


class OpenJiuwenTurnMapper:
    """Translate openJiuwen stream frames into HarnessDeck events and results."""

    def __init__(
        self, *, model_name: str, effort: str | None = None, harness_name: str = "openjiuwen"
    ) -> None:
        self._model_name = model_name
        self._effort = effort
        self._harness_name = harness_name

    async def handle_chunk(self, chunk: Any, state: OpenJiuwenTurnState, emit: Emit) -> None:
        chunk_type = getattr(chunk, "type", None)
        if not isinstance(chunk_type, str):
            mapping = as_mapping(chunk)
            chunk_type = str(mapping.get("type", "")) if mapping is not None else ""
        payload_raw = getattr(chunk, "payload", None)
        payload = as_mapping(payload_raw) or {}

        if chunk_type == INTERACTION_FRAME:
            await self._handle_interaction_frame(state, payload_raw, payload, emit)
            return

        if chunk_type == "llm_output":
            content = payload.get("content")
            if isinstance(content, str) and content:
                state.answer_parts.append(content)
                await emit(
                    OutputEvent(
                        output_id="answer",
                        kind=OutputKind.TEXT,
                        channel=OutputChannel.ANSWER,
                        operation=OutputOperation.DELTA,
                        content=content,
                    )
                )
            return

        if chunk_type == "llm_reasoning":
            content = payload.get("content")
            if isinstance(content, str) and content:
                state.reasoning_parts.append(content)
                await emit(
                    OutputEvent(
                        output_id="reasoning",
                        kind=OutputKind.TEXT,
                        channel=OutputChannel.REASONING,
                        operation=OutputOperation.DELTA,
                        content=content,
                    )
                )
            return

        if chunk_type == "llm_usage":
            input_tokens, output_tokens = usage_tokens(payload)
            state.input_tokens += input_tokens
            state.output_tokens += output_tokens
            await emit(UsageEvent(state.usage))
            return

        if chunk_type == "answer":
            output = payload.get("output")
            state.answer_output = output if isinstance(output, str) else None
            raw_result_type = payload.get("result_type")
            state.result_type = raw_result_type if isinstance(raw_result_type, str) else None
            raw_reason = payload.get("termination_reason")
            state.termination_reason = raw_reason if isinstance(raw_reason, str) else None
            self._collect_answer_interactions(state, payload)
            return

        if chunk_type == TOOL_CALL_FRAME:
            arguments = parse_tool_args(payload.get("tool_args"))
            await emit(
                ToolEvent(
                    tool_call_id=str(payload.get("tool_call_id") or "openjiuwen-tool"),
                    name=str(payload.get("tool_name") or "tool"),
                    phase=LifecyclePhase.STARTED,
                    arguments=arguments if isinstance(arguments, Mapping) else {"value": arguments},
                )
            )
            return

        if chunk_type == TOOL_RESULT_FRAME:
            error = payload.get("error")
            if error:
                await emit(
                    ToolEvent(
                        tool_call_id=str(payload.get("tool_call_id") or "openjiuwen-tool"),
                        name=str(payload.get("tool_name") or "tool"),
                        phase=LifecyclePhase.FAILED,
                        error=shorten(str(error)) or "tool execution failed",
                    )
                )
            else:
                await emit(
                    ToolEvent(
                        tool_call_id=str(payload.get("tool_call_id") or "openjiuwen-tool"),
                        name=str(payload.get("tool_name") or "tool"),
                        phase=LifecyclePhase.COMPLETED,
                        result=json_safe(payload.get("tool_result")),
                    )
                )
            return

        if chunk_type == TOOL_ERROR_FRAME:
            await emit(
                ToolEvent(
                    tool_call_id=str(payload.get("tool_call_id") or "openjiuwen-tool"),
                    name=str(payload.get("tool_name") or "tool"),
                    phase=LifecyclePhase.FAILED,
                    error=shorten(str(payload.get("error") or "tool execution failed")),
                )
            )
            return

        if chunk_type in IGNORED_RAW_FRAMES or not chunk_type:
            return

        await emit(
            RawEvent(
                harness=self._harness_name,
                name=chunk_type,
                data=json_safe(payload_raw if payload_raw is not None else payload),
            )
        )

    async def _handle_interaction_frame(
        self,
        state: OpenJiuwenTurnState,
        payload_raw: Any,
        payload: Mapping[str, Any],
        emit: Emit,
    ) -> None:
        value_raw = getattr(payload_raw, "value", None)
        if value_raw is None:
            value_raw = payload.get("value")
        value = as_mapping(value_raw)
        request = OpenJiuwenInteractionRequest.from_mapping(value) if value is not None else None
        if request is not None:
            state.add_interaction(request)
            return
        await emit(
            RawEvent(
                harness=self._harness_name,
                name=INTERACTION_FRAME,
                data=json_safe(payload_raw if payload_raw is not None else payload),
            )
        )

    @staticmethod
    def _collect_answer_interactions(
        state: OpenJiuwenTurnState, payload: Mapping[str, Any]
    ) -> None:
        raw_state = payload.get("state")
        if not isinstance(raw_state, list):
            return
        for item in raw_state:
            item_map = as_mapping(item)
            if item_map is None:
                continue
            inner = item_map.get("payload")
            if isinstance(inner, Mapping):
                value = inner.get("value")
            else:
                inner = item_map
                value = inner.get("value")
            value_map = as_mapping(value)
            request = (
                OpenJiuwenInteractionRequest.from_mapping(value_map)
                if value_map is not None
                else None
            )
            if request is not None:
                state.add_interaction(request)

    async def finalize(
        self,
        state: OpenJiuwenTurnState,
        emit: Emit,
        *,
        structured_output: Mapping[str, Any] | None = None,
        structured_required: bool = False,
    ) -> TurnResult:
        result_type = (state.result_type or "answer").strip().lower()
        final_text = state.answer_output if state.answer_output is not None else state.streamed_answer

        if result_type in {"cancelled", "canceled"}:
            raise TurnAborted(state.termination_reason or "cancelled")

        if result_type in {"interrupt", "interaction", "external_tool_call_required"}:
            raise HarnessTurnError(
                "openjiuwen requested a host interaction that this adapter does not handle yet",
                code="openjiuwen_interaction_required",
                category="interaction",
                retryable=False,
            )

        if result_type == "error":
            message = shorten(final_text) or "openjiuwen reported an error"
            code, category, retryable = classify_openjiuwen_error(message)
            raise HarnessTurnError(
                message,
                code=code,
                category=category,
                retryable=retryable,
            )

        if result_type not in {"answer", ""}:
            raise HarnessTurnError(
                f"openjiuwen returned an unsupported result_type: {result_type[:64]}",
                code="openjiuwen_unexpected_result_type",
                category="harness",
            )

        structured: dict[str, Any] | None = None
        if structured_output is not None:
            structured = dict(structured_output)
            final_text = json.dumps(structured, ensure_ascii=False, sort_keys=True)
        elif structured_required:
            raise HarnessTurnError(
                "openjiuwen finished without submitting a valid result through the "
                "structured_output tool",
                code="openjiuwen_structured_output_missing",
                category="harness",
                retryable=False,
            )

        if final_text:
            await emit(
                OutputEvent(
                    output_id="answer",
                    kind=OutputKind.TEXT,
                    channel=OutputChannel.ANSWER,
                    operation=OutputOperation.FINAL,
                    content=final_text,
                )
            )
        metadata: dict[str, Any] = {
            "harness": self._harness_name,
            "model": self._model_name,
            "result_type": result_type,
        }
        if self._effort is not None:
            metadata["effort"] = self._effort
        if state.termination_reason:
            metadata["termination_reason"] = state.termination_reason
        return TurnResult(
            status=TurnStatus.COMPLETED,
            final_text=final_text,
            structured_output=structured,
            usage=state.usage,
            finish_reason=state.termination_reason or "end_turn",
            messages=({"role": "assistant", "content": final_text},) if final_text else (),
            metadata=metadata,
        )
