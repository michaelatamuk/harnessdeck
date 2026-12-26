"""High-level wrapper around one started harness."""

from __future__ import annotations

from collections.abc import AsyncIterator

from ...core.enums.operations.abort_mode import AbortMode
from ...core.enums.operations.delivery_mode import DeliveryMode
from ...core.errors.system.protocol_error import ProtocolError
from ...core.errors.system.state_error import StateError
from ...core.events.envelope.event_envelope import EventEnvelope
from ...core.events.lifecycle.turn_lifecycle import TurnLifecycle
from ...core.models.checkpoint import Checkpoint
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.harness_info import HarnessInfo
from ...core.models.harness.harness_input import HarnessInput
from ...core.models.harness.thread_metadata import ThreadMetadata
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from ...core.models.turn.send_receipt import SendReceipt
from ...core.models.turn.turn_result import TurnResult
from ...core.protocols.harness import Harness


class RuntimeSession:
    """A started harness plus the host context that owns it."""

    def __init__(self, harness: Harness, context: HarnessContext) -> None:
        self.harness = harness
        self.context = context
        self._closed = False

    @property
    def id(self) -> str:
        """Host-owned session identifier."""

        return self.context.host_session_id

    @property
    def agent_id(self) -> str:
        return self.context.agent_id

    @property
    def native_session_id(self) -> str | None:
        return self.harness.native_session_id

    @property
    def info(self) -> HarnessInfo:
        return self.harness.info

    @property
    def closed(self) -> bool:
        return self._closed

    async def send(
        self, content: str | HarnessInput, *, mode: DeliveryMode = DeliveryMode.AUTO
    ) -> SendReceipt:
        self._ensure_open()
        harness_input = HarnessInput(content=content) if isinstance(content, str) else content
        return await self.harness.send(harness_input, mode=mode)

    async def run(
        self, content: str | HarnessInput, *, mode: DeliveryMode = DeliveryMode.AUTO
    ) -> TurnResult:
        """Send one input, consume its turn stream, and return its terminal result."""

        self._ensure_open()
        receipt = await self.send(content, mode=mode)
        terminal: TurnLifecycle | None = None
        async for envelope in self.harness.turn_events(receipt.turn_id):
            if isinstance(envelope.payload, TurnLifecycle) and envelope.payload.result is not None:
                terminal = envelope.payload
        if terminal is None or terminal.result is None:
            raise ProtocolError("turn stream ended without a terminal TurnResult")
        return terminal.result

    async def abort(self, *, mode: AbortMode = AbortMode.GRACEFUL) -> None:
        self._ensure_open()
        await self.harness.abort(mode=mode)

    async def pause(self) -> None:
        self._ensure_open()
        await self.harness.pause()

    async def resume(self) -> None:
        self._ensure_open()
        await self.harness.resume()

    async def export_checkpoint(self) -> Checkpoint | None:
        return await self.harness.export_checkpoint()

    async def thread_metadata(self) -> ThreadMetadata | None:
        return await self.harness.thread_metadata()

    async def list_models(self) -> tuple[ModelOption, ...]:
        return await self.harness.list_models()

    async def set_model(self, selection: ModelSelection) -> None:
        await self.harness.set_model(selection)

    async def delete_session(self) -> None:
        """Delete saved native session state for this cycle when supported."""

        self._ensure_open()
        await self.harness.delete_session()

    def events(self) -> AsyncIterator[EventEnvelope]:
        return self.harness.events()

    def turn_events(self, turn_id: str | None = None) -> AsyncIterator[EventEnvelope]:
        return self.harness.turn_events(turn_id)

    async def aclose(self) -> None:
        if self._closed:
            return
        await self.harness.stop()
        self._closed = True

    async def __aenter__(self) -> RuntimeSession:
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.aclose()

    def _ensure_open(self) -> None:
        if self._closed:
            raise StateError("session is closed")


__all__ = ["RuntimeSession"]
