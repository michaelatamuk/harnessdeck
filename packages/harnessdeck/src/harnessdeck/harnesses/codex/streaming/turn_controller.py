"""Codex turn execution, steering, aborts, and interaction failure handling."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.errors.system.checkpoint_error import CheckpointError
from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.turn.turn_result import TurnResult
from ..app_server.rpc import CodexRpcError
from ..options import build_turn_input
from ..support.serialization import json_safe
from .error_classifier import classify_codex_error
from .turn_binding import CodexTurnBinding
from .turn_runner import CodexTurnRunner
from .turn_state import CodexTurnState

if TYPE_CHECKING:
    from ....core.models.harness.harness_input import HarnessInput
    from ....runtime.supervision.active_turn import ActiveTurn
    from ....runtime.supervision.emitter import Emit
    from ..connection import CodexConnection


class CodexTurnController:
    """Execute turns and handle steer, interrupt, and forced teardown."""

    def __init__(self, connection: CodexConnection) -> None:
        self._connection = connection

    async def run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        connection = self._connection
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        context = connection.current_context
        try:
            await connection.ensure_ready(context)
        except CheckpointError as exc:
            if turn.abort_event.is_set():
                raise TurnAborted("aborted") from None
            raise HarnessTurnError(
                str(exc), code="codex_thread_unavailable", category="checkpoint"
            ) from None
        except ConfigurationError as exc:
            if turn.abort_event.is_set():
                raise TurnAborted("aborted") from None
            raise HarnessTurnError(
                str(exc), code="codex_model_provider_unavailable", category="configuration"
            ) from None
        except Exception:
            if turn.abort_event.is_set():
                raise TurnAborted("aborted") from None
            raise
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        if connection.thread_id is None:
            raise HarnessTurnError(
                "codex thread is not open", code="not_started", category="harness"
            )
        state = CodexTurnState(
            thread_id=connection.thread_id,
            model=connection.model or connection.thread_model,
            effort=connection.effort,
            usage_baseline=connection.last_usage_total,
        )
        binding = CodexTurnBinding(state=state, emit=emit)
        connection.activate_binding(binding)
        try:
            params: dict[str, Any] = {
                "threadId": connection.thread_id,
                "input": build_turn_input(turn.content.content, cwd=connection.cwd),
            }
            if connection.model:
                params["model"] = connection.model
            if connection.effort:
                params["effort"] = connection.effort
            if connection.config.output_schema is not None:
                params["outputSchema"] = json_safe(dict(connection.config.output_schema))
            rpc = connection.require_rpc()
            try:
                result = await rpc.request("turn/start", params)
            except CodexRpcError as exc:
                if exc.code == -32001:
                    await connection.force_abort()
                raise classify_codex_error(exc) from None
            turn_id = _extract_turn_id(result)
            if turn_id is None:
                raise HarnessTurnError(
                    "codex turn/start response did not include a turn id",
                    code="codex_protocol_error",
                    category="protocol",
                )
            state.turn_id = turn_id
            binding.turn_ready.set()
            connection.mark_binding_ready()
            return await CodexTurnRunner(connection, binding, turn).run()
        finally:
            if state.usage_total_after is not None:
                connection.last_usage_total = state.usage_total_after
            connection.clear_binding(binding)

    async def force_abort(self) -> None:
        connection = self._connection
        connection.mark_thread_not_ready()
        rpc = connection.take_rpc()
        if rpc is not None:
            await connection.abort_rpc(rpc)
        binding = connection.active_binding
        if binding is not None:
            binding.push_closed(-32002, "codex app-server aborted")

    async def interrupt(self, turn: ActiveTurn | None = None) -> None:
        _ = turn
        connection = self._connection
        binding = connection.active_binding
        if binding is None:
            return
        try:
            await asyncio.wait_for(
                binding.turn_ready.wait(), timeout=connection.config.request_timeout_s
            )
        except TimeoutError:
            await self.force_abort()
            return
        turn_id = binding.state.turn_id
        rpc = connection.idle_rpc()
        if turn_id is None or rpc is None:
            return
        try:
            await rpc.request(
                "turn/interrupt",
                {"threadId": connection.thread_id, "turnId": turn_id},
                timeout=min(5.0, connection.config.request_timeout_s),
            )
        except CodexRpcError:
            if connection.active_binding is binding and binding.state.turn_completed is None:
                await self.force_abort()

    async def steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        connection = self._connection
        ready = asyncio.create_task(connection.wait_binding_ready())
        aborted = asyncio.create_task(turn.abort_event.wait())
        try:
            done, _ = await asyncio.wait(
                {ready, aborted},
                timeout=connection.config.request_timeout_s,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            for waiter in (ready, aborted):
                if not waiter.done():
                    waiter.cancel()
            await asyncio.gather(ready, aborted, return_exceptions=True)
        if aborted in done or turn.abort_event.is_set():
            raise HarnessTurnError(
                "codex turn was aborted before steering",
                code="steer_unavailable",
                category="interaction",
            )
        if ready not in done:
            raise HarnessTurnError(
                "codex turn did not start in time for steering",
                code="steer_unavailable",
                category="interaction",
            )
        binding = connection.active_binding
        if binding is None or binding.state.turn_id is None:
            raise HarnessTurnError(
                "no active codex turn to steer",
                code="steer_unavailable",
                category="interaction",
            )
        params = {
            "threadId": connection.thread_id,
            "input": build_turn_input(content.content, cwd=connection.cwd),
            "expectedTurnId": binding.state.turn_id,
        }
        rpc = connection.require_rpc()
        try:
            await rpc.request("turn/steer", params)
        except CodexRpcError as exc:
            raise classify_codex_error(exc) from None

    async def fail_active_turn(
        self, error: HarnessTurnError, *, turn_id: Any = None
    ) -> None:
        connection = self._connection
        binding = connection.active_binding
        if binding is None:
            return
        if binding.state.fatal_error is None:
            binding.state.fatal_error = error
        resolved = binding.state.turn_id
        if resolved is None and isinstance(turn_id, str) and turn_id:
            resolved = turn_id
        if resolved is None:
            return
        task = asyncio.create_task(self._interrupt_after_failure(resolved))
        connection.track_background_task(task)

    async def _interrupt_after_failure(self, turn_id: str) -> None:
        await asyncio.sleep(0)
        connection = self._connection
        rpc = connection.idle_rpc()
        if rpc is None:
            return
        with suppress(Exception):
            await rpc.request(
                "turn/interrupt",
                {"threadId": connection.thread_id, "turnId": turn_id},
                timeout=min(5.0, connection.config.request_timeout_s),
            )


def _extract_turn_id(result: Any) -> str | None:
    if not isinstance(result, Mapping):
        return None
    turn = result.get("turn")
    if isinstance(turn, Mapping):
        turn_id = turn.get("id")
        if isinstance(turn_id, str) and turn_id:
            return turn_id
    turn_id = result.get("turnId")
    return turn_id if isinstance(turn_id, str) and turn_id else None


__all__ = ["CodexTurnController"]
