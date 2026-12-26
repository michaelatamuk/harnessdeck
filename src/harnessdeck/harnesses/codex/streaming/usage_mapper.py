"""Map Codex token-usage notifications into HarnessDeck Usage."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.models.turn.usage import Usage

TokenTotals = tuple[int, int, int]


def usage_from_notification(
    params: Mapping[str, Any], baseline: TokenTotals | None = None
) -> tuple[Usage, TokenTotals | None]:
    """Return turn usage and the thread's new cumulative token totals.

    Codex reports cumulative thread totals plus the last API call breakdown.
    With a baseline captured at turn start, the delta of cumulative totals is
    the turn's usage; otherwise the ``last`` breakdown is used.
    """

    token_usage = params.get("tokenUsage")
    if not isinstance(token_usage, Mapping):
        return Usage(), None
    current_total = _totals(token_usage.get("total"))
    last_total = _totals(token_usage.get("last"))
    turn_totals: TokenTotals | None = None
    if (
        current_total is not None
        and baseline is not None
        and all(now >= before for now, before in zip(current_total, baseline, strict=True))
    ):
        turn_totals = (
            current_total[0] - baseline[0],
            current_total[1] - baseline[1],
            current_total[2] - baseline[2],
        )
    if turn_totals is None:
        turn_totals = last_total or current_total
    if turn_totals is None:
        return Usage(), current_total
    input_tokens, output_tokens, total_tokens = turn_totals
    if total_tokens == 0 and (input_tokens or output_tokens):
        total_tokens = input_tokens + output_tokens
    return (
        Usage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        ),
        current_total,
    )


def _totals(value: Any) -> TokenTotals | None:
    if not isinstance(value, Mapping):
        return None
    input_tokens = _int(value.get("inputTokens"))
    output_tokens = _int(value.get("outputTokens"))
    total_tokens = _int(value.get("totalTokens"))
    if input_tokens == 0 and output_tokens == 0 and total_tokens == 0:
        return None
    if total_tokens == 0:
        total_tokens = input_tokens + output_tokens
    return input_tokens, output_tokens, total_tokens


def _int(value: Any) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0


__all__ = ["TokenTotals", "usage_from_notification"]
