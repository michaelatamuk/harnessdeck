"""One HarnessDeck turn executed over openJiuwen, including interaction resumes."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.harness.turn_aborted import TurnAborted
from ....core.interactions.approvals.approval_response import ApprovalResponse
from ....core.interactions.user_inputs.user_input_response import UserInputResponse
from ....core.models.turn.turn_result import TurnResult
from ....runtime.supervision.active_turn import ActiveTurn
from ....runtime.supervision.emitter import Emit
from ..structured_output import OpenJiuwenStructuredOutputCapture
from ..support.constants import MAX_INTERACTION_ROUNDS, STRUCTURED_OUTPUT_REMINDER
from ..support.serialization import safe_error_message
from .error_classifier import classify_openjiuwen_error
from .interaction_request import OpenJiuwenInteractionRequest
from .turn_mapper import OpenJiuwenTurnMapper
from .turn_state import OpenJiuwenTurnState

ApproveCallback = Callable[..., Awaitable[ApprovalResponse]]
UserInputCallback = Callable[..., Awaitable[UserInputResponse]]


class OpenJiuwenTurnRunner:
    """Drive openJiuwen stream rounds and keep one HarnessDeck turn alive for resumes."""

    def __init__(
        self,
        *,
        sdk: dict[str, Any],
        agent: Any,
        session_id: str,
        steering_queue: asyncio.Queue[str],
        checkpointer: Any,
        model_name: str,
        effort: str | None = None,
        approve: ApproveCallback,
        ask_user: UserInputCallback,
        structured_capture: OpenJiuwenStructuredOutputCapture | None = None,
        harness_name: str = "openjiuwen",
    ) -> None:
        self._sdk = sdk
        self._harness_name = harness_name
        self._agent = agent
        self._session_id = session_id
        self._steering_queue = steering_queue
        self._checkpointer = checkpointer
        self._model_name = model_name
        self._effort = effort
        self._approve = approve
        self._ask_user = ask_user
        self._structured_capture = structured_capture

    async def run(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        """Run the first stream round and resume until a terminal answer is reached."""

        state = OpenJiuwenTurnState()
        mapper = OpenJiuwenTurnMapper(
            model_name=self._model_name,
            effort=self._effort,
            harness_name=self._harness_name,
        )
        if self._structured_capture is not None:
            self._structured_capture.reset()
        inputs = self._inputs(self._turn_query(turn.content.text()))
        for round_index in range(MAX_INTERACTION_ROUNDS):
            await self._run_stream_round(inputs, turn, mapper, state, emit)
            if not state.interactions:
                self._clear_steering()
                capture = self._structured_capture
                return await mapper.finalize(
                    state,
                    emit,
                    structured_output=capture.captured if capture is not None else None,
                    structured_required=capture is not None,
                )
            if round_index == MAX_INTERACTION_ROUNDS - 1:
                self._clear_steering()
                raise HarnessTurnError(
                    "openjiuwen requested too many interaction rounds for one turn",
                    code="openjiuwen_interaction_limit",
                    category="interaction",
                )
            try:
                interactive_input = await self._answer_interactions(state.interactions)
            except Exception:
                self._clear_steering()
                await self._clear_paused_session_state()
                raise
            state.reset_round()
            inputs = self._inputs(interactive_input)
        raise HarnessTurnError(  # pragma: no cover - loop always returns or raises
            "openjiuwen turn ended without a result",
            code="openjiuwen_runtime_error",
        )

    def _inputs(self, query: Any) -> dict[str, Any]:
        return {
            "query": query,
            "conversation_id": self._session_id,
            "_steering_queue": self._steering_queue,
        }

    def _turn_query(self, text: str) -> str:
        if self._structured_capture is None:
            return text
        return f"{text}\n\n{STRUCTURED_OUTPUT_REMINDER}"

    async def _run_stream_round(
        self,
        inputs: dict[str, Any],
        turn: ActiveTurn,
        mapper: OpenJiuwenTurnMapper,
        state: OpenJiuwenTurnState,
        emit: Emit,
    ) -> None:
        sdk = self._sdk
        agent = self._agent
        session_id = self._session_id
        checkpointer = self._checkpointer

        async def _consume() -> None:
            # Runner.run_agent_streaming creates a default-checkpointer session.
            # Creating the session here keeps the openJiuwen agent loop intact
            # while injecting the durable SQLite checkpointer for this session.
            session = sdk["create_agent_session"](
                session_id=session_id,
                card=agent.card,
                checkpointer=checkpointer,
            )
            await session.pre_run(inputs=inputs)
            stream = agent.stream(inputs, session=session)
            try:
                async for chunk in stream:
                    await mapper.handle_chunk(chunk, state, emit)
            finally:
                with suppress(Exception):
                    await stream.aclose()
                with suppress(Exception):
                    await session.post_run()

        task: asyncio.Task[None] = asyncio.create_task(_consume())
        abort_waiter: asyncio.Task[bool] = asyncio.create_task(turn.abort_event.wait())
        try:
            done, _ = await asyncio.wait(
                {task, abort_waiter}, return_when=asyncio.FIRST_COMPLETED
            )
            if task in done:
                task.result()
            else:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise TurnAborted("aborted")
        except (TurnAborted, HarnessTurnError, asyncio.CancelledError):
            raise
        except Exception as exc:
            message = safe_error_message(exc)
            code, category, retryable = classify_openjiuwen_error(message)
            if code == "openjiuwen_turn_error":
                code = "openjiuwen_runtime_error"
            raise HarnessTurnError(
                message,
                code=code,
                category=category,
                retryable=retryable,
                details={"exception_type": type(exc).__name__},
            ) from None
        finally:
            if not abort_waiter.done():
                abort_waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await abort_waiter

    async def _clear_paused_session_state(self) -> None:
        """Drop an unanswered SDK interruption so later turns do not resume it."""

        sdk = self._sdk
        session: Any = None
        try:
            session = sdk["create_agent_session"](
                session_id=self._session_id,
                card=self._agent.card,
                checkpointer=self._checkpointer,
            )
            await session.pre_run(inputs=None)
            session.update_state({sdk["INTERRUPTION_KEY"]: None})
            commit = getattr(session, "commit", None)
            if callable(commit):
                await commit()
            else:  # pragma: no cover - older SDK snapshot
                await session.post_run()
        except Exception:  # pragma: no cover - cleanup must not hide the turn error
            return
        finally:
            if session is not None:
                with suppress(Exception):
                    await session.close_stream()

    async def _answer_interactions(
        self, requests: list[OpenJiuwenInteractionRequest]
    ) -> Any:
        interactive_input = self._sdk["InteractiveInput"]()
        for request in requests:
            if request.is_ask_user:
                user_response = await self._ask_user(
                    prompt=request.message or "openjiuwen requested user input",
                    questions=request.questions,
                    metadata={
                        "interrupt_id": request.interrupt_id,
                        "tool_call_id": request.tool_call_id,
                        "tool_name": request.tool_name,
                    },
                )
                interactive_input.answer(
                    request.interrupt_id, self._user_input_answer(request, user_response)
                )
            elif request.is_approval:
                arguments = (
                    dict(request.tool_args)
                    if isinstance(request.tool_args, Mapping)
                    else {"value": request.tool_args}
                )
                approval_response = await self._approve(
                    tool_call_id=request.tool_call_id or request.interrupt_id,
                    tool_name=request.tool_name or "tool",
                    arguments=arguments,
                    reason=request.message or "openjiuwen requested approval",
                )
                answer = self._sdk["interrupt_answer"](
                    request.kind,
                    approved=approval_response.approved,
                    feedback=approval_response.reason or "",
                )
                interactive_input.answer(request.interrupt_id, answer)
            else:
                raise HarnessTurnError(
                    f"openjiuwen requested an unsupported interaction kind: {request.kind or 'unknown'}",
                    code="openjiuwen_interaction_unsupported",
                    category="interaction",
                )
        return interactive_input

    @staticmethod
    def _user_input_answer(
        request: OpenJiuwenInteractionRequest, response: UserInputResponse
    ) -> dict[str, Any]:
        if request.questions:
            answers: dict[str, str] = {}
            for question in request.questions:
                text = str(question.get("question", ""))
                if text in response.answers:
                    answers[text] = response.answers[text]
                elif response.text is not None:
                    answers[text] = response.text
            return {"answers": answers}
        if response.answers:
            return {"answers": dict(response.answers)}
        return {"answer": response.text or ""}

    def _clear_steering(self) -> None:
        while True:
            try:
                self._steering_queue.get_nowait()
            except asyncio.QueueEmpty:
                return


__all__ = ["OpenJiuwenTurnRunner"]
