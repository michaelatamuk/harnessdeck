"""HarnessDeck adapter implementation over one DeepSeek Harness SDK runtime."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...core.models.harness.harness_context import HarnessContext
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.active_turn import ActiveTurn
from ...runtime.supervision.base_harness import BaseHarness
from ...runtime.supervision.emitter import Emit
from .config import DeepSeekConfig
from .connection import DeepSeekConnection
from .metadata import DEEPSEEK_HARNESS_INFO


class DeepSeekHarness(BaseHarness):
    """HarnessDeck adapter over one DeepSeek Harness SDK runtime and session."""

    info = DEEPSEEK_HARNESS_INFO

    def __init__(self, config: DeepSeekConfig) -> None:
        super().__init__(event_buffer_capacity=config.event_buffer_capacity)
        self._config = config
        self._connection = DeepSeekConnection(config, self)

    @property
    def current_model(self) -> str | None:
        return self._connection.model or None

    async def _open(self, context: HarnessContext) -> str | None:
        checkpoint = self.validate_checkpoint(context, self.info)
        return await self._connection.open(context, checkpoint)

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        return await self._connection.run_turn(turn, emit)

    async def _close(self) -> None:
        await self._connection.close()

    def _checkpoint_data(self) -> Mapping[str, Any]:
        return self._connection.checkpoint_data()


__all__ = ["DeepSeekHarness"]
