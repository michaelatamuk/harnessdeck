"""Deterministic in-memory harness implementation."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.enums.lifecycle.turn_status import TurnStatus
from ...core.enums.operations.abort_mode import AbortMode
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.harness.turn_aborted import TurnAborted
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.events.lifecycle.lifecycle_phase import LifecyclePhase
from ...core.events.telemetry.usage_event import UsageEvent
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.harness_input import HarnessInput
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from ...core.models.tools.host_tool import HostTool
from ...core.models.turn.turn_result import TurnResult
from ...core.models.turn.usage import Usage
from ...runtime.supervision.active_turn import ActiveTurn
from ...runtime.supervision.base_harness import BaseHarness
from ...runtime.supervision.emitter import Emit
from .metadata import MOCK_HARNESS_INFO
from .session_state import MockSessionState

if TYPE_CHECKING:
    from .adapter import MockAdapter


class MockHarness(BaseHarness):
    """In-memory implementation of the public Harness contract."""

    info = MOCK_HARNESS_INFO

    def __init__(
        self,
        *,
        adapter: MockAdapter,
        event_buffer_capacity: int = 1024,
        chunk_delay: float = 0.001,
    ) -> None:
        super().__init__(event_buffer_capacity=event_buffer_capacity)
        self._adapter = adapter
        self._chunk_delay = chunk_delay
        self._session: MockSessionState | None = None
        self._tools: dict[str, HostTool] = {}
        self._model = "mock-fast"
        self._effort: str | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def _open(self, context: HarnessContext) -> str:
        self._tools = {tool.name: tool for tool in context.tools}
        checkpoint = self.validate_checkpoint(context, self.info)
        if checkpoint is not None:
            session_id = checkpoint.native_session_id
            existing = self._adapter._sessions.get(session_id) if session_id else None
            if existing is not None:
                self._use_session(existing)
                return existing.session_id
            if context.resume_policy is ResumePolicy.REQUIRE:
                raise CheckpointError(
                    f"mock session {session_id!r} from checkpoint is not available"
                )

        session_id = f"mock-{uuid.uuid4().hex[:12]}"
        state = MockSessionState(session_id=session_id)
        self._adapter._sessions[session_id] = state
        self._use_session(state)
        return session_id

    def _use_session(self, state: MockSessionState) -> None:
        self._session = state
        self._model = state.model
        self._effort = state.effort

    async def _close(self) -> None:
        self._session = None
        self._tools = {}

    def _checkpoint_data(self) -> Mapping[str, Any]:
        session = self._session
        return {
            "history_length": len(session.history) if session is not None else 0,
            "model": self._model,
        }

    async def _delete_session(self) -> None:
        session = self._require_session()
        self._adapter._sessions.pop(session.session_id, None)
        fresh = MockSessionState(session_id=f"mock-{uuid.uuid4().hex[:12]}")
        self._adapter._sessions[fresh.session_id] = fresh
        self._use_session(fresh)
        self._native_session_id = fresh.session_id
        self._model = "mock-fast"
        self._effort = None

    # ------------------------------------------------------------------
    # Turns
    # ------------------------------------------------------------------

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        if self._session is None:  # pragma: no cover - guarded by BaseHarness
            raise HarnessTurnError("mock session is not open", code="not_started")

        text = turn.content.text().strip()
        if text.startswith("fail"):
            detail = text[len("fail") :].strip() or "requested failure"
            raise HarnessTurnError(
                f"mock failure: {detail}",
                code="mock_failure",
                category="harness",
                retryable=True,
            )
        if text.startswith("slow"):
            return await self._run_slow(turn, text)
        if text.startswith("tool:"):
            return await self._run_tool(turn, text)
        if text.startswith("ask:"):
            return await self._run_ask(turn, text)
        return await self._run_text(turn, text)

    async def _run_ask(self, turn: ActiveTurn, text: str) -> TurnResult:
        session = self._require_session()
        question = text[len("ask:") :].strip()
        if not question:
            raise HarnessTurnError("ask syntax is: ask:<question>", code="bad_request")
        response = await self.request_user_input(prompt=question)
        if response.text is not None:
            answer = response.text
        elif response.answers:
            answer = json.dumps(dict(response.answers), sort_keys=True, ensure_ascii=False)
        else:
            answer = ""
        final = f"User answered: {answer}"
        session.history.extend(
            [
                {"role": "user", "content": text},
                {"role": "assistant", "content": final},
            ]
        )
        return await self._complete_text(turn, text, final)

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
            raise HarnessTurnError(
                "slow syntax is: slow <delay_seconds> <chunk_count>", code="bad_request"
            ) from exc
        if delay < 0 or not (0 < count <= 10_000):
            raise HarnessTurnError(
                "slow requires delay >= 0 and 1 <= count <= 10000", code="bad_request"
            )

        final = "Slow done."
        for index in range(count):
            await self._sleep_or_abort(turn, delay)
            await self.emit_text(f"tick-{index} ")
        steers = [str(value) for value in turn.adapter_state.get("steers", [])]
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
            raise HarnessTurnError("tool syntax is: tool:<name> <json-arguments>", code="bad_request")
        try:
            arguments = json.loads(raw_arguments) if raw_arguments.strip() else {}
        except json.JSONDecodeError as exc:
            raise HarnessTurnError(f"invalid tool arguments JSON: {exc.msg}", code="bad_request") from exc
        if not isinstance(arguments, dict):
            raise HarnessTurnError("tool arguments must be a JSON object", code="bad_request")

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

        host_tool = self._tools.get(name)
        if not approved:
            error = f"approval denied: {denied_reason}"
            await self.emit_tool(call_id, name, LifecyclePhase.FAILED, error=error)
            final = f"Tool denied: {name} ({error})"
        elif host_tool is not None:
            call_arguments = {key: value for key, value in arguments.items() if key != "approval"}
            try:
                result = await host_tool.invoke(call_arguments)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                error = self._bounded_error(exc)
                await self.emit_tool(call_id, name, LifecyclePhase.FAILED, error=error)
                final = f"Tool {name} failed: {error}"
            else:
                await self.emit_tool(call_id, name, LifecyclePhase.COMPLETED, result=result)
                final = f"Tool {name} completed: {json.dumps(result, sort_keys=True, default=str)}"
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
            metadata={"harness": "mock", "model": self._model, "effort": self._effort},
        )

    async def _steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        steers = turn.adapter_state.setdefault("steers", [])
        steers.append(content.text())

    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None:
        turn.abort_mode = mode
        turn.abort_event.set()

    async def _sleep_or_abort(self, turn: ActiveTurn, delay: float) -> None:
        await self.wait_until_resumed(turn)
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

    @staticmethod
    def _bounded_error(exc: BaseException, limit: int = 500) -> str:
        compact = " ".join(str(exc).split()) or type(exc).__name__
        return compact if len(compact) <= limit else compact[: limit - 3] + "..."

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
            raise HarnessTurnError("mock session is not open", code="not_started")
        return self._session
