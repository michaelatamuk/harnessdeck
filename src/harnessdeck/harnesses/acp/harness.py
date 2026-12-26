"""HarnessDeck adapter implementation over one ACP agent process and session."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.thread_metadata import ThreadMetadata
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.active_turn import ActiveTurn
from ...runtime.supervision.base_harness import BaseHarness
from ...runtime.supervision.emitter import Emit
from .config import AcpConfig
from .connection import AcpConnection
from .metadata import ACP_HARNESS_INFO


class AcpHarness(BaseHarness):
    """HarnessDeck adapter over one generic ACP v1 agent process and session."""

    info = ACP_HARNESS_INFO

    def __init__(self, config: AcpConfig) -> None:
        super().__init__(event_buffer_capacity=config.event_buffer_capacity)
        self._config = config
        self._connection = AcpConnection(config, self)

    async def _open(self, context: HarnessContext) -> str | None:
        checkpoint = self.validate_checkpoint(context, self.info)
        return await self._connection.open(context, checkpoint)

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        return await self._connection.run_turn(turn, emit)

    async def _close(self) -> None:
        await self._connection.close()

    def _checkpoint_data(self) -> Mapping[str, Any]:
        return self._connection.checkpoint_data()

    async def _thread_metadata(self) -> ThreadMetadata | None:
        return self._connection.thread_metadata()

    async def _delete_session(self) -> None:
        new_session_id = await self._connection.delete_session()
        self._native_session_id = new_session_id


__all__ = ["AcpHarness"]
