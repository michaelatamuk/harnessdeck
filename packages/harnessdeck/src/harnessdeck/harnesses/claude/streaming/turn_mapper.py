"""Map Claude SDK messages into normalized HarnessDeck events and results."""

from __future__ import annotations

from typing import Any

from ....core.models.turn.turn_result import TurnResult
from ....runtime.supervision.emitter import Emit
from .message_mapper import ClaudeMessageMapper
from .result_builder import ClaudeResultBuilder
from .stream_events import ClaudeStreamEventHandler
from .turn_state import ClaudeTurnState


class ClaudeTurnMapper:
    """Translate Claude SDK messages into HarnessDeck events and a TurnResult."""

    normalize_tool_name = staticmethod(ClaudeMessageMapper.normalize_tool_name)

    def __init__(
        self, sdk: dict[str, Any], *, model_name: str | None, effort: str | None = None
    ) -> None:
        self._sdk = sdk
        self._stream = ClaudeStreamEventHandler()
        self._messages = ClaudeMessageMapper(sdk)
        self._results = ClaudeResultBuilder(sdk, model_name=model_name, effort=effort)

    async def handle(self, message: Any, state: ClaudeTurnState, emit: Emit) -> None:
        if isinstance(message, self._sdk["StreamEvent"]):
            await self._stream.handle(message, state, emit)
        else:
            await self._messages.handle(message, state, emit)

    async def finalize(self, state: ClaudeTurnState, emit: Emit) -> TurnResult:
        return await self._results.finalize(state, emit)


__all__ = ["ClaudeTurnMapper"]
