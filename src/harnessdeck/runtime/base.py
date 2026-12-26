"""Shared lifecycle, turn supervision, and event plumbing for drivers."""

from __future__ import annotations

import asyncio
import time
import uuid
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field, replace
from typing import Any

from ..core.enums import (
    AbortMode,
    Capability,
    DeliveryMode,
    HarnessState,
    ResumePolicy,
    TurnStatus,
)
from ..core.errors import (
    CheckpointError,
    ProtocolError,
    ProviderTurnError,
    StateError,
    TurnAborted,
    UnsupportedCapabilityError,
)
from ..core.events import (
    TERMINAL_TURN_PHASES,
    EventEnvelope,
    EventPayload,
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    OutputKind,
    OutputOperation,
    StateChanged,
    ToolEvent,
    TurnLifecycle,
    TurnPhase,
)
from ..core.interactions import ApprovalRequest, ApprovalResponse
from ..core.models import (
    PROTOCOL_VERSION,
    Checkpoint,
    HarnessContext,
    HarnessInput,
    ModelOption,
    ModelSelection,
    ProviderInfo,
    SendReceipt,
    TurnError,
    TurnResult,
)

_END = object()
Emit = Callable[[EventPayload], Awaitable[None]]


@dataclass(slots=True)
class ActiveTurn:
    """Mutable per-turn state shared with provider hooks."""

    turn_id: str
    message_id: str
    content: HarnessInput
    accepted_mode: DeliveryMode
    started_at: float = field(default_factory=time.monotonic)
    abort_event: asyncio.Event = field(default_factory=asyncio.Event)
    abort_mode: AbortMode | None = None
    started_emitted: bool = False
    terminal_emitted: bool = False
    provider_state: dict[str, Any] = field(default_factory=dict)


class BaseHarness(ABC):
    """Base implementation of the single-consumer harness state machine.

    Subclasses normally implement ``_open``, ``_close``, and ``_run_turn`` and
    optionally override ``_steer``, ``_abort``, ``_checkpoint_data``,
    ``_list_models`` and ``_apply_model``. The base class serializes turns,
    emits normalized lifecycle events, normalizes provider failures, and keeps
    checkpoint metadata consistent.
    """

    info: ProviderInfo

    def __init__(self, *, event_buffer_capacity: int = 1024) -> None:
        if event_buffer_capacity < 1:
            raise ValueError("event_buffer_capacity must be positive")
        self._capacity = event_buffer_capacity
        self._queue: asyncio.Queue[EventEnvelope | object] = asyncio.Queue(maxsize=event_buffer_capacity)
        self._state = HarnessState.NEW
        self._context: HarnessContext | None = None
        self._native_session_id: str | None = None
        self._sequence = 0
        self._pending: deque[ActiveTurn] = deque()
        self._active: ActiveTurn | None = None
        self._supervisor_task: asyncio.Task[None] | None = None
        self._stop_lock = asyncio.Lock()
        self._consumer_active = False
        self._ended = False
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
                f"driver speaks protocol {self.info.protocol_version!r}; "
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
        except (CheckpointError, UnsupportedCapabilityError, ProviderTurnError):
            raise
        except Exception as exc:  # pragma: no cover - defensive normalization
            raise ProviderTurnError(
                f"driver failed to open session: {type(exc).__name__}",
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
                        result = TurnResult(
                            status=TurnStatus.ABORTED,
                            finish_reason="stopped",
                            duration_ms=self._elapsed_ms(active),
                        )
                        await self._emit_terminal(active, result)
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
            await self._emit_payload(
                StateChanged(previous, HarnessState.STOPPED), turn_id=None
            )
        elif self._ended is False:
            # NEW -> STOPPED still gets a visible terminal state event.
            await self._emit_payload(StateChanged(HarnessState.NEW, HarnessState.STOPPED), turn_id=None)
        await self._finish_events()

    async def events(self) -> Any:
        """Yield events until ``stop`` closes the stream.

        Only one iterator may consume the observation channel at a time.
        """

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
                yield item
        finally:
            self._consumer_active = False

    async def turn_events(self, turn_id: str | None = None) -> Any:
        """Yield the next unconsumed turn, from STARTED through its terminal."""

        cursor = self.events()
        selected: str | None = None
        try:
            async for envelope in cursor:
                payload = envelope.payload
                if selected is None:
                    if isinstance(payload, TurnLifecycle) and payload.phase is TurnPhase.STARTED:
                        if turn_id is not None and envelope.turn_id != turn_id:
                            raise ProtocolError(
                                f"turn stream is at {envelope.turn_id!r}, not requested turn {turn_id!r}"
                            )
                        selected = envelope.turn_id
                    else:
                        continue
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

    async def send(
        self, content: HarnessInput, *, mode: DeliveryMode = DeliveryMode.AUTO
    ) -> SendReceipt:
        """Accept input and return immediately with its turn association."""

        if self._stopping or self._state is HarnessState.STOPPED:
            raise StateError("harness is stopping or stopped")
        if mode is DeliveryMode.STEER:
            if not self.info.supports(Capability.STEER):
                raise UnsupportedCapabilityError("driver does not support steering")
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
            await self._emit_payload(
                StateChanged(HarnessState.IDLE, HarnessState.RUNNING), turn_id=None
            )
            self._supervisor_task = asyncio.create_task(
                self._supervise(), name=f"harnessdeck-supervisor-{self.info.name}"
            )
        else:
            self._pending.append(turn)
        return SendReceipt(message_id=turn.message_id, turn_id=turn.turn_id, accepted_mode=accepted_mode)

    async def abort(self, *, mode: AbortMode = AbortMode.GRACEFUL) -> None:
        """Request cancellation of the active turn."""

        if mode is AbortMode.GRACEFUL and not self.info.supports(Capability.GRACEFUL_ABORT):
            raise UnsupportedCapabilityError("driver does not support graceful abort")
        if mode is AbortMode.FORCE and not self.info.supports(Capability.FORCE_ABORT):
            raise UnsupportedCapabilityError("driver does not support forced abort")
        active = self._active
        if self._state is not HarnessState.RUNNING or active is None:
            raise StateError("no active turn to abort")
        await self._abort(active, mode)

    async def pause(self) -> None:
        raise UnsupportedCapabilityError("driver does not support pause/resume")

    async def resume(self) -> None:
        raise UnsupportedCapabilityError("driver does not support pause/resume")

    async def export_checkpoint(self) -> Checkpoint | None:
        """Return the latest checkpoint published during this cycle."""

        return self._latest_checkpoint

    async def list_models(self) -> tuple[ModelOption, ...]:
        if not self.info.supports(Capability.MODEL_DISCOVERY):
            raise UnsupportedCapabilityError("driver does not support model discovery")
        if self._state is HarnessState.STOPPED:
            raise StateError("harness is stopped")
        return await self._list_models()

    async def set_model(self, selection: ModelSelection) -> None:
        if not self.info.supports(Capability.MODEL_SELECTION):
            raise UnsupportedCapabilityError("driver does not support model selection")
        if self._state is HarnessState.STOPPED:
            raise StateError("harness is stopped")
        await self._apply_model(selection)

    # ------------------------------------------------------------------
    # Provider hooks
    # ------------------------------------------------------------------

    @abstractmethod
    async def _open(self, context: HarnessContext) -> str | None:
        """Open the provider session and return its native ID if it has one."""

    async def _close(self) -> None:
        """Close provider resources; must be safe after partial startup."""

        return None

    @abstractmethod
    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        """Execute one turn and return its terminal result."""

    async def _steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        raise UnsupportedCapabilityError("driver does not support steering")

    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None:
        """Default abort signal: set the turn's event; drivers may override."""

        turn.abort_mode = mode
        turn.abort_event.set()

    def _checkpoint_data(self) -> Mapping[str, Any]:
        """Provider-owned extra checkpoint data (must be JSON-safe)."""

        return {}

    async def _list_models(self) -> tuple[ModelOption, ...]:
        raise UnsupportedCapabilityError("driver does not support model discovery")

    async def _apply_model(self, selection: ModelSelection) -> None:
        raise UnsupportedCapabilityError("driver does not support model selection")

    # ------------------------------------------------------------------
    # Helpers for provider hooks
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
            raise ProtocolError("driver attempted to emit an event without an active turn")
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
        except TurnAborted as exc:
            result = TurnResult(
                status=TurnStatus.ABORTED,
                finish_reason=exc.finish_reason,
            )
        except ProviderTurnError as exc:
            result = TurnResult(
                status=TurnStatus.FAILED,
                finish_reason="failed",
                error=TurnError(
                    message=exc.message,
                    code=exc.code,
                    category=exc.category,
                    retryable=exc.retryable,
                    details=dict(exc.details),
                ),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            result = TurnResult(
                status=TurnStatus.FAILED,
                finish_reason="failed",
                error=TurnError(
                    message=f"unexpected driver error: {type(exc).__name__}",
                    code="unexpected_error",
                    category="internal",
                ),
            )
        return self._normalize_result(turn, result)

    def _normalize_result(self, turn: ActiveTurn, result: TurnResult) -> TurnResult:
        updates: dict[str, Any] = {}
        if result.duration_ms is None:
            updates["duration_ms"] = self._elapsed_ms(turn)
        if result.finish_reason is None:
            updates["finish_reason"] = {
                TurnStatus.COMPLETED: "completed",
                TurnStatus.ABORTED: "aborted",
                TurnStatus.FAILED: "failed",
            }[result.status]
        if result.status is TurnStatus.FAILED and result.error is None:
            updates["error"] = TurnError(message="driver reported a failed turn without an error")
        return replace(result, **updates) if updates else result

    async def _emit_terminal(self, turn: ActiveTurn, result: TurnResult) -> None:
        if turn.terminal_emitted:
            raise ProtocolError(f"turn {turn.turn_id!r} already has a terminal event")
        phase = {
            TurnStatus.COMPLETED: TurnPhase.FINISHED,
            TurnStatus.ABORTED: TurnPhase.ABORTED,
            TurnStatus.FAILED: TurnPhase.FAILED,
        }[result.status]
        turn.terminal_emitted = True
        await self._emit_payload(TurnLifecycle(phase, result), turn_id=turn.turn_id)

    async def _emit_payload(self, payload: EventPayload, *, turn_id: str | None) -> None:
        if self._ended:
            raise ProtocolError("cannot emit events after the event stream ended")
        self._sequence += 1
        envelope = EventEnvelope(
            sequence=self._sequence,
            timestamp=time.time(),
            agent_id=self._context.agent_id if self._context is not None else "agent",
            host_session_id=(
                self._context.host_session_id if self._context is not None else "session"
            ),
            provider_session_id=self._native_session_id,
            turn_id=turn_id,
            payload=payload,
        )
        await self._queue.put(envelope)

    async def _publish_checkpoint(self) -> None:
        if not self.info.supports(Capability.CHECKPOINT) or self._context is None:
            return
        if self._native_session_id is None:
            return
        self._checkpoint_sequence += 1
        self._latest_checkpoint = Checkpoint(
            provider=self.info.name,
            provider_version=self.info.version,
            agent_id=self._context.agent_id,
            host_session_id=self._context.host_session_id,
            provider_session_id=self._native_session_id,
            sequence=self._checkpoint_sequence,
            data=dict(self._checkpoint_data()),
        )

    async def _safe_close(self) -> None:
        with suppress(Exception):
            await self._close()

    async def _finish_events(self) -> None:
        if not self._ended:
            self._ended = True
            await self._queue.put(_END)

    @staticmethod
    def _elapsed_ms(turn: ActiveTurn) -> int:
        return max(0, int((time.monotonic() - turn.started_at) * 1000))

    @staticmethod
    def validate_checkpoint(
        context: HarnessContext, info: ProviderInfo
    ) -> Checkpoint | None:
        """Validate policy/provider ownership and return the reusable checkpoint."""

        policy = context.resume_policy
        checkpoint = context.checkpoint
        if policy is ResumePolicy.NEW or checkpoint is None:
            if policy is ResumePolicy.REQUIRE:
                raise CheckpointError("resume_policy=REQUIRE needs a checkpoint")
            return None
        if checkpoint.provider != info.name:
            raise CheckpointError(
                f"checkpoint belongs to provider {checkpoint.provider!r}, not {info.name!r}"
            )
        if checkpoint.agent_id != context.agent_id:
            raise CheckpointError("checkpoint agent_id does not match the current context")
        if checkpoint.host_session_id != context.host_session_id:
            raise CheckpointError("checkpoint host_session_id does not match the current context")
        return checkpoint

    def mark_terminal_from_provider(self, result: TurnResult) -> TurnResult:
        """Normalize a result a provider created outside ``_execute_turn``."""

        if self._active is None:  # pragma: no cover - defensive
            return result
        return self._normalize_result(self._active, result)


# Runtime-checkable against the protocol only after the class is fully defined.
if not isinstance(BaseHarness, type):  # pragma: no cover
    raise RuntimeError("unreachable")
