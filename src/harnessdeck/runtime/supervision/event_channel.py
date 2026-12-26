"""Bounded single-consumer event channel used by BaseHarness."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncGenerator, AsyncIterator
from typing import cast

from ...core.errors.system.protocol_error import ProtocolError
from ...core.errors.system.state_error import StateError
from ...core.events.envelope.event_envelope import EventEnvelope
from ...core.events.envelope.event_payload import EventPayload
from ...core.events.lifecycle.turn_lifecycle import TurnLifecycle
from ...core.events.lifecycle.turn_phase import TERMINAL_TURN_PHASES, TurnPhase

_END = object()


class EventChannel:
    """Single-producer, single-consumer ordered queue for event envelopes.

    ``events`` and ``turn_events`` are alternative views over the same queue.
    Only one active iterator is allowed at a time; a second iterator raises
    ``StateError``. Sequence numbers are assigned in emission order.
    """

    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("event_buffer_capacity must be positive")
        self._queue: asyncio.Queue[EventEnvelope | object] = asyncio.Queue(maxsize=capacity)
        self._sequence = 0
        self._consumer_active = False
        self._ended = False

    @property
    def ended(self) -> bool:
        return self._ended

    async def emit(
        self,
        payload: EventPayload,
        *,
        agent_id: str,
        host_session_id: str,
        native_session_id: str | None,
        turn_id: str | None,
    ) -> None:
        """Append one envelope, blocking when the bounded buffer is full."""

        if self._ended:
            raise ProtocolError("cannot emit events after the event stream ended")
        self._sequence += 1
        envelope = EventEnvelope(
            sequence=self._sequence,
            timestamp=time.time(),
            agent_id=agent_id,
            host_session_id=host_session_id,
            native_session_id=native_session_id,
            turn_id=turn_id,
            payload=payload,
        )
        await self._queue.put(envelope)

    async def finish(self) -> None:
        """Close the stream idempotently by enqueueing the end sentinel."""

        if self._ended:
            return
        self._ended = True
        await self._queue.put(_END)

    async def events(self) -> AsyncIterator[EventEnvelope]:
        """Yield cycle-long events until ``finish`` closes the stream."""

        if self._consumer_active:
            raise StateError("observation stream already has an active consumer")
        if self._ended and self._queue.empty():
            return
        self._consumer_active = True
        try:
            while True:
                item = await self._queue.get()
                if item is _END:
                    return
                yield cast(EventEnvelope, item)
        finally:
            self._consumer_active = False

    async def turn_events(self, turn_id: str | None = None) -> AsyncIterator[EventEnvelope]:
        """Yield the next unconsumed turn from STARTED through its terminal."""

        cursor = cast(AsyncGenerator[EventEnvelope, None], self.events())
        selected: str | None = None
        try:
            async for envelope in cursor:
                payload = envelope.payload
                if selected is None:
                    if isinstance(payload, TurnLifecycle) and payload.phase is TurnPhase.STARTED:
                        if turn_id is not None and envelope.turn_id != turn_id:
                            raise ProtocolError(
                                f"turn stream is at {envelope.turn_id!r}, "
                                f"not requested turn {turn_id!r}"
                            )
                        selected = envelope.turn_id
                    else:
                        continue
                # A turn view carries only events belonging to that turn; cycle-level
                # events such as state changes are available on the events() view.
                if envelope.turn_id == selected:
                    yield envelope
                if (
                    isinstance(payload, TurnLifecycle)
                    and payload.phase in TERMINAL_TURN_PHASES
                    and envelope.turn_id == selected
                ):
                    return
        finally:
            await cursor.aclose()
        if selected is not None:
            raise ProtocolError(f"event stream closed before turn {selected!r} terminated")


__all__ = ["EventChannel"]
