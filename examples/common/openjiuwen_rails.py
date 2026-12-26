"""Native openJiuwen rails and request models for the runnable examples.

This module imports the openJiuwen SDK at module import time and is loaded
lazily only by the openJiuwen branches of the examples. Keeping the request and
rail classes at module level makes their interrupt state picklable for
openJiuwen's checkpoint store.
"""

from __future__ import annotations

from typing import Any

from openjiuwen.core.foundation.llm import ToolMessage
from openjiuwen.core.runner.callback import AbortError
from openjiuwen.core.single_agent.interrupt import InterruptRequest, ToolInterruptException
from openjiuwen.core.single_agent.rail.base import AgentRail
from pydantic import Field


class AskUserRequest(InterruptRequest):
    """Native ask-user interrupt request with structured questions."""

    questions: list[dict[str, Any]] = Field(default_factory=list)


class PermissionInterruptRail(AgentRail):
    """Raise a native permission interrupt before every tool call."""

    priority = 90

    def __init__(
        self,
        *,
        owner: str = "harnessdeck.examples.permission",
        message: str = "Approve native openJiuwen tool call?",
    ) -> None:
        self._owner = owner
        self._message = message

    async def before_tool_call(self, ctx: Any) -> None:
        call = getattr(ctx.inputs, "tool_call", None)
        if call is None:
            return
        answer = ctx.extra.get("_resume_interrupt_answers", {}).get(call.id, {}).get(self._owner)
        if answer is None:
            request = InterruptRequest(
                message=self._message,
                interrupt_kind="permission",
                interrupt_owner=self._owner,
            )
            raise AbortError(
                reason="permission interrupt",
                cause=ToolInterruptException(request=request, tool_call=call),
                is_error=False,
            )
        if not answer.value.get("approved", False):
            feedback = str(answer.value.get("feedback") or "denied by host")
            ctx.extra.setdefault("_skip_tool_calls", {})[call.id] = True
            ctx.inputs.tool_result = feedback
            ctx.inputs.tool_msg = ToolMessage(content=feedback, tool_call_id=call.id)


class AskUserInterruptRail(AgentRail):
    """Pause one native tool call to ask the host user a question."""

    priority = 90

    def __init__(
        self,
        *,
        tool_name: str = "record_color",
        question: str = "What is your favorite color?",
        owner: str = "harnessdeck.examples.ask_user",
    ) -> None:
        self._tool_name = tool_name
        self._question = question
        self._owner = owner

    async def before_tool_call(self, ctx: Any) -> None:
        inputs = ctx.inputs
        if str(getattr(inputs, "tool_name", "")) != self._tool_name:
            return
        call = getattr(inputs, "tool_call", None)
        if call is None:
            return
        answer = ctx.extra.get("_resume_interrupt_answers", {}).get(call.id, {}).get(self._owner)
        if answer is None:
            request = AskUserRequest(
                message=self._question,
                interrupt_kind="ask_user",
                interrupt_owner=self._owner,
                questions=[{"header": "Input", "question": self._question, "options": []}],
            )
            raise AbortError(
                reason="ask_user interrupt",
                cause=ToolInterruptException(request=request, tool_call=call),
                is_error=False,
            )


__all__ = ["AskUserInterruptRail", "AskUserRequest", "PermissionInterruptRail"]
