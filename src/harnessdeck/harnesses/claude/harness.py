"""HarnessDeck adapter implementation over one Claude Agent SDK session."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...core.enums.operations.abort_mode import AbortMode
from ...core.enums.operations.capability import Capability
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.harness.turn_aborted import TurnAborted
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.active_turn import ActiveTurn
from ...runtime.supervision.base_harness import BaseHarness
from ...runtime.supervision.emitter import Emit
from .config import ClaudeConfig
from .connection import ClaudeConnection
from .metadata import CLAUDE_HARNESS_INFO
from .streaming.turn_runner import ClaudeTurnRunner


class ClaudeHarness(BaseHarness):
    """HarnessDeck adapter over one Claude Agent SDK client session."""

    info = CLAUDE_HARNESS_INFO

    def __init__(self, config: ClaudeConfig) -> None:
        super().__init__(event_buffer_capacity=config.event_buffer_capacity)
        self._config = config
        self._connection = ClaudeConnection(config, self)

    @property
    def current_model(self) -> str | None:
        return self._connection.model

    # ------------------------------------------------------------------
    # Lifecycle hooks
    # ------------------------------------------------------------------

    async def _open(self, context: HarnessContext) -> str | None:
        checkpoint = self.validate_checkpoint(context, self.info)
        return await self._connection.open(context, checkpoint)

    async def _delete_session(self) -> None:
        self._connection.session_id = self._native_session_id
        self._native_session_id = await self._connection.delete_session()

    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None:
        turn.abort_mode = mode
        turn.abort_event.set()
        if mode is AbortMode.FORCE and self.info.supports(Capability.FORCE_ABORT):
            await self._connection.force_abort()
        else:
            await self._connection.interrupt()

    async def _close(self) -> None:
        await self._connection.close()

    # ------------------------------------------------------------------
    # Turns
    # ------------------------------------------------------------------

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        sdk = self._connection.sdk
        if sdk is None:  # pragma: no cover - guarded by base
            raise HarnessTurnError("claude harness is not open", code="not_started")
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        self._connection.set_emit(emit)
        try:
            client = await self._connection.ensure_client(self.current_context)
            runner = ClaudeTurnRunner(
                sdk=sdk,
                client=client,
                session_id=self._connection.session_id,
                model_name=self._connection.model,
                effort=self._connection.effort,
            )
            result = await runner.run(turn, emit)
            self._connection.update_session(runner.session_id, runner.model)
            if runner.session_id and runner.session_id != self._native_session_id:
                self._native_session_id = runner.session_id
            return result
        finally:
            self._connection.set_emit(None)

    # ------------------------------------------------------------------
    # Model controls
    # ------------------------------------------------------------------

    async def _list_models(self) -> tuple[ModelOption, ...]:
        return await self._connection.models.list_models()

    async def _apply_model(self, selection: ModelSelection) -> None:
        await self._connection.models.apply_model(selection)

    def _checkpoint_data(self) -> Mapping[str, Any]:
        return self._connection.models.checkpoint_data()


__all__ = ["ClaudeHarness"]
