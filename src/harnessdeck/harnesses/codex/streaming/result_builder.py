"""Build TurnResult and final events from completed Codex turn state."""

from __future__ import annotations

import json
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
from ....runtime.supervision.emitter import Emit
from .error_classifier import classify_codex_turn_error
from .turn_state import CodexTurnState


class CodexResultBuilder:
    """Finalize one Codex turn into a TurnResult plus final/usage events."""

    def __init__(
        self,
        *,
        model_name: str | None,
        effort: str | None,
        output_schema: Mapping[str, Any] | None = None,
        codex_version: str | None = None,
    ) -> None:
        self._model_name = model_name
        self._effort = effort
        self._output_schema = output_schema
        self._codex_version = codex_version

    async def finalize(self, state: CodexTurnState, emit: Emit) -> TurnResult:
        usage = state.usage
        if usage.total_tokens or usage.cost_micros:
            await emit(UsageEvent(usage))
        final_text = state.final_text()
        metadata = self._metadata(state)
        if state.fatal_error is not None:
            return self._failed(state, state.fatal_error, final_text, usage, metadata)
        turn = state.turn_completed
        if turn is None:
            raise HarnessTurnError(
                "codex turn ended without a turn/completed notification",
                code="codex_protocol_error",
                category="protocol",
            )
        status = str(turn.get("status") or "")
        duration_ms = _duration_ms(turn)
        if status == "failed":
            error_payload = turn.get("error")
            if not isinstance(error_payload, Mapping):
                error_payload = state.last_error
            classified = classify_codex_turn_error(error_payload)
            return self._failed(
                state,
                classified,
                final_text,
                usage,
                metadata,
                duration_ms=duration_ms,
            )
        if status == "interrupted":
            return TurnResult(
                status=TurnStatus.ABORTED,
                final_text=final_text,
                usage=usage,
                finish_reason="interrupted",
                duration_ms=duration_ms,
                metadata=metadata,
            )
        if status != "completed":
            raise HarnessTurnError(
                f"codex turn completed with unexpected status {status!r}",
                code="codex_protocol_error",
                category="protocol",
            )
        if final_text:
            await emit(_final_event(final_text))
        return TurnResult(
            status=TurnStatus.COMPLETED,
            final_text=final_text,
            structured_output=self._structured_output(final_text),
            usage=usage,
            finish_reason="completed",
            duration_ms=duration_ms,
            messages=({"role": "assistant", "content": final_text},) if final_text else (),
            metadata=metadata,
        )

    def _failed(
        self,
        state: CodexTurnState,
        error: HarnessTurnError,
        final_text: str | None,
        usage: Any,
        metadata: Mapping[str, Any],
        *,
        duration_ms: int | None = None,
    ) -> TurnResult:
        _ = state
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
            duration_ms=duration_ms,
            metadata=metadata,
        )

    def _structured_output(self, final_text: str | None) -> Mapping[str, Any] | None:
        if self._output_schema is None or not final_text or not final_text.strip():
            return None
        try:
            parsed = json.loads(final_text)
        except json.JSONDecodeError:
            return None
        if isinstance(parsed, Mapping):
            return dict(parsed)
        return None

    def _metadata(self, state: CodexTurnState) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "harness": "codex",
            "model": state.model or self._model_name or "default",
        }
        if state.thread_id:
            metadata["thread_id"] = state.thread_id
        if state.turn_id:
            metadata["turn_id"] = state.turn_id
        effort = state.effort or self._effort
        if effort is not None:
            metadata["effort"] = effort
        if state.rerouted_from:
            metadata["rerouted_from"] = state.rerouted_from
        if self._codex_version:
            metadata["codex_version"] = self._codex_version
        return metadata


def _final_event(content: str) -> OutputEvent:
    return OutputEvent(
        output_id="answer",
        kind=OutputKind.TEXT,
        channel=OutputChannel.ANSWER,
        operation=OutputOperation.FINAL,
        content=content,
    )


def _duration_ms(turn: Mapping[str, Any]) -> int | None:
    value = turn.get("durationMs")
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


__all__ = ["CodexResultBuilder"]
