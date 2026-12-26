"""Build TurnResult and terminal events from one ACP turn state."""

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
from .turn_state import AcpTurnState


class AcpResultBuilder:
    """Finalize one ACP prompt turn into a TurnResult."""

    def __init__(
        self,
        *,
        session_id: str,
        protocol_version: int,
        agent_info: Mapping[str, Any] | None = None,
        mode: str | None = None,
    ) -> None:
        self._session_id = session_id
        self._protocol_version = protocol_version
        self._agent_info = agent_info
        self._mode = mode

    async def finalize(
        self,
        state: AcpTurnState,
        emit: Emit,
        *,
        aborted: bool = False,
        duration_ms: int | None = None,
    ) -> TurnResult:
        usage = Usage(
            total_tokens=state.usage_used,
            cost_micros=state.cost_micros,
            currency=state.currency if state.cost_micros else None,
        )
        if state.has_usage and (usage.total_tokens or usage.cost_micros):
            await emit(UsageEvent(usage))
        final_text = state.final_text()
        metadata = self._metadata(state, duration_ms)
        if state.fatal_error is not None:
            return self._failed(state.fatal_error, final_text, usage, metadata, duration_ms)
        if aborted or state.stop_reason == "cancelled":
            return TurnResult(
                status=TurnStatus.ABORTED,
                final_text=final_text,
                usage=usage,
                finish_reason="cancelled",
                duration_ms=duration_ms,
                metadata=metadata,
            )
        if state.prompt_error is not None:
            return self._failed(state.prompt_error, final_text, usage, metadata, duration_ms)
        stop_reason = state.stop_reason or ""
        if stop_reason == "end_turn":
            if final_text:
                await emit(_final_event(final_text))
            return TurnResult(
                status=TurnStatus.COMPLETED,
                final_text=final_text,
                usage=usage,
                finish_reason="completed",
                duration_ms=duration_ms,
                messages=({"role": "assistant", "content": final_text},) if final_text else (),
                metadata=metadata,
            )
        error = _stop_reason_error(stop_reason)
        return self._failed(error, final_text, usage, metadata, duration_ms)

    def _metadata(self, state: AcpTurnState, duration_ms: int | None) -> dict[str, Any]:
        agent: dict[str, Any] = {}
        if isinstance(self._agent_info, Mapping):
            for key in ("name", "title", "version"):
                value = self._agent_info.get(key)
                if isinstance(value, str) and value.strip():
                    agent[key] = value.strip()
        metadata: dict[str, Any] = {
            "harness": "acp",
            "session_id": self._session_id,
            "protocol_version": self._protocol_version,
        }
        if agent:
            metadata["agent"] = agent
        mode = state.mode or self._mode
        if mode:
            metadata["mode"] = mode
        if state.has_usage:
            metadata["context_used"] = state.usage_used
            metadata["context_size"] = state.usage_size
        if state.stop_reason:
            metadata["stop_reason"] = state.stop_reason
        if duration_ms is not None:
            metadata["duration_ms"] = duration_ms
        return metadata

    def _failed(
        self,
        error: HarnessTurnError,
        final_text: str | None,
        usage: Usage,
        metadata: Mapping[str, Any],
        duration_ms: int | None,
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
            duration_ms=duration_ms,
            metadata=metadata,
        )


def _stop_reason_error(stop_reason: str) -> HarnessTurnError:
    if stop_reason == "max_tokens":
        return HarnessTurnError(
            "ACP turn stopped at the token limit (max_tokens)",
            code="acp_max_tokens",
            category="harness",
        )
    if stop_reason == "max_turn_requests":
        return HarnessTurnError(
            "ACP turn stopped at the maximum number of model requests (max_turn_requests)",
            code="acp_max_turn_requests",
            category="harness",
        )
    if stop_reason == "refusal":
        return HarnessTurnError(
            "ACP agent refused to continue the turn",
            code="acp_refusal",
            category="harness",
        )
    return HarnessTurnError(
        f"ACP turn ended with an unsupported stopReason: {stop_reason!r}",
        code="acp_protocol_error",
        category="protocol",
    )


def _final_event(content: str) -> OutputEvent:
    return OutputEvent(
        output_id="answer",
        kind=OutputKind.TEXT,
        channel=OutputChannel.ANSWER,
        operation=OutputOperation.FINAL,
        content=content,
    )


__all__ = ["AcpResultBuilder"]
