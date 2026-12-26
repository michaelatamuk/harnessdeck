"""Scripted turn execution for the fake DeepSeek Harness runtime."""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .wire import FakeRpcError

if TYPE_CHECKING:
    from .server import FakeDeepSeekServer

_REQUEST_TIMEOUT_S = 20.0
_SLOW_TIMEOUT_S = 20.0
_CODEWORD = re.compile(r"codeword\s+(?:exactly\s*:?\s*)?([A-Z0-9][A-Z0-9-]*)")
_ADD = re.compile(r"add\s+(-?\d+)\s+and\s+(-?\d+)")
_USAGE = (5, 3, 8)


class TurnScript:
    """Emit session events, notifications, and server requests for one turn."""

    def __init__(
        self,
        server: FakeDeepSeekServer,
        session_id: str,
        message_id: str,
        prompt: str,
        content_blocks: list[dict[str, Any]],
    ) -> None:
        self.server = server
        self.session_id = session_id
        self.message_id = message_id
        self.prompt = prompt
        self.content_blocks = content_blocks
        self.lower = prompt.lower()
        self.turn_number = 0
        self._finished = False

    async def run(self) -> None:
        try:
            await self._dispatch()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not self._finished:
                await self._finish_error(
                    f"fake deepseek script error: {type(exc).__name__}: {exc}"
                )

    async def _dispatch(self) -> None:
        await self._emit(
            "agent/inbox/spliced",
            {"inserted": [{"id": self.message_id, "role": "user"}]},
        )
        await self.server.notify_status(self.session_id, "running")
        await self._begin_turn()
        lower = self.lower
        if "slow" in lower:
            await self._slow()
        elif "please-fail" in lower or "fake-fail" in lower:
            await self._finish_error("fake provider failure", failure_code="fake_500")
        elif "auth-401" in lower:
            await self._finish_error("Unauthorized: Incorrect API key provided", failure_code="auth")
        elif "rate-429" in lower:
            await self._finish_error("Rate limit reached (429)", failure_code="rate_limit")
        elif "max tokens" in lower:
            await self._max_tokens()
        elif "ask the user" in lower or "user-input" in lower:
            await self._user_question()
        elif "needs approval" in lower:
            await self._approval()
        elif "subagent" in lower:
            await self._subagent()
        elif "unknown event" in lower:
            await self._unknown_events()
        elif "tool fail" in lower:
            await self._tool_failure()
        elif "tool add" in lower:
            await self._tool_call()
        elif "think" in lower:
            await self._thinking()
        elif "codeword" in lower and "remember" not in lower:
            await self._recall_codeword()
        else:
            await self._plain("Hello from fake!")

    # ------------------------------------------------------------------
    # Scripts
    # ------------------------------------------------------------------

    async def _begin_turn(self) -> None:
        session = self._session
        self.turn_number = int(session.get("turns", 0)) + 1
        session["turns"] = self.turn_number
        prompts = session.setdefault("prompts", [])
        if isinstance(prompts, list):
            prompts.append(self.prompt)
        await self._emit("turn/start", {"turn": self.turn_number})
        await self._emit("step/start", {"turn": self.turn_number, "step": 1})

    async def _plain(self, text: str, *, usage: tuple[int, int, int] = _USAGE) -> None:
        await self._assistant(text, usage=usage)
        await self._complete()

    async def _thinking(self) -> None:
        await self._assistant(
            "Hello from fake!",
            reasoning="thinking hard about the request",
            usage=_USAGE,
        )
        await self._complete()

    async def _max_tokens(self) -> None:
        await self._assistant("partial answer", usage=_USAGE)
        await self._finish_turn(
            {"kind": "max-tokens", "error": {"message": "output limit reached"}}
        )

    async def _recall_codeword(self) -> None:
        session = self._session
        prompts = session.get("prompts")
        found: str | None = None
        if isinstance(prompts, list):
            for item in prompts[:-1]:
                if not isinstance(item, str):
                    continue
                match = _CODEWORD.search(item)
                if match is not None:
                    found = match.group(1)
        await self._plain(found if found is not None else "unknown")

    async def _slow(self) -> None:
        await self._assistant("working ", usage=_USAGE)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _SLOW_TIMEOUT_S
        while loop.time() < deadline:
            await asyncio.sleep(0.05)
        await self._finish_error("slow prompt timed out")

    async def _tool_call(self) -> None:
        match = _ADD.search(self.lower)
        a = int(match.group(1)) if match else 4
        b = int(match.group(2)) if match else 5
        call_id = f"call_{uuid.uuid4().hex[:10]}"
        await self._assistant(
            "",
            tool_calls=[
                {
                    "type": "tool-call",
                    "id": call_id,
                    "name": "add",
                    "arguments": {"a": a, "b": b},
                }
            ],
        )
        await self._emit(
            "tool/call",
            {"callId": call_id, "name": "add", "arguments": {"a": a, "b": b}},
        )
        await self._emit(
            "tool/result",
            {
                "callId": call_id,
                "message": {
                    "role": "tool",
                    "source": {"kind": "tool", "callId": call_id},
                    "toolCallId": call_id,
                    "content": [{"type": "text", "text": str(a + b)}],
                    "isError": False,
                },
            },
        )
        await self._plain(f"The result is {a + b}.")

    async def _tool_failure(self) -> None:
        call_id = f"call_{uuid.uuid4().hex[:10]}"
        await self._emit(
            "tool/call",
            {"callId": call_id, "name": "explode", "arguments": {"code": "broken"}},
        )
        await self._emit(
            "tool/result",
            {
                "callId": call_id,
                "error": {"message": "tool exploded"},
                "message": {
                    "role": "tool",
                    "source": {"kind": "tool", "callId": call_id},
                    "toolCallId": call_id,
                    "content": [{"type": "text", "text": "tool exploded"}],
                    "isError": True,
                },
            },
        )
        await self._plain("The tool failed.")

    async def _approval(self) -> None:
        call_id = f"call_{uuid.uuid4().hex[:10]}"
        arguments = {"target": "staging"}
        await self._emit(
            "tool/call", {"callId": call_id, "name": "deploy", "arguments": arguments}
        )
        outcome = "rejected"
        if self.server.approval_requests:
            try:
                response = await asyncio.wait_for(
                    self.server.wire.request(
                        "approval/request",
                        {
                            "sessionId": self.session_id,
                            "toolName": "deploy",
                            "callId": call_id,
                            "reason": "deploy needs human approval",
                        },
                    ),
                    timeout=_REQUEST_TIMEOUT_S,
                )
            except (FakeRpcError, TimeoutError):
                response = None
            if isinstance(response, Mapping) and response.get("outcome") in {
                "allowed-once",
                "rejected",
                "cancelled",
            }:
                outcome = str(response["outcome"])
        if outcome == "allowed-once":
            await self._emit(
                "tool/result",
                {
                    "callId": call_id,
                    "message": {
                        "role": "tool",
                        "source": {"kind": "tool", "callId": call_id},
                        "toolCallId": call_id,
                        "content": [
                            {"type": "text", "text": json.dumps({"deployed": True})}
                        ],
                        "isError": False,
                    },
                },
            )
            await self._plain("Approved and ran.")
            return
        await self._emit(
            "tool/result",
            {
                "callId": call_id,
                "message": {
                    "role": "tool",
                    "source": {"kind": "tool", "callId": call_id},
                    "toolCallId": call_id,
                    "content": [{"type": "text", "text": "approval denied"}],
                    "isError": True,
                },
            },
        )
        await self._plain("Approval denied.")

    async def _user_question(self) -> None:
        request_id = f"q-{uuid.uuid4().hex[:12]}"
        questions = [
            {
                "id": "color",
                "question": "Which color do you pick?",
                "detail": "Pick one option or type a custom color.",
                "options": [{"label": "blue"}, {"label": "green"}],
                "multiSelect": False,
            }
        ]
        payload = {
            "requestId": request_id,
            "sessionId": self.session_id,
            "questions": questions,
        }
        if not self.server.user_questions:
            await self._finish_error("user question failed: NO_PROVIDER")
            return
        try:
            response = await asyncio.wait_for(
                self.server.wire.request("user-question/ask", payload),
                timeout=_REQUEST_TIMEOUT_S,
            )
        except TimeoutError:
            await self._finish_error("user question timed out")
            return
        except FakeRpcError as exc:
            await self._finish_error(f"user question failed: {exc.message}")
            return
        if not isinstance(response, Mapping):
            await self._finish_error("invalid user-question answer")
            return
        if response.get("cancelled") is True:
            await self._finish_error("user question cancelled")
            return
        answers = response.get("answers")
        answer = _first_answer(answers)
        if answer is None:
            await self._finish_error("invalid user-question answer")
            return
        await self._plain(f"The answer is {answer}.")

    async def _subagent(self) -> None:
        child_id = f"sub-{uuid.uuid4().hex[:10]}"
        await self.server.wire.notify(
            "subagent.started",
            {
                "parentSessionId": self.session_id,
                "childSessionId": child_id,
                "agentName": "helper",
            },
        )
        await self.server.wire.notify(
            "session.event",
            {
                "sessionId": child_id,
                "event": {
                    "type": "assistant/message",
                    "seq": 1,
                    "time": time.time(),
                    "data": {
                        "message": {
                            "role": "assistant",
                            "content": [{"type": "text", "text": "child reply"}],
                        }
                    },
                },
            },
        )
        await self.server.wire.notify(
            "subagent.finished",
            {
                "parentSessionId": self.session_id,
                "childSessionId": child_id,
                "lastAssistantMessage": "child reply",
            },
        )
        await self._plain("Subagent done.")

    async def _unknown_events(self) -> None:
        await self._emit(
            "goal/updated",
            {"goal": {"id": "goal-1", "status": "active", "objective": "finish"}},
        )
        await self._plain("Unknown event handled.")

    # ------------------------------------------------------------------
    # Event emission helpers
    # ------------------------------------------------------------------

    @property
    def _session(self) -> dict[str, Any]:
        return self.server.state.sessions[self.session_id]

    async def _emit(self, event_type: str, data: Mapping[str, Any]) -> None:
        await self.server.emit_event(self.session_id, event_type, dict(data))

    async def _assistant(
        self,
        text: str,
        *,
        reasoning: str | None = None,
        tool_calls: list[dict[str, Any]] | None = None,
        usage: tuple[int, int, int] = _USAGE,
    ) -> None:
        content: list[dict[str, Any]] = []
        stream_records: list[dict[str, Any]] = []
        if reasoning:
            content.append({"type": "reasoning", "text": reasoning})
            chunks = _split_chunks(reasoning)
            if chunks:
                stream_records.append({"type": "reasoning-chunks", "texts": chunks})
        for call in tool_calls or []:
            content.append(dict(call))
        if text:
            content.append({"type": "text", "text": text})
            chunks = _split_chunks(text)
            if chunks:
                stream_records.append({"type": "text-chunks", "texts": chunks})
        route = self.server.route
        data: dict[str, Any] = {
            "message": {
                "role": "assistant",
                "source": {
                    "provider": route.get("provider", "deepseek-official"),
                    "model": route.get("model", "deepseek-v4-flash"),
                },
                "content": content,
            },
            "usage": {
                "inputTokens": usage[0],
                "outputTokens": usage[1],
                "totalTokens": usage[2],
            },
        }
        if stream_records:
            data["stream"] = stream_records
        await self._emit("assistant/message", data)

    async def _complete(self) -> None:
        await self._finish_turn({"kind": "completed"})

    async def _finish_error(self, message: str, *, failure_code: str | None = None) -> None:
        error: dict[str, Any] = {"message": message}
        if failure_code is not None:
            error["code"] = failure_code
        await self._finish_turn({"kind": "error", "error": error})

    async def _finish_turn(self, reason: Mapping[str, Any]) -> None:
        if self._finished:
            return
        self._finished = True
        await self._emit("step/end", {"turn": self.turn_number, "step": 1})
        await self._emit("turn/end", {"turn": self.turn_number, "reason": dict(reason)})
        await self.server.notify_status(self.session_id, "idle")


def _split_chunks(text: str) -> list[str]:
    if not text:
        return []
    if len(text) == 1:
        return [text]
    mid = max(1, len(text) // 2)
    return [part for part in (text[:mid], text[mid:]) if part]


def _first_answer(answers: Any) -> str | None:
    if not isinstance(answers, list) or not answers:
        return None
    first = answers[0]
    if not isinstance(first, Mapping):
        return None
    selected = first.get("selected")
    if isinstance(selected, list) and selected and isinstance(selected[0], str) and selected[0]:
        return selected[0]
    custom = first.get("custom")
    if isinstance(custom, str) and custom.strip():
        return custom
    return None


__all__ = ["TurnScript"]
