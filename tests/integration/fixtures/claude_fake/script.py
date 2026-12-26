"""Scripted response branches for the fake Claude client."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from .tool_runner import plain_result, run_tool


class ClaudeScript:
    def __init__(self, client: Any) -> None:
        self._client = client
        self._sdk = client._sdk
        self._state = client._state
        self._model = client._current_model
        self._prompt = client._prompt
        self._lowered = self._prompt.lower()

    async def messages(self) -> AsyncIterator[Any]:
        if "budget" in self._lowered:
            yield self._error_result("error_max_budget_usd", errors=["budget exceeded"])
            return
        if "auth-401" in self._lowered:
            yield self._error_result(
                "error_during_execution",
                errors=["Incorrect API key provided"],
                status=401,
            )
            return
        if "rate-429" in self._lowered:
            yield self._error_result(
                "error_during_execution", errors=["Rate limit reached"], status=429
            )
            return
        if "please-fail" in self._lowered or "fake-fail" in self._lowered:
            yield self._error_result(
                "error_during_execution", errors=["fake provider failure"], status=500
            )
            return
        special = {
            "structured": self._structured,
            "hook": self._hook,
            "thinking": self._thinking,
            "slow": self._slow,
        }
        for keyword, handler in special.items():
            if keyword in self._lowered:
                async for message in handler():
                    yield message
                return
        if "add" in self._lowered or "explode" in self._lowered:
            tool_messages = await run_tool(
                self._client, self._prompt, self._lowered, self._model
            )
            if tool_messages is not None:
                for message in tool_messages:
                    yield message
                return
        async for message in self._plain():
            yield message

    async def _plain(self) -> AsyncIterator[Any]:
        yield self._delta("Hello ")
        yield self._delta("from fake!")
        yield self._sdk["AssistantMessage"](
            content=[self._sdk["TextBlock"]("Hello from fake!")],
            model=self._model,
            session_id=self._client.session_id,
        )
        yield plain_result(self._client, "Hello from fake!", model=self._model)

    async def _structured(self) -> AsyncIterator[Any]:
        text = '{"answer": 42}'
        yield self._delta(text)
        yield self._sdk["AssistantMessage"](
            content=[self._sdk["TextBlock"](text)],
            model=self._model,
            session_id=self._client.session_id,
        )
        yield self._sdk["ResultMessage"](
            subtype="success",
            duration_ms=12,
            duration_api_ms=8,
            is_error=False,
            num_turns=1,
            session_id=self._client.session_id or "",
            stop_reason="end_turn",
            total_cost_usd=0.000123,
            usage={"input_tokens": 5, "output_tokens": 3, "total_tokens": 8},
            result=text,
            structured_output={"answer": 42},
        )

    async def _hook(self) -> AsyncIterator[Any]:
        hooks = getattr(self._client.options, "hooks", None) or {}
        matchers = hooks.get("PreToolUse") or []
        if matchers:
            await matchers[0].hooks[0]({"hook_event_name": "PreToolUse"}, "toolu_hook", None)
        yield self._sdk["AssistantMessage"](
            content=[self._sdk["TextBlock"]("Hello from fake!")],
            model=self._model,
            session_id=self._client.session_id,
        )
        yield plain_result(self._client, "Hello from fake!", model=self._model)

    async def _thinking(self) -> AsyncIterator[Any]:
        yield self._sdk["StreamEvent"](
            uuid="stream-think",
            session_id=self._client.session_id or "",
            event={
                "type": "content_block_delta",
                "delta": {"type": "thinking_delta", "thinking": "thinking hard"},
            },
        )
        yield self._delta("Hello from fake!")
        yield self._sdk["AssistantMessage"](
            content=[
                self._sdk["ThinkingBlock"](thinking="thinking hard", signature="sig"),
                self._sdk["TextBlock"]("Hello from fake!"),
            ],
            model=self._model,
            session_id=self._client.session_id,
        )
        yield plain_result(self._client, "Hello from fake!", model=self._model)

    async def _slow(self) -> AsyncIterator[Any]:
        yield self._delta("working ")
        release_task = asyncio.create_task(self._state.release_slow.wait())
        interrupt_task = asyncio.create_task(self._client._interrupted.wait())
        done, _ = await asyncio.wait(
            {release_task, interrupt_task}, timeout=15, return_when=asyncio.FIRST_COMPLETED
        )
        for task in (release_task, interrupt_task):
            if not task.done():
                task.cancel()
        if self._client._interrupted.is_set():
            yield self._result("interrupted", stop_reason="interrupted")
            return
        if release_task not in done and not self._state.release_slow.is_set():
            yield self._error_result(
                "error_during_execution", errors=["slow prompt timed out"], status=500
            )
            return
        yield self._delta("done")
        yield self._sdk["AssistantMessage"](
            content=[self._sdk["TextBlock"]("working done")],
            model=self._model,
            session_id=self._client.session_id,
        )
        yield plain_result(self._client, "working done", model=self._model)

    def _delta(self, text: str) -> Any:
        return self._sdk["StreamEvent"](
            uuid="stream",
            session_id=self._client.session_id or "",
            event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}},
        )

    def _result(self, text: str, *, stop_reason: str | None = "end_turn") -> Any:
        return self._sdk["ResultMessage"](
            subtype="success",
            duration_ms=12,
            duration_api_ms=8,
            is_error=False,
            num_turns=1,
            session_id=self._client.session_id or "",
            stop_reason=stop_reason,
            total_cost_usd=0.000123,
            usage={"input_tokens": 5, "output_tokens": 3, "total_tokens": 8},
            result=text,
            model_usage={self._model: {"inputTokens": 5, "outputTokens": 3}},
        )

    def _error_result(
        self, subtype: str, *, errors: list[str], status: int | None = None
    ) -> Any:
        return self._sdk["ResultMessage"](
            subtype=subtype,
            duration_ms=5,
            duration_api_ms=3,
            is_error=True,
            num_turns=1,
            session_id=self._client.session_id or "",
            total_cost_usd=0.0,
            usage={"input_tokens": 1, "output_tokens": 0},
            result=None,
            errors=errors,
            api_error_status=status,
        )


__all__ = ["ClaudeScript"]
