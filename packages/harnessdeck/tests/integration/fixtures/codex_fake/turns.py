"""Scripted turn execution for the fake Codex app-server."""

from __future__ import annotations

import asyncio
import os
import re
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .threads import now_seconds
from .wire import FakeRpcError

if TYPE_CHECKING:
    from .server import FakeCodexServer

_LARGE_UNICODE_TEXT = "λ\n" + ("x" * 250_000) + "\n🚀 done"
_ADD_PROMPT = re.compile(r"add\s+(-?\d+)\s+and\s+(-?\d+)")
_USAGE_UNIT = (5, 3, 8)


@dataclass
class TurnRuntime:
    """Runtime-only state for one in-flight fake turn."""

    thread_id: str
    turn_id: str
    prompt: str
    input_items: list[dict[str, Any]]
    steer_texts: list[str] = field(default_factory=list)
    interrupt: asyncio.Event = field(default_factory=asyncio.Event)
    steer_event: asyncio.Event = field(default_factory=asyncio.Event)


class TurnScript:
    """Emit notifications and server requests for one scripted Codex turn."""

    def __init__(
        self,
        server: FakeCodexServer,
        thread: dict[str, Any],
        runtime: TurnRuntime,
    ) -> None:
        self.server = server
        self.thread = thread
        self.runtime = runtime
        self.thread_id = runtime.thread_id
        self.turn_id = runtime.turn_id
        self.lower = runtime.prompt.lower()
        self._finished = False

    async def run(self) -> None:
        try:
            await self._dispatch()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not self._finished:
                await self.complete_failed(f"fake script error: {type(exc).__name__}: {exc}")
        finally:
            self.server.clear_active(self.thread_id, self.turn_id)

    async def _dispatch(self) -> None:
        lower = self.lower
        if "crash-now" in lower:
            await self._item_started({"id": "msg_crash", "type": "agentMessage", "text": ""})
            await self._agent_delta("msg_crash", "about to crash")
            os._exit(7)
        if "please-fail" in lower or "fake-fail" in lower:
            await self.complete_failed(
                "fake provider failure", {"httpConnectionFailed": {"httpStatusCode": 500}}
            )
            return
        if "auth-401" in lower:
            await self.complete_failed("Incorrect API key provided", "unauthorized")
            return
        if "rate-429" in lower:
            await self.complete_failed("Rate limit reached", "rateLimitExceeded")
            return
        if "usage-limit" in lower:
            await self.complete_failed("Usage limit exceeded", "usageLimitExceeded")
            return
        if "slow" in lower:
            await self._slow()
            return
        if "ask the user" in lower or "user-input" in lower:
            await self._user_input()
            return
        if "token refresh" in lower:
            await self._token_refresh()
            return
        if "permissions approval" in lower:
            await self._permissions_approval()
            return
        if "command approval" in lower:
            await self._command_approval()
            return
        if "file approval" in lower:
            await self._file_approval()
            return
        if "url elicitation" in lower:
            await self._url_elicitation()
            return
        if "elicitation" in lower:
            await self._form_elicitation()
            return
        if "show-plan" in lower:
            await self._plan()
            return
        if "structured" in lower:
            await self._plain('{"answer": 42}')
            return
        if "think" in lower:
            await self._thinking()
            return
        if "large" in lower:
            await self._plain(_LARGE_UNICODE_TEXT)
            return
        tool_spec = self._matching_dynamic_tool()
        if tool_spec is not None:
            await self._dynamic_tool(tool_spec)
            return
        await self._plain("Hello from fake!")

    # ------------------------------------------------------------------
    # Scripts
    # ------------------------------------------------------------------

    async def _plain(self, text: str) -> None:
        await self._emit_agent_answer(text, item_id="msg_final")
        await self.complete_success(usage_units=1)

    async def _thinking(self) -> None:
        item_id = "reasoning-1"
        await self._item_started({"id": item_id, "type": "reasoning", "summary": [], "content": []})
        await self.server.notify(
            "item/reasoning/summaryTextDelta",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "itemId": item_id,
                "summaryIndex": 0,
                "delta": "thinking hard",
            },
        )
        await self.server.notify(
            "item/reasoning/textDelta",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "itemId": item_id,
                "contentIndex": 0,
                "delta": "raw thought",
            },
        )
        await self._item_completed(
            {
                "id": item_id,
                "type": "reasoning",
                "summary": ["thinking hard"],
                "content": ["raw thought"],
            }
        )
        await self._plain("Hello from fake!")

    async def _plan(self) -> None:
        await self._item_started({"id": "plan-1", "type": "plan", "text": "Step 1"})
        await self._item_completed(
            {"id": "plan-1", "type": "plan", "text": "Step 1\nStep 2"}
        )
        await self._plain("Plan complete.")

    async def _slow(self) -> None:
        item_id = "msg_slow"
        await self._item_started({"id": item_id, "type": "agentMessage", "text": ""})
        await self._agent_delta(item_id, "working ")
        steer_wait = asyncio.create_task(self.runtime.steer_event.wait())
        interrupt_wait = asyncio.create_task(self.runtime.interrupt.wait())
        try:
            done, _ = await asyncio.wait(
                {steer_wait, interrupt_wait},
                timeout=25.0,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            for waiter in (steer_wait, interrupt_wait):
                if not waiter.done():
                    waiter.cancel()
            await asyncio.gather(steer_wait, interrupt_wait, return_exceptions=True)
        if interrupt_wait in done or self.runtime.interrupt.is_set():
            await self.complete_interrupted()
            return
        if steer_wait not in done:
            await self.complete_failed(
                "slow prompt timed out", {"httpConnectionFailed": {"httpStatusCode": 500}}
            )
            return
        steer_text = "".join(self.runtime.steer_texts)
        await self._agent_delta(item_id, steer_text)
        final = "working " + steer_text
        await self._item_completed(
            {"id": item_id, "type": "agentMessage", "text": final, "phase": "final_answer"}
        )
        await self.complete_success(usage_units=1)

    async def _dynamic_tool(self, spec: Mapping[str, Any]) -> None:
        tool_name = str(spec.get("name") or "")
        call_id = f"call_{uuid.uuid4().hex[:10]}"
        arguments = self._tool_arguments(tool_name)
        await self._item_started(
            {
                "id": call_id,
                "type": "dynamicToolCall",
                "tool": tool_name,
                "arguments": arguments,
                "status": "inProgress",
            }
        )
        status, value = await self._send_request_or_interrupt(
            "item/tool/call",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "callId": call_id,
                "tool": tool_name,
                "arguments": arguments,
            },
        )
        if status == "interrupted":
            await self.complete_interrupted()
            return
        if status != "response" or not isinstance(value, Mapping):
            error_text = (
                value.message if isinstance(value, FakeRpcError) else "dynamic tool call failed"
            )
            await self._item_completed(
                {
                    "id": call_id,
                    "type": "dynamicToolCall",
                    "tool": tool_name,
                    "arguments": arguments,
                    "status": "failed",
                    "success": False,
                    "contentItems": None,
                    "durationMs": 2,
                }
            )
            await self._emit_agent_answer(f"The tool call failed: {error_text}.")
            await self.complete_success(usage_units=2)
            return
        success = bool(value.get("success"))
        content_items = value.get("contentItems") if success else None
        await self._item_completed(
            {
                "id": call_id,
                "type": "dynamicToolCall",
                "tool": tool_name,
                "arguments": arguments,
                "status": "completed" if success else "failed",
                "success": success,
                "contentItems": content_items,
                "durationMs": 2,
            }
        )
        if success:
            text = "".join(
                str(item.get("text", ""))
                for item in (content_items or [])
                if isinstance(item, Mapping) and item.get("type") == "inputText"
            )
            final = f"The answer is {text}." if text else "Tool call completed."
        else:
            final = "The tool call failed."
        await self._emit_agent_answer(final)
        await self.complete_success(usage_units=2)

    async def _user_input(self) -> None:
        questions = [
            {
                "id": "color",
                "header": "Color",
                "question": "Which color should I pick?",
                "options": [
                    {"label": "blue", "description": "Blue"},
                    {"label": "red", "description": "Red"},
                ],
                "isOther": False,
                "isSecret": False,
            }
        ]
        status, value = await self._send_request_or_interrupt(
            "item/tool/requestUserInput",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "itemId": "input-1",
                "isBlocking": True,
                "questions": questions,
            },
        )
        if status == "interrupted":
            await self.complete_interrupted()
            return
        if status != "response" or not isinstance(value, Mapping):
            await self.complete_failed("user input request failed")
            return
        answers = value.get("answers")
        if not isinstance(answers, Mapping) or not answers:
            await self.complete_interrupted()
            return
        first = next(iter(answers.values()))
        texts = first.get("answers") if isinstance(first, Mapping) else None
        answer_text = str(texts[0]) if isinstance(texts, list) and texts else ""
        if not answer_text:
            await self.complete_interrupted()
            return
        await self._emit_agent_answer(f"The answer is {answer_text}.", item_id="msg_input")
        await self.complete_success(usage_units=2)

    async def _command_approval(self) -> None:
        item_id = "cmd-1"
        cwd = str(self.thread.get("cwd") or "")
        await self._item_started(
            {
                "id": item_id,
                "type": "commandExecution",
                "command": "echo hello",
                "cwd": cwd,
                "status": "inProgress",
                "commandActions": [],
            }
        )
        status, value = await self._send_request_or_interrupt(
            "item/commandExecution/requestApproval",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "itemId": item_id,
                "startedAtMs": _now_ms(),
                "command": "echo hello",
                "cwd": cwd,
                "reason": "Test command needs approval",
            },
        )
        if status == "interrupted":
            await self.complete_interrupted()
            return
        decision = value.get("decision") if isinstance(value, Mapping) else None
        accepted = decision == "accept"
        await self._item_completed(
            {
                "id": item_id,
                "type": "commandExecution",
                "command": "echo hello",
                "cwd": cwd,
                "status": "completed" if accepted else "declined",
                "commandActions": [],
                "aggregatedOutput": "hello\n" if accepted else None,
                "exitCode": 0 if accepted else None,
                "durationMs": 4,
            }
        )
        await self._emit_agent_answer(
            "Command approved and ran." if accepted else "Command declined.",
            item_id="msg_command",
        )
        await self.complete_success(usage_units=2)

    async def _file_approval(self) -> None:
        item_id = "patch-1"
        changes = [
            {
                "path": "demo.txt",
                "kind": "update",
                "diff": "@@ -0,0 +1 @@\n+hello",
            }
        ]
        await self._item_started(
            {"id": item_id, "type": "fileChange", "changes": changes, "status": "inProgress"}
        )
        status, value = await self._send_request_or_interrupt(
            "item/fileChange/requestApproval",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "itemId": item_id,
                "startedAtMs": _now_ms(),
                "reason": "Test edit needs approval",
            },
        )
        if status == "interrupted":
            await self.complete_interrupted()
            return
        decision = value.get("decision") if isinstance(value, Mapping) else None
        accepted = decision == "accept"
        await self._item_completed(
            {
                "id": item_id,
                "type": "fileChange",
                "changes": changes,
                "status": "completed" if accepted else "declined",
            }
        )
        await self._emit_agent_answer(
            "Edit approved." if accepted else "Edit declined.", item_id="msg_edit"
        )
        await self.complete_success(usage_units=2)

    async def _token_refresh(self) -> None:
        status, value = await self._send_request_or_interrupt(
            "account/chatgptAuthTokens/refresh",
            {"reason": "unauthorized", "previousAccountId": "acct-old"},
        )
        if status == "interrupted":
            await self.complete_interrupted()
            return
        accepted = (
            status == "response"
            and isinstance(value, Mapping)
            and isinstance(value.get("accessToken"), str)
            and isinstance(value.get("chatgptAccountId"), str)
        )
        await self._emit_agent_answer(
            "Token refreshed." if accepted else "Token refresh failed.",
            item_id="msg_auth",
        )
        await self.complete_success(usage_units=1)

    async def _permissions_approval(self) -> None:
        cwd = str(self.thread.get("cwd") or "")
        permissions = {
            "fileSystem": {"read": [cwd]},
            "network": {"enabled": True},
        }
        status, value = await self._send_request_or_interrupt(
            "item/permissions/requestApproval",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "itemId": "perm-1",
                "startedAtMs": _now_ms(),
                "cwd": cwd,
                "reason": "Demo permissions request",
                "permissions": permissions,
            },
        )
        if status == "interrupted":
            await self.complete_interrupted()
            return
        granted = value.get("permissions") if isinstance(value, Mapping) else None
        accepted = isinstance(granted, Mapping) and bool(granted)
        await self._emit_agent_answer(
            "Permissions granted." if accepted else "Permissions denied.",
            item_id="msg_permissions",
        )
        await self.complete_success(usage_units=2)

    async def _form_elicitation(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "color": {
                    "type": "string",
                    "title": "Color",
                    "description": "Which color should I pick?",
                    "enum": ["blue", "red"],
                },
                "count": {"type": "integer", "title": "Count"},
                "confirm": {"type": "boolean", "title": "Confirm"},
            },
            "required": ["color"],
        }
        status, value = await self._send_request_or_interrupt(
            "mcpServer/elicitation/request",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "serverName": "demo-mcp",
                "mode": "form",
                "message": "Configure the demo",
                "requestedSchema": schema,
            },
        )
        if status == "interrupted":
            await self.complete_interrupted()
            return
        action = value.get("action") if isinstance(value, Mapping) else "decline"
        content = value.get("content") if isinstance(value, Mapping) else None
        if action == "accept" and isinstance(content, Mapping):
            final = (
                f"Elicitation accepted: color={content.get('color')}, "
                f"count={content.get('count')}, confirm={content.get('confirm')}."
            )
        else:
            final = f"Elicitation {action}."
        await self._emit_agent_answer(final, item_id="msg_elicitation")
        await self.complete_success(usage_units=2)

    async def _url_elicitation(self) -> None:
        status, value = await self._send_request_or_interrupt(
            "mcpServer/elicitation/request",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "serverName": "demo-mcp",
                "mode": "url",
                "message": "Open the consent page",
                "url": "https://example.test/consent",
                "elicitationId": "el-1",
            },
        )
        if status == "interrupted":
            await self.complete_interrupted()
            return
        action = value.get("action") if isinstance(value, Mapping) else "decline"
        await self._emit_agent_answer(f"URL elicitation {action}.", item_id="msg_url")
        await self.complete_success(usage_units=2)

    # ------------------------------------------------------------------
    # Completion helpers
    # ------------------------------------------------------------------

    async def complete_success(self, *, usage_units: int = 1, duration_ms: int = 12) -> None:
        await self._finish("completed", None, usage_units=usage_units, duration_ms=duration_ms)

    async def complete_interrupted(self) -> None:
        await self._finish("interrupted", None, usage_units=0, duration_ms=3)

    async def complete_failed(
        self,
        message: str,
        error_info: Any = None,
        *,
        duration_ms: int = 5,
    ) -> None:
        error: dict[str, Any] = {"message": message}
        if error_info is not None:
            error["codexErrorInfo"] = error_info
        await self.server.notify(
            "error",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "willRetry": False,
                "error": error,
            },
        )
        await self._finish("failed", error, usage_units=0, duration_ms=duration_ms)

    async def _finish(
        self,
        status: str,
        error: Mapping[str, Any] | None,
        *,
        usage_units: int,
        duration_ms: int,
    ) -> None:
        if self._finished:
            return
        self._finished = True
        if usage_units > 0:
            await self._emit_usage(usage_units)
        self.thread["updatedAt"] = now_seconds()
        turns = list(self.thread.get("turns") or [])
        turns.append({"id": self.turn_id, "status": status, "items": [], "error": error})
        self.thread["turns"] = turns[-50:]
        self.server.state.save()
        turn: dict[str, Any] = {
            "id": self.turn_id,
            "status": status,
            "items": [],
            "error": dict(error) if isinstance(error, Mapping) else None,
            "durationMs": duration_ms,
        }
        await self.server.notify(
            "turn/completed", {"threadId": self.thread_id, "turn": turn}
        )

    async def _emit_usage(self, units: int) -> None:
        usage = self.thread.setdefault(
            "usageTotal", {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0}
        )
        usage["inputTokens"] = int(usage.get("inputTokens", 0)) + _USAGE_UNIT[0] * units
        usage["outputTokens"] = int(usage.get("outputTokens", 0)) + _USAGE_UNIT[1] * units
        usage["totalTokens"] = int(usage.get("totalTokens", 0)) + _USAGE_UNIT[2] * units
        last = {
            "inputTokens": _USAGE_UNIT[0],
            "outputTokens": _USAGE_UNIT[1],
            "totalTokens": _USAGE_UNIT[2],
            "cachedInputTokens": 0,
            "reasoningOutputTokens": 0,
            "cacheWriteInputTokens": 0,
        }
        total = {
            "inputTokens": usage["inputTokens"],
            "outputTokens": usage["outputTokens"],
            "totalTokens": usage["totalTokens"],
            "cachedInputTokens": 0,
            "reasoningOutputTokens": 0,
            "cacheWriteInputTokens": 0,
        }
        await self.server.notify(
            "thread/tokenUsage/updated",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "tokenUsage": {
                    "last": last,
                    "total": total,
                    "modelContextWindow": 128000,
                },
            },
        )

    # ------------------------------------------------------------------
    # Notification and request helpers
    # ------------------------------------------------------------------

    async def _emit_agent_answer(self, text: str, *, item_id: str = "msg_final") -> None:
        await self._item_started({"id": item_id, "type": "agentMessage", "text": ""})
        for chunk in _split_chunks(text):
            await self._agent_delta(item_id, chunk)
        await self._item_completed(
            {"id": item_id, "type": "agentMessage", "text": text, "phase": "final_answer"}
        )

    async def _agent_delta(self, item_id: str, delta: str) -> None:
        await self.server.notify(
            "item/agentMessage/delta",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "itemId": item_id,
                "delta": delta,
            },
        )

    async def _item_started(self, item: dict[str, Any]) -> None:
        await self.server.notify(
            "item/started",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "item": item,
                "startedAtMs": _now_ms(),
            },
        )

    async def _item_completed(self, item: dict[str, Any]) -> None:
        await self.server.notify(
            "item/completed",
            {
                "threadId": self.thread_id,
                "turnId": self.turn_id,
                "item": item,
                "completedAtMs": _now_ms(),
            },
        )

    async def _send_request_or_interrupt(
        self, method: str, params: Mapping[str, Any]
    ) -> tuple[str, Any]:
        task = asyncio.create_task(self.server.wire.request(method, params))
        interrupt_wait = asyncio.create_task(self.runtime.interrupt.wait())
        try:
            done, _ = await asyncio.wait(
                {task, interrupt_wait},
                timeout=30.0,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            if not interrupt_wait.done():
                interrupt_wait.cancel()
            await asyncio.gather(interrupt_wait, return_exceptions=True)
        if task in done:
            try:
                return "response", task.result()
            except FakeRpcError as exc:
                return "error", exc
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if interrupt_wait in done or self.runtime.interrupt.is_set():
            return "interrupted", None
        return "timeout", None

    def _matching_dynamic_tool(self) -> Mapping[str, Any] | None:
        raw = self.thread.get("dynamicTools")
        if not isinstance(raw, list):
            return None
        candidates = [
            spec
            for spec in raw
            if isinstance(spec, Mapping) and isinstance(spec.get("name"), str)
        ]
        candidates.sort(key=lambda spec: len(str(spec["name"])), reverse=True)
        for spec in candidates:
            name = str(spec["name"]).lower()
            if name and name in self.lower:
                return spec
        return None

    def _tool_arguments(self, tool_name: str) -> dict[str, Any]:
        if tool_name == "add":
            match = _ADD_PROMPT.search(self.runtime.prompt)
            if match is not None:
                return {"a": int(match.group(1)), "b": int(match.group(2))}
            return {"a": 1, "b": 2}
        return {}


def _split_chunks(text: str) -> list[str]:
    if len(text) <= 2:
        return [text]
    if text == "Hello from fake!":
        return ["Hello ", "from fake!"]
    middle = len(text) // 2
    return [text[:middle], text[middle:]]


def _now_ms() -> int:
    return int(time.time() * 1000)


__all__ = ["TurnRuntime", "TurnScript"]
