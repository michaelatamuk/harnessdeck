"""Turn-result normalization and lifecycle mapping."""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

from ...core.enums.lifecycle.turn_status import TurnStatus
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.harness.turn_aborted import TurnAborted
from ...core.events.lifecycle.turn_phase import TurnPhase
from ...core.models.turn.turn_error import TurnError
from ...core.models.turn.turn_result import TurnResult
from .active_turn import ActiveTurn

_DEFAULT_FINISH_REASON = {
    TurnStatus.COMPLETED: "completed",
    TurnStatus.ABORTED: "aborted",
    TurnStatus.FAILED: "failed",
}
_TERMINAL_PHASE = {
    TurnStatus.COMPLETED: TurnPhase.FINISHED,
    TurnStatus.ABORTED: TurnPhase.ABORTED,
    TurnStatus.FAILED: TurnPhase.FAILED,
}


def elapsed_ms(turn: ActiveTurn) -> int:
    """Return monotonic elapsed milliseconds since ``turn`` started."""

    return max(0, int((time.monotonic() - turn.started_at) * 1000))


def aborted_result(turn: ActiveTurn, finish_reason: str = "stopped") -> TurnResult:
    """Build a normalized ABORTED result for a forced stop."""

    return TurnResult(
        status=TurnStatus.ABORTED,
        finish_reason=finish_reason,
        duration_ms=elapsed_ms(turn),
    )


def result_from_exception(exc: BaseException) -> TurnResult:
    """Convert a known adapter exception into a terminal TurnResult.

    ``asyncio.CancelledError`` is not handled here and must propagate.
    """

    if isinstance(exc, TurnAborted):
        return TurnResult(status=TurnStatus.ABORTED, finish_reason=exc.finish_reason)
    if isinstance(exc, HarnessTurnError):
        return TurnResult(
            status=TurnStatus.FAILED,
            finish_reason="failed",
            error=TurnError(
                message=exc.message,
                code=exc.code,
                category=exc.category,
                retryable=exc.retryable,
                details=dict(exc.details),
            ),
        )
    return TurnResult(
        status=TurnStatus.FAILED,
        finish_reason="failed",
        error=TurnError(
            message=f"unexpected harness adapter error: {type(exc).__name__}",
            code="unexpected_error",
            category="internal",
        ),
    )


def normalize_result(turn: ActiveTurn, result: TurnResult) -> TurnResult:
    """Fill mandatory result fields the adapter left empty."""

    updates: dict[str, Any] = {}
    if result.duration_ms is None:
        updates["duration_ms"] = elapsed_ms(turn)
    if result.finish_reason is None:
        updates["finish_reason"] = _DEFAULT_FINISH_REASON[result.status]
    if result.status is TurnStatus.FAILED and result.error is None:
        updates["error"] = TurnError(
            message="harness adapter reported a failed turn without an error"
        )
    return replace(result, **updates) if updates else result


def terminal_phase(result: TurnResult) -> TurnPhase:
    """Map a TurnResult status to its terminal lifecycle phase."""

    return _TERMINAL_PHASE[result.status]


__all__ = [
    "aborted_result",
    "elapsed_ms",
    "normalize_result",
    "result_from_exception",
    "terminal_phase",
]
