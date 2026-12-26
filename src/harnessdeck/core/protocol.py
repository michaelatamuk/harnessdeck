"""Structural protocols implemented by every driver."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from typing import Any, Protocol, runtime_checkable

from .enums import AbortMode, DeliveryMode, HarnessState
from .events import EventEnvelope
from .models import (
    Checkpoint,
    HarnessContext,
    HarnessInput,
    ModelOption,
    ModelSelection,
    ProviderInfo,
    SendReceipt,
)


@runtime_checkable
class Harness(Protocol):
    """One single-agent harness cycle.

    Implementations are expected to be concurrent-safe: commands may be issued
    from different tasks, while ``events`` and ``turn_events`` are alternative
    views over one logical single-consumer observation channel.
    """

    @property
    def info(self) -> ProviderInfo:
        """Static identity and capabilities of this driver."""
        ...

    @property
    def state(self) -> HarnessState:
        """Current lifecycle state."""
        ...

    @property
    def native_session_id(self) -> str | None:
        """Provider-native session/thread ID once the cycle is started."""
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

    async def list_models(self) -> tuple[ModelOption, ...]:
        """List models currently available to this harness."""
        ...

    async def set_model(self, selection: ModelSelection) -> None:
        """Select the model and/or effort used by subsequent turns."""
        ...


@runtime_checkable
class HarnessProvider(Protocol):
    """Factory and capability declaration for one driver."""

    @property
    def info(self) -> ProviderInfo:
        """Static identity of harnesses created by this provider."""
        ...

    def create(self, config: Mapping[str, Any] | None = None) -> Harness:
        """Validate provider-owned config and return an unstarted harness."""
        ...


__all__ = ["Harness", "HarnessProvider"]
