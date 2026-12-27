"""Execute one HarnessDeck turn through one ACP ``session/prompt`` request."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.models.turn.turn_result import TurnResult
from .error_classifier import classify_acp_error
from .result_builder import AcpResultBuilder
from .turn_state import AcpTurnState

if TYPE_CHECKING:
    from ....runtime.supervision.active_turn import ActiveTurn
    from ....runtime.supervision.emitter import Emit
    from ..connection import AcpConnection


class AcpTurnRunner:
    """Own one ACP prompt request, live updates, cancellation, and finalization."""

    def __init__(
        self,
        connection: AcpConnection,
        *,
        state: AcpTurnState,
        turn: ActiveTurn,
        emit: Emit,
        blocks: list[dict[str, Any]],
    ) -> None:
        self._connection = connection
        self._state = state
        self._turn = turn
        self._emit = emit
        self._blocks = blocks
        self._aborted = False

    async def run(self) -> TurnResult:
        connection = self._connection
        state = self._state
        loop = asyncio.get_running_loop()
        started = loop.time()
        connection.attach_turn(state, self._emit)
        prompt_task = asyncio.create_task(
            connection.request(
                "session/prompt",
                {"sessionId": state.session_id, "prompt": self._blocks},
                use_default_timeout=False,
            )
        )
        abort_wait = asyncio.create_task(self._turn.abort_event.wait())
        # Let the prompt request be written before an immediate abort can send
        # session/cancel ahead of the session/prompt it is meant to cancel.
        await asyncio.sleep(0)
        try:
            while not prompt_task.done():
                if self._turn.abort_event.is_set():
                    self._aborted = True
                    await self._cancel_and_wait(prompt_task)
                    break
                done, _ = await asyncio.wait(
                    {prompt_task, abort_wait}, return_when=asyncio.FIRST_COMPLETED
                )
                if prompt_task in done:
                    break
        except asyncio.CancelledError:
            if not prompt_task.done():
                prompt_task.cancel()
            raise
        finally:
            if not abort_wait.done():
                abort_wait.cancel()
                with suppress(asyncio.CancelledError):
                    await abort_wait
            if not prompt_task.done():
                prompt_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await prompt_task
            connection.detach_turn(state)
        if prompt_task.done() and not prompt_task.cancelled():
            self._capture_prompt_outcome(prompt_task)
        duration_ms = int((loop.time() - started) * 1000)
        builder = AcpResultBuilder(
            session_id=state.session_id,
            protocol_version=connection.protocol_version,
            agent_info=connection.agent_info,
            mode=connection.current_mode,
        )
        return await builder.finalize(
            state,
            self._emit,
            aborted=self._aborted or self._turn.abort_event.is_set(),
            duration_ms=duration_ms,
        )

    async def _cancel_and_wait(self, prompt_task: asyncio.Task[Any]) -> None:
        connection = self._connection
        with suppress(Exception):
            await connection.notify("session/cancel", {"sessionId": self._state.session_id})
        if prompt_task.done():
            return
        await asyncio.wait({prompt_task}, timeout=connection.config.cancel_grace_s)
        if prompt_task.done():
            return
        prompt_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await prompt_task
        if self._state.stop_reason is None:
            self._state.stop_reason = "cancelled"

    def _capture_prompt_outcome(self, prompt_task: asyncio.Task[Any]) -> None:
        state = self._state
        try:
            result = prompt_task.result()
        except asyncio.CancelledError:
            state.stop_reason = "cancelled"
            return
        except Exception as exc:
            classified = classify_acp_error(exc)
            if classified.code == "acp_cancelled":
                state.stop_reason = "cancelled"
            else:
                state.prompt_error = classified
            return
        if isinstance(result, Mapping) and isinstance(result.get("stopReason"), str):
            state.stop_reason = str(result["stopReason"])
            return
        state.prompt_error = HarnessTurnError(
            "ACP session/prompt response is missing a string stopReason",
            code="acp_protocol_error",
            category="protocol",
        )


__all__ = ["AcpTurnRunner"]
