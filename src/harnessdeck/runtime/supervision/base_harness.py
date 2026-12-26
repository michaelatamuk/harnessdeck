"""Shared lifecycle, turn supervision, and event plumbing for harness adapters."""

from __future__ import annotations

import asyncio
import uuid
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import AsyncIterator, Mapping
from contextlib import suppress
from typing import Any

from ...core.enums.lifecycle.harness_state import HarnessState
from ...core.enums.operations.abort_mode import AbortMode
from ...core.enums.operations.capability import Capability
from ...core.enums.operations.delivery_mode import DeliveryMode
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.harness.unsupported_capability_error import UnsupportedCapabilityError
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.errors.system.protocol_error import ProtocolError
from ...core.errors.system.state_error import StateError
from ...core.events.activity.tool_event import ToolEvent
from ...core.events.envelope.event_envelope import EventEnvelope
from ...core.events.envelope.event_payload import EventPayload
from ...core.events.lifecycle.lifecycle_phase import LifecyclePhase
from ...core.events.lifecycle.state_changed import StateChanged
from ...core.events.lifecycle.turn_lifecycle import TurnLifecycle
from ...core.events.lifecycle.turn_phase import TurnPhase
from ...core.events.output.output_channel import OutputChannel
from ...core.events.output.output_event import OutputEvent
from ...core.events.output.output_kind import OutputKind
from ...core.events.output.output_operation import OutputOperation
from ...core.interactions.approval_request import ApprovalRequest
from ...core.interactions.approval_response import ApprovalResponse
from ...core.models.checkpoint import Checkpoint
from ...core.models.constants import PROTOCOL_VERSION
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.harness_info import HarnessInfo
from ...core.models.harness.harness_input import HarnessInput
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from ...core.models.turn.send_receipt import SendReceipt
from ...core.models.turn.turn_result import TurnResult
from .active_turn import ActiveTurn
from .checkpoint_policy import build_checkpoint, validate_checkpoint
from .emitter import Emit
from .event_channel import EventChannel
from .turn_results import (
    aborted_result,
    normalize_result,
    result_from_exception,
    terminal_phase,
)


class BaseHarness(ABC):
    """Base implementation of the single-consumer harness state machine.

    Subclasses implement ``_open`` and ``_run_turn`` and optionally override
    ``_close``, ``_steer``, ``_abort``, ``_checkpoint_data``, ``_list_models``
    and ``_apply_model``. The base class serializes turns, emits normalized
    lifecycle events, normalizes adapter failures, and keeps checkpoint
    metadata consistent.
    """

    info: HarnessInfo

    def __init__(self, *, event_buffer_capacity: int = 1024) -> None:
        self._events = EventChannel(event_buffer_capacity)
        self._state = HarnessState.NEW
        self._context: HarnessContext | None = None
        self._native_session_id: str | None = None
        self._pending: deque[ActiveTurn] = deque()
        self._active: ActiveTurn | None = None
        self._supervisor_task: asyncio.Task[None] | None = None
        self._stop_lock = asyncio.Lock()
        self._stopping = False
        self._session_open = False
        self._latest_checkpoint: Checkpoint | None = None
        self._checkpoint_sequence = 0

    # ------------------------------------------------------------------
    # Public contract
    # ------------------------------------------------------------------

    @property
    def state(self) -> HarnessState:
        return self._state

    @property
    def native_session_id(self) -> str | None:
        return self._native_session_id

    @property
    def context(self) -> HarnessContext | None:
        """Context supplied to ``start`` (read-only host metadata)."""

        return self._context

    @property
    def active_turn(self) -> ActiveTurn | None:
        """The currently executing turn, if any."""

        return self._active

    async def start(self, context: HarnessContext) -> None:
        """Open one cycle and settle in IDLE, validating capability declarations."""

        if self._state is not HarnessState.NEW:
            raise StateError(f"cannot start a harness in state {self._state.value}")
        if self.info.protocol_version != PROTOCOL_VERSION:
            raise ProtocolError(
                f"harness adapter speaks protocol {self.info.protocol_version!r}; "
                f"this runtime speaks {PROTOCOL_VERSION!r}"
            )
        missing = self.info.required_host_capabilities - context.host_capabilities
        if missing:
            names = ", ".join(sorted(item.value for item in missing))
            raise UnsupportedCapabilityError(f"host is missing required capabilities: {names}")

        self._context = context
        self._pending.clear()
        try:
            native_id = await self._open(context)
        except (CheckpointError, UnsupportedCapabilityError, HarnessTurnError):
            raise
        except Exception as exc:  # pragma: no cover - defensive normalization
            raise HarnessTurnError(
                f"harness adapter failed to open session: {type(exc).__name__}",
                code="startup_failed",
                category="startup",
            ) from exc
        self._native_session_id = native_id
        self._session_open = True
        self._set_state(HarnessState.IDLE)
        await self._emit_payload(StateChanged(HarnessState.NEW, HarnessState.IDLE), turn_id=None)
        await self._publish_checkpoint()

    async def stop(self) -> None:
        """Stop the cycle idempotently, aborting an active turn when necessary.

        Concurrent calls serialize on one lock. Callers should keep draining
        ``events()`` while stopping when a slow consumer may have filled the
        bounded event buffer.
        """

        async with self._stop_lock:
            await self._stop_locked()

    async def _stop_locked(self) -> None:
        if self._state is HarnessState.STOPPED:
            return
        self._stopping = True
        self._pending.clear()

        if self._state is HarnessState.RUNNING:
            active = self._active
            task = self._supervisor_task
            if active is not None and not active.terminal_emitted:
                if self.info.supports(Capability.GRACEFUL_ABORT) and task is not None and not task.done():
                    await self._abort(active, AbortMode.GRACEFUL)
                else:
                    if task is not None and not task.done():
                        task.cancel()
                        with suppress(asyncio.CancelledError):
                            await task
                    if not active.terminal_emitted:
                        if not active.started_emitted:
                            await self._emit_started(active)
                        await self._emit_terminal(active, aborted_result(active))
            if task is not None and not task.done():
                with suppress(asyncio.CancelledError):
                    await task
            self._active = None

        if self._session_open:
            await self._safe_close()
            self._session_open = False

        previous = self._state
        self._set_state(HarnessState.STOPPED)
        if previous is not HarnessState.NEW:
            await self._emit_payload(StateChanged(previous, HarnessState.STOPPED), turn_id=None)
        elif not self._events.ended:
            await self._emit_payload(StateChanged(HarnessState.NEW, HarnessState.STOPPED), turn_id=None)
        await self._finish_events()

    def events(self) -> AsyncIterator[EventEnvelope]:
        """Return the cycle-long observation stream."""

        return self._events.events()

    def turn_events(self, turn_id: str | None = None) -> AsyncIterator[EventEnvelope]:
        """Return the next unconsumed turn from STARTED through its terminal."""

        return self._events.turn_events(turn_id)

    async def send(
        self, content: HarnessInput, *, mode: DeliveryMode = DeliveryMode.AUTO
    ) -> SendReceipt:
        """Accept input and return immediately with its turn association."""

        if self._stopping or self._state is HarnessState.STOPPED:
            raise StateError("harness is stopping or stopped")
        if mode is DeliveryMode.STEER:
            if not self.info.supports(Capability.STEER):
                raise UnsupportedCapabilityError("harness adapter does not support steering")
            active = self._active
            if self._state is not HarnessState.RUNNING or active is None:
                raise StateError("steering requires an active turn")
            await self._steer(active, content)
            return SendReceipt(
                message_id=uuid.uuid4().hex,
                turn_id=active.turn_id,
                accepted_mode=DeliveryMode.STEER,
            )

        if self._state not in {HarnessState.IDLE, HarnessState.RUNNING}:
            raise StateError(f"cannot send input while harness is {self._state.value}")

        if self._state is HarnessState.RUNNING:
            accepted_mode = DeliveryMode.FOLLOW_UP
        else:
            accepted_mode = DeliveryMode.AUTO if mode is DeliveryMode.AUTO else DeliveryMode.FOLLOW_UP

        turn = ActiveTurn(
            turn_id=uuid.uuid4().hex,
            message_id=uuid.uuid4().hex,
            content=content,
            accepted_mode=accepted_mode,
        )
        if self._state is HarnessState.IDLE:
            # Make the first turn active synchronously so steering or aborting
            # immediately after send() targets it before the supervisor runs.
            self._active = turn
            self._set_state(HarnessState.RUNNING)
            await self._emit_payload(StateChanged(HarnessState.IDLE, HarnessState.RUNNING), turn_id=None)
            self._supervisor_task = asyncio.create_task(
                self._supervise(), name=f"harnessdeck-supervisor-{self.info.name}"
            )
        else:
            self._pending.append(turn)
        return SendReceipt(message_id=turn.message_id, turn_id=turn.turn_id, accepted_mode=accepted_mode)

    async def abort(self, *, mode: AbortMode = AbortMode.GRACEFUL) -> None:
        """Request cancellation of the active turn."""

        if mode is AbortMode.GRACEFUL and not self.info.supports(Capability.GRACEFUL_ABORT):
            raise UnsupportedCapabilityError("harness adapter does not support graceful abort")
        if mode is AbortMode.FORCE and not self.info.supports(Capability.FORCE_ABORT):
            raise UnsupportedCapabilityError("harness adapter does not support forced abort")
        active = self._active
        if self._state is not HarnessState.RUNNING or active is None:
            raise StateError("no active turn to abort")
        await self._abort(active, mode)

    async def pause(self) -> None:
        raise UnsupportedCapabilityError("harness adapter does not support pause/resume")

    async def resume(self) -> None:
        raise UnsupportedCapabilityError("harness adapter does not support pause/resume")

    async def export_checkpoint(self) -> Checkpoint | None:
        """Return the latest checkpoint published during this cycle."""

        return self._latest_checkpoint

    async def list_models(self) -> tuple[ModelOption, ...]:
        if not self.info.supports(Capability.MODEL_DISCOVERY):
            raise UnsupportedCapabilityError("harness adapter does not support model discovery")
        if self._state is HarnessState.STOPPED:
            raise StateError("harness is stopped")
        return await self._list_models()

    async def set_model(self, selection: ModelSelection) -> None:
        if not self.info.supports(Capability.MODEL_SELECTION):
            raise UnsupportedCapabilityError("harness adapter does not support model selection")
        if self._state is HarnessState.STOPPED:
            raise StateError("harness is stopped")
        await self._apply_model(selection)

    # ------------------------------------------------------------------
    # Adapter hooks
    # ------------------------------------------------------------------

    @abstractmethod
    async def _open(self, context: HarnessContext) -> str | None:
        """Open the native harness session and return its ID if it has one."""

    async def _close(self) -> None:
        """Close adapter resources; must be safe after partial startup."""

        return None

    @abstractmethod
    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        """Execute one turn and return its terminal result."""

    async def _steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        raise UnsupportedCapabilityError("harness adapter does not support steering")

    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None:
        """Default abort signal: set the turn's event; adapters may override."""

        turn.abort_mode = mode
        turn.abort_event.set()

    def _checkpoint_data(self) -> Mapping[str, Any]:
        """Adapter-owned extra checkpoint data (must be JSON-safe)."""

        return {}

    async def _list_models(self) -> tuple[ModelOption, ...]:
        raise UnsupportedCapabilityError("harness adapter does not support model discovery")

    async def _apply_model(self, selection: ModelSelection) -> None:
        raise UnsupportedCapabilityError("harness adapter does not support model selection")

    # ------------------------------------------------------------------
    # Helpers for adapter hooks
    # ------------------------------------------------------------------

    @property
    def current_context(self) -> HarnessContext:
        """Return the active context or raise if called before ``start``."""

        if self._context is None:
            raise StateError("harness has not been started")
        return self._context

    async def request_approval(
        self,
        *,
        tool_call_id: str,
        tool_name: str,
        arguments: Mapping[str, Any] | None = None,
        reason: str | None = None,
    ) -> ApprovalResponse:
        """Ask the host to approve one tool call, failing closed if unavailable."""

        turn = self._active
        if turn is None:
            raise StateError("approval can only be requested during an active turn")
        request = ApprovalRequest(
            request_id=f"approval-{uuid.uuid4().hex}",
            tool_call_id=tool_call_id,
            tool_name=tool_name,
            arguments=dict(arguments or {}),
            reason=reason,
        )
        handler = self._context.approvals if self._context is not None else None
        if handler is None:
            return ApprovalResponse(
                request_id=request.request_id,
                approved=False,
                reason="no approval handler is configured",
            )
        response = await handler(request)
        if response.request_id != request.request_id:
            raise ProtocolError("approval handler returned a mismatched request_id")
        return response

    async def emit_tool(
        self,
        tool_call_id: str,
        name: str,
        phase: LifecyclePhase,
        *,
        arguments: Mapping[str, Any] | None = None,
        result: Any = None,
        error: str | None = None,
    ) -> None:
        """Convenience helper for emitting normalized tool lifecycle events."""

        await self._emit_active(
            ToolEvent(
                tool_call_id=tool_call_id,
                name=name,
                phase=phase,
                arguments=dict(arguments) if arguments is not None else None,
                result=result,
                error=error,
            )
        )

    async def emit_text(self, text: str, *, output_id: str = "answer", final: bool = False) -> None:
        """Convenience helper for answer text deltas/finals."""

        if not text:
            return
        await self._emit_active(
            OutputEvent(
                output_id=output_id,
                kind=OutputKind.TEXT,
                channel=OutputChannel.ANSWER,
                operation=OutputOperation.FINAL if final else OutputOperation.DELTA,
                content=text,
            )
        )

    async def _emit_active(self, payload: EventPayload) -> None:
        if self._active is None:
            raise ProtocolError("harness adapter attempted to emit an event without an active turn")
        await self._emit_payload(payload, turn_id=self._active.turn_id)

    # ------------------------------------------------------------------
    # Runtime internals
    # ------------------------------------------------------------------

    def _set_state(self, new_state: HarnessState) -> None:
        self._state = new_state

    async def _supervise(self) -> None:
        try:
            while self._active is not None or self._pending:
                if self._active is None:
                    self._active = self._pending.popleft()
                turn = self._active
                await self._emit_started(turn)
                result = await self._execute_turn(turn)
                await self._emit_terminal(turn, result)
                self._active = None
                await self._publish_checkpoint()

            if self._state is HarnessState.RUNNING:
                self._set_state(HarnessState.IDLE)
                await self._emit_payload(
                    StateChanged(HarnessState.RUNNING, HarnessState.IDLE), turn_id=None
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - defensive supervisor guard
            self._set_state(HarnessState.FAILED)
            await self._emit_payload(
                StateChanged(HarnessState.RUNNING, HarnessState.FAILED), turn_id=None
            )
            raise ProtocolError(f"turn supervisor failed: {type(exc).__name__}") from exc
        finally:
            self._supervisor_task = None

    async def _emit_started(self, turn: ActiveTurn) -> None:
        if turn.started_emitted:
            return
        turn.started_emitted = True
        await self._emit_payload(TurnLifecycle(TurnPhase.STARTED), turn_id=turn.turn_id)

    async def _execute_turn(self, turn: ActiveTurn) -> TurnResult:
        try:
            result = await self._run_turn(turn, self._emit_active)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            result = result_from_exception(exc)
        return normalize_result(turn, result)

    async def _emit_terminal(self, turn: ActiveTurn, result: TurnResult) -> None:
        if turn.terminal_emitted:
            raise ProtocolError(f"turn {turn.turn_id!r} already has a terminal event")
        turn.terminal_emitted = True
        await self._emit_payload(TurnLifecycle(terminal_phase(result), result), turn_id=turn.turn_id)

    async def _emit_payload(self, payload: EventPayload, *, turn_id: str | None) -> None:
        context = self._context
        await self._events.emit(
            payload,
            agent_id=context.agent_id if context is not None else "agent",
            host_session_id=context.host_session_id if context is not None else "session",
            native_session_id=self._native_session_id,
            turn_id=turn_id,
        )

    async def _publish_checkpoint(self) -> None:
        if not self.info.supports(Capability.CHECKPOINT) or self._context is None:
            return
        if self._native_session_id is None:
            return
        self._checkpoint_sequence += 1
        self._latest_checkpoint = build_checkpoint(
            info=self.info,
            context=self._context,
            native_session_id=self._native_session_id,
            sequence=self._checkpoint_sequence,
            data=self._checkpoint_data(),
        )

    async def _safe_close(self) -> None:
        with suppress(Exception):
            await self._close()

    async def _finish_events(self) -> None:
        await self._events.finish()

    @staticmethod
    def validate_checkpoint(context: HarnessContext, info: HarnessInfo) -> Checkpoint | None:
        """Validate policy and harness ownership and return the reusable checkpoint."""

        return validate_checkpoint(context, info)


__all__ = ["BaseHarness"]
