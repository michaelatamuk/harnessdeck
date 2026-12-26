"""Tool lifecycle helpers for DeepSeek event mapping."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.events.activity.tool_event import ToolEvent
from ....core.events.lifecycle.lifecycle_phase import LifecyclePhase
from ....runtime.supervision.emitter import Emit
from .turn_state import DeepSeekTurnState


async def ensure_started(
    state: DeepSeekTurnState,
    emit: Emit,
    call_id: str,
    name: str,
    arguments: Mapping[str, Any] | None = None,
) -> None:
    if call_id in state.tool_started:
        return
    state.tool_started.add(call_id)
    state.tool_names.setdefault(call_id, name)
    await emit(
        ToolEvent(
            tool_call_id=call_id,
            name=name,
            phase=LifecyclePhase.STARTED,
            arguments=dict(arguments or {}),
        )
    )


async def finish(
    state: DeepSeekTurnState,
    emit: Emit,
    call_id: str,
    name: str,
    *,
    result: Any = None,
    error: str | None = None,
) -> None:
    if call_id in state.tool_finished:
        return
    if call_id not in state.tool_started:
        await ensure_started(state, emit, call_id, name, {})
    state.tool_finished.add(call_id)
    resolved_name = state.tool_names.get(call_id, name)
    if error is not None:
        await emit(
            ToolEvent(
                tool_call_id=call_id,
                name=resolved_name,
                phase=LifecyclePhase.FAILED,
                error=error,
            )
        )
        return
    await emit(
        ToolEvent(
            tool_call_id=call_id,
            name=resolved_name,
            phase=LifecyclePhase.COMPLETED,
            result=result,
        )
    )


__all__ = ["ensure_started", "finish"]
