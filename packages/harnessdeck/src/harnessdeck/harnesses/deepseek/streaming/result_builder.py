"""Build TurnResult and terminal events from DeepSeek turn state."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.enums.lifecycle.turn_status import TurnStatus
from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.events.output.output_channel import OutputChannel
from ....core.events.output.output_event import OutputEvent
from ....core.events.output.output_kind import OutputKind
from ....core.events.output.output_operation import OutputOperation
from ....core.events.telemetry.usage_event import UsageEvent
from ....core.models.turn.turn_error import TurnError
from ....core.models.turn.turn_result import TurnResult
from ....core.models.turn.usage import Usage
from ....runtime.supervision.emitter import Emit
from .error_classifier import classify_deepseek_turn_error
from .turn_state import DeepSeekTurnState


class DeepSeekResultBuilder:
    """Finalize one DeepSeek turn into a TurnResult."""

    def __init__(
        self,
        *,
        provider: str,
        model_name: str,
        effort: str | None,
        sdk_version: str,
        session_id: str,
    ) -> None:
        self._provider = provider
        self._model_name = model_name
        self._effort = effort
        self._sdk_version = sdk_version
        self._session_id = session_id

    async def finalize(
        self,
        state: DeepSeekTurnState,
        emit: Emit,
        *,
        final_result: Any = None,
    ) -> TurnResult:
        final_text = self._final_text(state, final_result)
        if final_text and not state.text_deltas:
            state.text_deltas.append(final_text)
            await emit(_output_event(OutputOperation.DELTA, final_text))
        usage = Usage(
            input_tokens=state.input_tokens,
            output_tokens=state.output_tokens,
            total_tokens=state.total_tokens,
        )
        if usage.total_tokens:
            await emit(UsageEvent(usage))
        reason = state.turn_end_reason or {}
        kind = self._finish_kind(state, final_result, reason)
        metadata = self._metadata(state, kind)
        if state.fatal_error is not None:
            return self._failed(state.fatal_error, final_text, usage, metadata)
        if kind == "error":
            payload: Mapping[str, Any] = reason
            if not isinstance(payload.get("error"), Mapping) and final_result is not None:
                response = getattr(final_result, "final_response", None)
                message = response if isinstance(response, str) and response else "deepseek turn failed"
                payload = {"error": {"message": message}}
            classified = classify_deepseek_turn_error(payload)
            return self._failed(classified, final_text, usage, metadata)
        if kind in {"aborted", "interrupted"}:
            return TurnResult(
                status=TurnStatus.ABORTED,
                final_text=final_text,
                usage=usage,
                finish_reason=kind or "aborted",
                metadata=metadata,
            )
        if kind == "blocked":
            error = HarnessTurnError(
                "deepseek turn was blocked", code="deepseek_blocked", category="harness"
            )
            return self._failed(error, final_text, usage, metadata)
        if kind == "max-tokens":
            error = HarnessTurnError(
                "deepseek turn reached the max_tokens limit",
                code="deepseek_max_tokens",
                category="harness",
            )
            return self._failed(error, final_text, usage, metadata)
        if final_text:
            await emit(_output_event(OutputOperation.FINAL, final_text))
        return TurnResult(
            status=TurnStatus.COMPLETED,
            final_text=final_text,
            usage=usage,
            finish_reason=kind or "completed",
            messages=({"role": "assistant", "content": final_text},) if final_text else (),
            metadata=metadata,
        )

    @staticmethod
    def _final_text(state: DeepSeekTurnState, final_result: Any) -> str | None:
        if state.assistant_texts:
            return state.assistant_texts[-1]
        if state.text_deltas:
            joined = "".join(state.text_deltas)
            if joined:
                return joined
        if final_result is not None:
            response = getattr(final_result, "final_response", None)
            if isinstance(response, str) and response:
                return response
        return None

    @staticmethod
    def _finish_kind(
        state: DeepSeekTurnState, final_result: Any, reason: Mapping[str, Any]
    ) -> str | None:
        kind = reason.get("kind")
        if isinstance(kind, str) and kind:
            return kind
        if final_result is not None:
            finish = getattr(final_result, "finish_reason", None)
            if isinstance(finish, str) and finish:
                return finish
        return None

    def _failed(
        self,
        error: HarnessTurnError,
        final_text: str | None,
        usage: Usage,
        metadata: Mapping[str, Any],
    ) -> TurnResult:
        return TurnResult(
            status=TurnStatus.FAILED,
            final_text=final_text,
            usage=usage,
            finish_reason=error.code,
            error=TurnError(
                message=error.message,
                code=error.code,
                category=error.category,
                retryable=error.retryable,
                details=dict(error.details),
            ),
            metadata=metadata,
        )

    def _metadata(self, state: DeepSeekTurnState, kind: str | None) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "harness": "deepseek",
            "provider": state.provider or self._provider,
            "model": state.model or self._model_name,
            "session_id": self._session_id,
            "sdk_version": self._sdk_version,
        }
        effort = state.effort or self._effort
        if effort is not None:
            metadata["effort"] = effort
        if state.turn_number is not None:
            metadata["turn_number"] = state.turn_number
        if kind is not None:
            metadata["finish_reason"] = kind
        return metadata


def _output_event(operation: OutputOperation, content: str) -> OutputEvent:
    return OutputEvent(
        output_id="answer",
        kind=OutputKind.TEXT,
        channel=OutputChannel.ANSWER,
        operation=operation,
        content=content,
    )


__all__ = ["DeepSeekResultBuilder"]
