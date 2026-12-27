"""Structural protocol for one single-agent harness cycle."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from ..enums.lifecycle.harness_state import HarnessState
from ..enums.operations.abort_mode import AbortMode
from ..enums.operations.delivery_mode import DeliveryMode
from ..events.envelope.event_envelope import EventEnvelope
from ..models.checkpoint import Checkpoint
from ..models.harness.harness_context import HarnessContext
from ..models.harness.harness_info import HarnessInfo
from ..models.harness.harness_input import HarnessInput
from ..models.harness.thread_metadata import ThreadMetadata
from ..models.model.model_option import ModelOption
from ..models.model.model_selection import ModelSelection
from ..models.turn.send_receipt import SendReceipt


@runtime_checkable
class Harness(Protocol):
    """One single-agent harness cycle.

    Implementations are expected to be concurrent-safe: commands may be issued
    from different tasks, while ``events`` and ``turn_events`` are alternative
    views over one logical single-consumer observation channel.
    """

    @property
    def info(self) -> HarnessInfo:
        """Static identity and capabilities of this harness adapter."""
        ...

    @property
    def state(self) -> HarnessState:
        """Current lifecycle state."""
        ...

    @property
    def native_session_id(self) -> str | None:
        """Native harness session/thread ID once the cycle is started."""
        ...

    async def start(self, context: HarnessContext) -> None:
        """Validate host compatibility, open the native session, and settle in IDLE."""
        ...

    async def stop(self) -> None:
        """Stop the cycle idempotently, close events, and settle in STOPPED."""
        ...

    def events(self) -> AsyncIterator[EventEnvelope]:
        """Return the cycle-long ordered observation stream."""
        ...

    def turn_events(self, turn_id: str | None = None) -> AsyncIterator[EventEnvelope]:
        """Return one finite turn view over the same observation channel."""
        ...

    async def send(
        self, content: HarnessInput, *, mode: DeliveryMode = DeliveryMode.AUTO
    ) -> SendReceipt:
        """Accept input and return its message-to-turn receipt without waiting."""
        ...

    async def abort(self, *, mode: AbortMode = AbortMode.GRACEFUL) -> None:
        """Request cancellation of the active turn."""
        ...

    async def pause(self) -> None:
        """Pause the active turn when ``PAUSE_RESUME`` is supported."""
        ...

    async def resume(self) -> None:
        """Resume a paused turn when ``PAUSE_RESUME`` is supported."""
        ...

    async def export_checkpoint(self) -> Checkpoint | None:
        """Return the latest opaque checkpoint, or None when unsupported."""
        ...

    async def thread_metadata(self) -> ThreadMetadata | None:
        """Return native thread/session metadata, or None when unavailable."""
        ...

    async def list_models(self) -> tuple[ModelOption, ...]:
        """List models currently available to this harness."""
        ...

    async def set_model(self, selection: ModelSelection) -> None:
        """Select the model and/or effort used by subsequent turns."""
        ...

    async def delete_session(self) -> None:
        """Delete the current native session's saved state when supported."""
        ...
