"""HarnessDeck adapter implementation over one Codex app-server session."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...core.enums.operations.abort_mode import AbortMode
from ...core.enums.operations.capability import Capability
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.harness_input import HarnessInput
from ...core.models.harness.thread_metadata import ThreadMetadata
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.active_turn import ActiveTurn
from ...runtime.supervision.base_harness import BaseHarness
from ...runtime.supervision.emitter import Emit
from .config import CodexConfig
from .connection import CodexConnection
from .metadata import CODEX_HARNESS_INFO


class CodexHarness(BaseHarness):
    """HarnessDeck adapter over one Codex CLI app-server process and thread."""

    info = CODEX_HARNESS_INFO

    def __init__(self, config: CodexConfig) -> None:
        super().__init__(event_buffer_capacity=config.event_buffer_capacity)
        self._config = config
        self._connection = CodexConnection(config, self)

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
        self._native_session_id = await self._connection.delete_session(
            self.current_context
        )

    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None:
        turn.abort_mode = mode
        turn.abort_event.set()
        if mode is AbortMode.FORCE and self.info.supports(Capability.FORCE_ABORT):
            await self._connection.force_abort()
        else:
            await self._connection.interrupt(turn)

    async def _close(self) -> None:
        await self._connection.close()

    # ------------------------------------------------------------------
    # Turns and controls
    # ------------------------------------------------------------------

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        try:
            return await self._connection.run_turn(turn, emit)
        finally:
            thread_id = self._connection.thread_id
            if thread_id and thread_id != self._native_session_id:
                self._native_session_id = thread_id

    async def _steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        await self._connection.steer(turn, content)

    async def _thread_metadata(self) -> ThreadMetadata | None:
        return await self._connection.read_thread_metadata()

    # ------------------------------------------------------------------
    # Model controls
    # ------------------------------------------------------------------

    async def _list_models(self) -> tuple[ModelOption, ...]:
        return await self._connection.models.list_models()

    async def _apply_model(self, selection: ModelSelection) -> None:
        await self._connection.models.apply_model(selection)

    def _checkpoint_data(self) -> Mapping[str, Any]:
        return self._connection.models.checkpoint_data()


__all__ = ["CodexHarness"]
