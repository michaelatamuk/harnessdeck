"""Execute one HarnessDeck turn against a connected Claude SDK client."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.models.turn.turn_result import TurnResult
from ....runtime.supervision.active_turn import ActiveTurn
from ....runtime.supervision.emitter import Emit
from .error_classifier import classify_claude_exception
from .turn_mapper import ClaudeTurnMapper
from .turn_state import ClaudeTurnState

_ABORT_RESULT_GRACE_SECONDS = 10.0


class ClaudeTurnRunner:
    """Run one prompt through ClaudeSDKClient and map its response stream."""

    def __init__(
        self,
        *,
        sdk: dict[str, Any],
        client: Any,
        session_id: str | None,
        model_name: str | None,
        effort: str | None = None,
    ) -> None:
        self._sdk = sdk
        self._client = client
        self._session_id = session_id
        self._model_name = model_name
        self._effort = effort
        self.session_id: str | None = None
        self.model: str | None = None

    async def run(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        state = ClaudeTurnState()
        mapper = ClaudeTurnMapper(self._sdk, model_name=self._model_name, effort=self._effort)
        iterator: AsyncIterator[Any] | None = None
        try:
            await self._client.query(
                turn.content.text(),
                session_id=self._session_id or "default",
            )
            iterator = self._client.receive_response().__aiter__()
            await self._consume(iterator, turn, mapper, state, emit)
        except (asyncio.CancelledError, HarnessTurnError, TurnAborted):
            raise
        except Exception as exc:
            raise classify_claude_exception(exc, self._sdk) from None
        finally:
            if iterator is not None:
                aclose = getattr(iterator, "aclose", None)
                if callable(aclose):
                    with suppress(Exception):
                        await aclose()
        self.session_id = state.session_id
        self.model = state.model
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        return await mapper.finalize(state, emit)

    async def _consume(
        self,
        iterator: AsyncIterator[Any],
        turn: ActiveTurn,
        mapper: ClaudeTurnMapper,
        state: ClaudeTurnState,
        emit: Emit,
    ) -> None:
        pending: asyncio.Future[Any] | None = None
        abort_wait: asyncio.Task[bool] | None = None
        try:
            while True:
                if pending is None:
                    pending = asyncio.ensure_future(anext(iterator))
                if abort_wait is None:
                    abort_wait = asyncio.create_task(turn.abort_event.wait())
                wait_for: set[asyncio.Future[Any]] = {pending}
                if abort_wait is not None:
                    wait_for.add(abort_wait)
                done, _ = await asyncio.wait(wait_for, return_when=asyncio.FIRST_COMPLETED)
                if abort_wait is not None and abort_wait in done:
                    abort_wait = None
                    if pending not in done:
                        finished, _ = await asyncio.wait(
                            {pending}, timeout=_ABORT_RESULT_GRACE_SECONDS
                        )
                        if not finished:
                            pending.cancel()
                            with suppress(asyncio.CancelledError):
                                await pending
                            raise TurnAborted("aborted")
                try:
                    message = pending.result()
                except StopAsyncIteration:
                    pending = None
                    break
                except Exception:
                    if turn.abort_event.is_set():
                        pending = None
                        raise TurnAborted("aborted") from None
                    raise
                pending = None
                await mapper.handle(message, state, emit)
                if isinstance(message, self._sdk["ResultMessage"]):
                    break
        finally:
            for task in (pending, abort_wait):
                if task is not None and not task.done():
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task


__all__ = ["ClaudeTurnRunner"]
