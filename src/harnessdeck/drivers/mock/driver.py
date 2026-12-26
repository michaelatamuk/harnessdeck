"""Mock driver.

It is deliberately deterministic and dependency-free. It exercises every
contract feature the scaffold currently supports: streaming, follow-up turns,
steering, graceful abort, tool events, approval interactions, checkpoints,
and model selection.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ...core.enums import (
    AbortMode,
    Capability,
    HostCapability,
    ResumePolicy,
    TurnStatus,
)
from ...core.errors import (
    CheckpointError,
    ConfigurationError,
    ProviderTurnError,
    TurnAborted,
)
from ...core.events import (
    LifecyclePhase,
    UsageEvent,
)
from ...core.models import (
    HarnessContext,
    HarnessInput,
    ModelOption,
    ModelSelection,
    ProviderInfo,
    TurnResult,
    Usage,
)
from ...runtime.base import ActiveTurn, BaseHarness, Emit


@dataclass(slots=True)
class MockSessionState:
    """State that survives across harness cycles through the provider store."""

    session_id: str
    memory: str | None = None
    model: str = "mock-fast"
    effort: str | None = None
    history: list[dict[str, str]] = field(default_factory=list)


class MockProvider:
    """Factory for deterministic mock harnesses sharing one session store."""

    info = ProviderInfo(
        name="mock",
        version="0.1.0",
        description="Deterministic in-memory harness for tests, demos, and contract checks.",
        capabilities=frozenset(
            {
                Capability.STEER,
                Capability.GRACEFUL_ABORT,
                Capability.FORCE_ABORT,
                Capability.CHECKPOINT,
                Capability.PERSISTENT_SESSION,
                Capability.HOST_TOOLS,
                Capability.MODEL_SELECTION,
                Capability.MODEL_DISCOVERY,
            }
        ),
        optional_host_capabilities=frozenset({HostCapability.TOOL_APPROVAL}),
    )

    def __init__(self) -> None:
        self._sessions: dict[str, MockSessionState] = {}

    def create(self, config: Mapping[str, Any] | None = None) -> MockHarness:
        values = dict(config or {})
        unknown = sorted(set(values) - {"event_buffer_capacity", "chunk_delay"})
        if unknown:
            raise ConfigurationError(f"unknown mock driver config keys: {', '.join(unknown)}")
        capacity = values.get("event_buffer_capacity", 1024)
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ConfigurationError("event_buffer_capacity must be a positive integer")
        delay = values.get("chunk_delay", 0.001)
        if isinstance(delay, bool) or not isinstance(delay, (int, float)) or delay < 0:
            raise ConfigurationError("chunk_delay must be a non-negative number")
        return MockHarness(
            provider=self,
            event_buffer_capacity=capacity,
            chunk_delay=float(delay),
        )


class MockHarness(BaseHarness):
    """In-memory implementation of the public Harness contract."""

    info = MockProvider.info

    def __init__(
        self,
        *,
        provider: MockProvider,
        event_buffer_capacity: int = 1024,
        chunk_delay: float = 0.001,
    ) -> None:
        super().__init__(event_buffer_capacity=event_buffer_capacity)
        self._provider = provider
        self._chunk_delay = chunk_delay
        self._session: MockSessionState | None = None
        self._model = "mock-fast"
        self._effort: str | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def _open(self, context: HarnessContext) -> str:
        checkpoint = self.validate_checkpoint(context, self.info)
        if checkpoint is not None:
            session_id = checkpoint.provider_session_id
            existing = self._provider._sessions.get(session_id) if session_id else None
            if existing is not None:
                self._use_session(existing)
                return existing.session_id
            if context.resume_policy is ResumePolicy.REQUIRE:
                raise CheckpointError(
                    f"mock session {session_id!r} from checkpoint is not available"
                )

        session_id = f"mock-{uuid.uuid4().hex[:12]}"
        state = MockSessionState(session_id=session_id)
        self._provider._sessions[session_id] = state
        self._use_session(state)
        return session_id

    def _use_session(self, state: MockSessionState) -> None:
        self._session = state
        self._model = state.model
        self._effort = state.effort

    async def _close(self) -> None:
        self._session = None

    def _checkpoint_data(self) -> Mapping[str, Any]:
        session = self._session
        return {
            "history_length": len(session.history) if session is not None else 0,
            "model": self._model,
        }

    # ------------------------------------------------------------------
    # Turns
    # ------------------------------------------------------------------

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        if self._session is None:  # pragma: no cover - guarded by BaseHarness
            raise ProviderTurnError("mock session is not open", code="not_started")

        text = turn.content.text().strip()
        if text.startswith("fail"):
            detail = text[len("fail") :].strip() or "requested failure"
            raise ProviderTurnError(
                f"mock failure: {detail}",
                code="mock_failure",
                category="provider",
                retryable=True,
            )
        if text.startswith("slow"):
            return await self._run_slow(turn, text)
        if text.startswith("tool:"):
            return await self._run_tool(turn, text)
        return await self._run_text(turn, text)

    async def _run_text(self, turn: ActiveTurn, text: str) -> TurnResult:
        session = self._require_session()
        lowered = text.lower()
        if lowered.startswith("remember "):
            value = text[len("remember ") :].strip()
            session.memory = value
            response = f"Stored: {value}"
        elif lowered == "recall":
            response = f"Memory: {session.memory}" if session.memory else "Memory: <empty>"
        else:
            response = f"Echo: {text}"
        session.history.extend(
            [
                {"role": "user", "content": text},
                {"role": "assistant", "content": response},
            ]
        )
        return await self._complete_text(turn, text, response)

    async def _run_slow(self, turn: ActiveTurn, text: str) -> TurnResult:
        session = self._require_session()
        parts = text.split()
        try:
            delay = float(parts[1]) if len(parts) > 1 else 0.02
            count = int(parts[2]) if len(parts) > 2 else 20
        except ValueError as exc:
            raise ProviderTurnError(
                "slow syntax is: slow <delay_seconds> <chunk_count>", code="bad_request"
            ) from exc
        if delay < 0 or not (0 < count <= 10_000):
            raise ProviderTurnError(
                "slow requires delay >= 0 and 1 <= count <= 10000", code="bad_request"
            )

        final = "Slow done."
        for index in range(count):
            await self._sleep_or_abort(turn, delay)
            await self.emit_text(f"tick-{index} ")
        steers = [str(value) for value in turn.provider_state.get("steers", [])]
        if steers:
            final += " Steered: " + " | ".join(steers)
        await self.emit_text(final)

        session.history.extend(
            [
                {"role": "user", "content": text},
                {"role": "assistant", "content": final},
            ]
        )
        return await self._complete_text(turn, text, final, already_emitted_deltas=True)

    async def _run_tool(self, turn: ActiveTurn, text: str) -> TurnResult:
        session = self._require_session()
        remainder = text[len("tool:") :].strip()
        name, _, raw_arguments = remainder.partition(" ")
        if not name:
            raise ProviderTurnError("tool syntax is: tool:<name> <json-arguments>", code="bad_request")
        try:
            arguments = json.loads(raw_arguments) if raw_arguments.strip() else {}
        except json.JSONDecodeError as exc:
            raise ProviderTurnError(f"invalid tool arguments JSON: {exc.msg}", code="bad_request") from exc
        if not isinstance(arguments, dict):
            raise ProviderTurnError("tool arguments must be a JSON object", code="bad_request")

        call_id = f"call-{uuid.uuid4().hex[:8]}"
        await self.emit_tool(call_id, name, LifecyclePhase.STARTED, arguments=arguments)

        approved = True
        denied_reason: str | None = None
        if arguments.get("approval") is True:
            response = await self.request_approval(
                tool_call_id=call_id,
                tool_name=name,
                arguments=arguments,
                reason="mock tool requires approval",
            )
            approved = response.approved
            denied_reason = response.reason or "approval denied"

        if not approved:
            error = f"approval denied: {denied_reason}"
            await self.emit_tool(call_id, name, LifecyclePhase.FAILED, error=error)
            final = f"Tool denied: {name} ({error})"
        else:
            result = {"echo": arguments, "approved": approved}
            await self.emit_tool(call_id, name, LifecyclePhase.COMPLETED, result=result)
            final = f"Tool {name} completed: " + json.dumps(result, sort_keys=True)

        session.history.extend(
            [
                {"role": "user", "content": text},
                {"role": "assistant", "content": final},
            ]
        )
        return await self._complete_text(turn, text, final)

    async def _complete_text(
        self,
        turn: ActiveTurn,
        prompt: str,
        response: str,
        *,
        already_emitted_deltas: bool = False,
    ) -> TurnResult:
        if not already_emitted_deltas:
            for chunk in self._chunks(response):
                await self._sleep_or_abort(turn, self._chunk_delay)
                await self.emit_text(chunk)
        await self.emit_text(response, final=True)
        usage = Usage(
            input_tokens=max(1, len(prompt.split())),
            output_tokens=max(1, len(response.split())),
        )
        await self._emit_active(UsageEvent(usage))
        return TurnResult(
            status=TurnStatus.COMPLETED,
            final_text=response,
            structured_output=None,
            usage=usage,
            finish_reason="end_turn",
            metadata={"driver": "mock", "model": self._model, "effort": self._effort},
        )

    async def _steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        steers = turn.provider_state.setdefault("steers", [])
        steers.append(content.text())

    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None:
        turn.abort_mode = mode
        turn.abort_event.set()

    async def _sleep_or_abort(self, turn: ActiveTurn, delay: float) -> None:
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        if delay <= 0:
            await asyncio.sleep(0)
            if turn.abort_event.is_set():
                raise TurnAborted("aborted")
            return
        try:
            await asyncio.wait_for(turn.abort_event.wait(), timeout=delay)
        except TimeoutError:
            return
        raise TurnAborted("aborted")

    @staticmethod
    def _chunks(text: str, size: int = 6) -> list[str]:
        return [text[index : index + size] for index in range(0, len(text), size)] or [""]

    # ------------------------------------------------------------------
    # Models
    # ------------------------------------------------------------------

    async def _list_models(self) -> tuple[ModelOption, ...]:
        return (
            ModelOption(id="mock-fast", display_name="Mock Fast", efforts=("low", "medium")),
            ModelOption(id="mock-smart", display_name="Mock Smart", efforts=("low", "high")),
        )

    async def _apply_model(self, selection: ModelSelection) -> None:
        options = {option.id: option for option in await self._list_models()}
        model = selection.model or self._model
        if model not in options:
            raise ConfigurationError(f"unknown mock model {model!r}")
        effort = selection.effort if selection.effort is not None else self._effort
        if effort is not None and effort not in options[model].efforts:
            allowed = ", ".join(options[model].efforts)
            raise ConfigurationError(f"model {model!r} supports effort: {allowed}")
        self._model = model
        self._effort = effort
        session = self._require_session()
        session.model = model
        session.effort = effort

    def _require_session(self) -> MockSessionState:
        if self._session is None:
            raise ProviderTurnError("mock session is not open", code="not_started")
        return self._session


__all__ = ["MockHarness", "MockProvider", "MockSessionState"]
