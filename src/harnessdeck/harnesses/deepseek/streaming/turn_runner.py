"""Execute one HarnessDeck turn through the DeepSeek SDK runtime."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.models.turn.turn_result import TurnResult
from ..support.serialization import safe_error_message
from .error_classifier import classify_deepseek_error
from .notification_mapper import DeepSeekNotificationMapper
from .result_builder import DeepSeekResultBuilder
from .turn_state import DeepSeekTurnState

if TYPE_CHECKING:
    from ....runtime.supervision.active_turn import ActiveTurn
    from ....runtime.supervision.emitter import Emit
    from ..connection import DeepSeekConnection


class DeepSeekTurnRunner:
    """Run ``Session.run`` in a worker thread while mapping live notifications."""

    def __init__(
        self,
        connection: DeepSeekConnection,
        *,
        session: Any,
        state: DeepSeekTurnState,
        turn: ActiveTurn,
        emit: Emit,
        blocks: list[dict[str, Any]],
    ) -> None:
        self._connection = connection
        self._session = session
        self._state = state
        self._turn = turn
        self._emit = emit
        self._blocks = blocks
        self._mapper = DeepSeekNotificationMapper()

    async def run(self) -> TurnResult:
        connection = self._connection
        session_id = str(self._session.id)
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Any] = asyncio.Queue()
        state = self._state
        emit = self._emit

        def on_notification(notification: Any) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, notification)

        worker = asyncio.create_task(
            asyncio.to_thread(self._session.run, self._blocks, on_notification=on_notification)
        )
        getter: asyncio.Task[Any] | None = None
        final_result: Any = None
        try:
            while True:
                getter = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait(
                    {getter, worker}, return_when=asyncio.FIRST_COMPLETED
                )
                if getter in done and worker in done:
                    await self._process(getter.result(), session_id)
                    while not queue.empty():
                        await self._process(queue.get_nowait(), session_id)
                    final_result = self._worker_result(worker)
                    break
                if getter in done:
                    await self._process(getter.result(), session_id)
                    continue
                getter.cancel()
                with suppress(asyncio.CancelledError):
                    await getter
                getter = None
                while not queue.empty():
                    await self._process(queue.get_nowait(), session_id)
                final_result = self._worker_result(worker)
                break
        except asyncio.CancelledError:
            for pending in (getter, worker):
                if pending is not None and not pending.done():
                    pending.cancel()
            raise
        finally:
            if getter is not None and not getter.done():
                getter.cancel()
                getter.add_done_callback(_consume_task_exception)
            if not worker.done():
                worker.add_done_callback(_consume_task_exception)
        if self._turn.abort_event.is_set():
            raise TurnAborted("aborted")
        builder = DeepSeekResultBuilder(
            provider=connection.provider,
            model_name=connection.model,
            effort=connection.effort,
            sdk_version=connection.sdk_version,
            session_id=session_id,
        )
        return await builder.finalize(state, emit, final_result=final_result)

    def _worker_result(self, worker: asyncio.Task[Any]) -> Any:
        try:
            return worker.result()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise classify_deepseek_error(exc, self._connection.sdk) from None

    async def _process(self, notification: Any, session_id: str) -> None:
        try:
            await self._mapper.handle(notification, session_id, self._state, self._emit)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # A malformed notification must not kill the turn silently; expose a
            # safe protocol failure on finalization when possible.
            if self._state.fatal_error is None:
                self._state.fatal_error = HarnessTurnError(
                    f"deepseek notification could not be mapped: {safe_error_message(exc)}",
                    code="deepseek_protocol_error",
                    category="protocol",
                )


def _consume_task_exception(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        return
    with suppress(Exception):
        task.exception()


__all__ = ["DeepSeekTurnRunner"]
