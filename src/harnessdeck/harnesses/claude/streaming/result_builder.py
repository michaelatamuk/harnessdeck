"""Build TurnResult and final events from completed Claude turn state."""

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
from .error_classifier import classify_claude_result_error
from .turn_state import ClaudeTurnState


class ClaudeResultBuilder:
    """Finalize one Claude turn into a TurnResult plus final/usage events."""

    def __init__(self, sdk: dict[str, Any], *, model_name: str | None, effort: str | None) -> None:
        self._sdk = sdk
        self._model_name = model_name
        self._effort = effort

    async def finalize(self, state: ClaudeTurnState, emit: Emit) -> TurnResult:
        result_message = state.result_message
        if result_message is None:
            raise HarnessTurnError(
                "claude stream ended without a result message",
                code="claude_protocol_error",
                category="protocol",
            )
        final_text = self._final_text(state, result_message)
        if final_text and not state.text_deltas:
            state.text_deltas.append(final_text)
            await emit(_output_event(OutputOperation.DELTA, final_text))
        if final_text:
            await emit(_output_event(OutputOperation.FINAL, final_text))
        usage = self.build_usage(state)
        if usage.total_tokens or usage.cost_micros:
            await emit(UsageEvent(usage))
        metadata = self._metadata(state, result_message)
        duration_ms = getattr(result_message, "duration_ms", None)
        if not isinstance(duration_ms, int):
            duration_ms = None
        if getattr(result_message, "is_error", False):
            error = classify_claude_result_error(result_message, self._sdk)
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
        structured = getattr(result_message, "structured_output", None)
        return TurnResult(
            status=TurnStatus.COMPLETED,
            final_text=final_text,
            structured_output=dict(structured) if isinstance(structured, Mapping) else None,
            usage=usage,
            finish_reason=(
                getattr(result_message, "stop_reason", None)
                or getattr(result_message, "subtype", None)
                or "end_turn"
            ),
            duration_ms=duration_ms,
            messages=({"role": "assistant", "content": final_text},) if final_text else (),
            metadata=metadata,
        )

    @staticmethod
    def _final_text(state: ClaudeTurnState, result_message: Any) -> str | None:
        text = result_message.result if isinstance(result_message.result, str) else None
        if text:
            return text
        if state.assistant_texts:
            return state.assistant_texts[-1]
        if state.text_deltas:
            return "".join(state.text_deltas)
        return None

    def build_usage(self, state: ClaudeTurnState) -> Usage:
        result = state.result_message
        usage_data = getattr(result, "usage", None) if result is not None else None
        if not isinstance(usage_data, Mapping):
            usage_data = {}
        input_tokens = _token_int(usage_data.get("input_tokens"), state.streamed_input_tokens)
        output_tokens = _token_int(usage_data.get("output_tokens"), state.streamed_output_tokens)
        total_tokens = _token_int(usage_data.get("total_tokens"), input_tokens + output_tokens)
        cost_usd = getattr(result, "total_cost_usd", None) if result is not None else None
        cost_micros = 0
        currency = None
        if isinstance(cost_usd, (int, float)) and not isinstance(cost_usd, bool):
            cost_micros = max(0, round(float(cost_usd) * 1_000_000))
            currency = "USD"
        return Usage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            cost_micros=cost_micros,
            currency=currency,
        )

    def _metadata(self, state: ClaudeTurnState, result_message: Any) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "harness": "claude",
            "model": state.model or self._model_name or "default",
            "subtype": getattr(result_message, "subtype", None),
        }
        session_id = state.session_id or getattr(result_message, "session_id", None)
        if isinstance(session_id, str) and session_id:
            metadata["session_id"] = session_id
        num_turns = getattr(result_message, "num_turns", None)
        if isinstance(num_turns, int):
            metadata["num_turns"] = num_turns
        cost_usd = getattr(result_message, "total_cost_usd", None)
        if isinstance(cost_usd, (int, float)):
            metadata["total_cost_usd"] = float(cost_usd)
        for key in ("stop_reason", "terminal_reason"):
            value = getattr(result_message, key, None)
            if isinstance(value, str) and value:
                metadata[key] = value
        denials = getattr(result_message, "permission_denials", None)
        if denials:
            metadata["permission_denials"] = len(denials)
        if self._effort is not None:
            metadata["effort"] = self._effort
        return metadata


def _output_event(operation: OutputOperation, content: str) -> OutputEvent:
    return OutputEvent(
        output_id="answer",
        kind=OutputKind.TEXT,
        channel=OutputChannel.ANSWER,
        operation=operation,
        content=content,
    )


def _token_int(value: Any, fallback: int) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return fallback


__all__ = ["ClaudeResultBuilder"]
