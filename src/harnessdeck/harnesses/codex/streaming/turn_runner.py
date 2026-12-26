"""Consume Codex notifications for one active turn until turn/completed."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.models.turn.turn_result import TurnResult
from ..app_server.rpc import CodexRpcError
from .error_classifier import classify_codex_error
from .notification_mapper import CodexNotificationMapper
from .result_builder import CodexResultBuilder
from .turn_binding import CLOSED_METHOD, CodexTurnBinding

if TYPE_CHECKING:
    from ....runtime.supervision.active_turn import ActiveTurn
    from ..connection import CodexConnection

ABORT_GRACE_SECONDS = 10.0


class CodexTurnRunner:
    """Map one Codex turn's notification stream into events and a TurnResult."""

    def __init__(
        self,
        connection: CodexConnection,
        binding: CodexTurnBinding,
        turn: ActiveTurn,
    ) -> None:
        self._connection = connection
        self._binding = binding
        self._turn = turn

    async def run(self) -> TurnResult:
        state = self._binding.state
        emit = self._binding.emit
        await self._consume(CodexNotificationMapper())
        if state.fatal_error is None and self._turn.abort_event.is_set():
            raise TurnAborted("aborted")
        builder = CodexResultBuilder(
            model_name=self._connection.model,
            effort=self._connection.effort,
            output_schema=self._connection.config.output_schema,
            codex_version=self._connection.codex_version,
        )
        return await builder.finalize(state, emit)

    async def _consume(self, mapper: CodexNotificationMapper) -> None:
        binding = self._binding
        turn = self._turn
        state = binding.state
        emit = binding.emit
        loop = asyncio.get_running_loop()
        getter: asyncio.Task[tuple[str, dict[str, Any]]] | None = None
        abort_wait: asyncio.Task[bool] | None = None
        deadline: float | None = None
        try:
            while True:
                if turn.abort_event.is_set() and deadline is None:
                    deadline = loop.time() + ABORT_GRACE_SECONDS
                if getter is None:
                    getter = asyncio.create_task(binding.queue.get())
                waiters: set[asyncio.Task[Any]] = {getter}
                if abort_wait is None and not turn.abort_event.is_set():
                    abort_wait = asyncio.create_task(turn.abort_event.wait())
                    waiters.add(abort_wait)
                timeout: float | None = None
                if deadline is not None:
                    timeout = deadline - loop.time()
                    if timeout <= 0:
                        await self._connection.force_abort()
                        raise TurnAborted("aborted")
                done, _ = await asyncio.wait(
                    waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
                )
                if not done:
                    await self._connection.force_abort()
                    raise TurnAborted("aborted")
                if abort_wait is not None and abort_wait in done:
                    abort_wait = None
                    if deadline is None:
                        deadline = loop.time() + ABORT_GRACE_SECONDS
                    if getter not in done:
                        continue
                if getter not in done:
                    continue
                method, params = getter.result()
                getter = None
                if method == CLOSED_METHOD:
                    if turn.abort_event.is_set():
                        raise TurnAborted("aborted")
                    raise classify_codex_error(
                        CodexRpcError(
                            int(params.get("code", -32002)),
                            str(params.get("message") or "codex app-server closed"),
                        )
                    )
                if _belongs_to_other_turn(method, params, state.turn_id):
                    continue
                await mapper.handle(method, params, state, emit)
                if method == "turn/completed":
                    return
        finally:
            for task in (getter, abort_wait):
                if task is not None and not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task


def _belongs_to_other_turn(
    method: str, params: dict[str, Any], turn_id: str | None
) -> bool:
    if not turn_id:
        return False
    if method == "turn/completed":
        turn = params.get("turn")
        completed_id = turn.get("id") if isinstance(turn, dict) else None
        return isinstance(completed_id, str) and completed_id != turn_id
    notification_turn = params.get("turnId")
    return isinstance(notification_turn, str) and notification_turn != turn_id


__all__ = ["ABORT_GRACE_SECONDS", "CodexTurnRunner"]
