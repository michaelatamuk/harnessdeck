"""Scripted prompt turns for the fake ACP agent."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .wire import FakeRpcError

if TYPE_CHECKING:
    from .server import FakeAcpAgent

_ADD = re.compile(r"add\s+(-?\d+)\s+and\s+(-?\d+)")
_CODEWORD = re.compile(r"codeword\s+(?:exactly\s*:?\s*)?([A-Z0-9][A-Z0-9-]*)")
_REQUEST_TIMEOUT_S = 20.0
_SLOW_TIMEOUT_S = 25.0
_USAGE = {
    "sessionUpdate": "usage_update",
    "used": 42,
    "size": 1000,
    "cost": {"amount": 0.001, "currency": "USD"},
}


@dataclass
class TurnRuntime:
    """Runtime-only state for one in-flight fake prompt turn."""

    session_id: str
    prompt: str
    blocks: list[dict[str, Any]]
    cancel: asyncio.Event = field(default_factory=asyncio.Event)


class TurnScript:
    """Emit ACP updates and client requests for one scripted prompt."""

    def __init__(
        self,
        server: FakeAcpAgent,
        session: dict[str, Any],
        runtime: TurnRuntime,
    ) -> None:
        self.server = server
        self.session = session
        self.runtime = runtime
        self.session_id = runtime.session_id
        self.prompt = runtime.prompt
        self.lower = runtime.prompt.lower()
        self.final_text: str | None = None

    async def run(self) -> dict[str, Any]:
        return await self._dispatch()

    # ------------------------------------------------------------------
    # Dispatch
    # ------------------------------------------------------------------

    async def _dispatch(self) -> dict[str, Any]:
        lower = self.lower
        if "slow" in lower:
            return await self._slow()
        if "please-fail" in lower or "fake-fail" in lower:
            raise FakeRpcError(-32603, "fake provider failure")
        if "auth-401" in lower:
            raise FakeRpcError(-32603, "Unauthorized: Incorrect API key (401)")
        if "rate-429" in lower:
            raise FakeRpcError(-32603, "Rate limit exceeded (429)")
        if "max tokens" in lower:
            await self._say("partial answer")
            await self._send_update(_USAGE)
            return {"stopReason": "max_tokens"}
        if "refusal" in lower:
            await self._send_update(_USAGE)
            return {"stopReason": "refusal"}
        if "ask freeform" in lower:
            return await self._elicitation(freeform=True)
        if "ask the user" in lower or "user-input" in lower:
            return await self._elicitation(freeform=False)
        if "ask url" in lower:
            return await self._elicitation_url()
        if "needs approval" in lower:
            return await self._approval()
        if "fs roundtrip" in lower:
            return await self._fs_roundtrip()
        if "fs escape" in lower:
            return await self._fs_escape()
        if "tool fail" in lower:
            return await self._tool_failure()
        if "tool add" in lower:
            return await self._tool_success()
        if "metadata info" in lower:
            return await self._metadata_events()
        if "plan event" in lower or "unknown event" in lower:
            return await self._plan_events()
        if "think" in lower:
            return await self._thinking()
        if "codeword" in lower and "remember" not in lower:
            return await self._recall_codeword()
        return await self._plain("Hello from fake!")

    # ------------------------------------------------------------------
    # Scripts
    # ------------------------------------------------------------------

    async def _plain(self, text: str) -> dict[str, Any]:
        await self._say(text)
        await self._send_update(_USAGE)
        self.final_text = text
        return {"stopReason": "end_turn"}

    async def _thinking(self) -> dict[str, Any]:
        reasoning = "thinking hard about the request"
        mid = max(1, len(reasoning) // 2)
        for chunk in (reasoning[:mid], reasoning[mid:]):
            if chunk:
                await self._send_update(
                    {
                        "sessionUpdate": "agent_thought_chunk",
                        "content": {"type": "text", "text": chunk},
                    }
                )
        return await self._plain("Hello from fake!")

    async def _slow(self) -> dict[str, Any]:
        await self._send_update(
            {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": "working "},
            }
        )
        try:
            await asyncio.wait_for(self.runtime.cancel.wait(), timeout=_SLOW_TIMEOUT_S)
        except TimeoutError:
            raise FakeRpcError(-32603, "slow prompt timed out") from None
        return {"stopReason": "cancelled"}

    async def _tool_success(self) -> dict[str, Any]:
        match = _ADD.search(self.lower)
        a = int(match.group(1)) if match else 4
        b = int(match.group(2)) if match else 5
        call_id = f"call_{uuid.uuid4().hex[:10]}"
        await self._send_update(
            {
                "sessionUpdate": "tool_call",
                "toolCallId": call_id,
                "title": "Add numbers",
                "name": "add",
                "kind": "execute",
                "status": "pending",
                "rawInput": {"a": a, "b": b},
            }
        )
        await self._send_update(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": call_id,
                "status": "in_progress",
                "title": "Adding numbers",
                "content": [
                    {"type": "content", "content": {"type": "text", "text": "working"}}
                ],
            }
        )
        await self._send_update(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": call_id,
                "status": "completed",
                "content": [
                    {"type": "content", "content": {"type": "text", "text": str(a + b)}}
                ],
                "rawOutput": a + b,
            }
        )
        await self._send_done_text(f"The result is {a + b}.")
        return {"stopReason": "end_turn"}

    async def _tool_failure(self) -> dict[str, Any]:
        call_id = f"call_{uuid.uuid4().hex[:10]}"
        await self._send_update(
            {
                "sessionUpdate": "tool_call",
                "toolCallId": call_id,
                "title": "Explode",
                "name": "explode",
                "kind": "other",
                "status": "pending",
                "rawInput": {"code": "broken"},
            }
        )
        await self._send_update(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": call_id,
                "status": "failed",
                "content": [
                    {"type": "content", "content": {"type": "text", "text": "tool exploded"}}
                ],
            }
        )
        await self._send_done_text("The tool failed.")
        return {"stopReason": "end_turn"}

    async def _approval(self) -> dict[str, Any]:
        call_id = f"call_{uuid.uuid4().hex[:10]}"
        tool_call = {
            "toolCallId": call_id,
            "title": "Deploy staging",
            "name": "deploy",
            "kind": "execute",
            "status": "pending",
            "rawInput": {"target": "staging"},
        }
        await self._send_update({"sessionUpdate": "tool_call", **tool_call})
        options = [
            {"optionId": "allow-once", "name": "Allow once", "kind": "allow_once"},
            {"optionId": "allow-always", "name": "Allow always", "kind": "allow_always"},
            {"optionId": "reject-once", "name": "Reject", "kind": "reject_once"},
            {"optionId": "reject-always", "name": "Reject always", "kind": "reject_always"},
        ]
        status, payload = await self._client_request(
            "session/request_permission",
            {"sessionId": self.session_id, "toolCall": tool_call, "options": options},
        )
        if status == "cancelled":
            return {"stopReason": "cancelled"}
        outcome: Mapping[str, Any] = {}
        if status == "ok" and isinstance(payload, Mapping):
            raw_outcome = payload.get("outcome")
            if isinstance(raw_outcome, Mapping):
                outcome = raw_outcome
        if outcome.get("outcome") == "cancelled":
            return {"stopReason": "cancelled"}
        chosen = outcome.get("optionId") if outcome.get("outcome") == "selected" else None
        kind = next(
            (item["kind"] for item in options if item["optionId"] == chosen),
            "reject_once",
        )
        if kind in {"allow_once", "allow_always"}:
            await self._send_update(
                {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": call_id,
                    "status": "completed",
                    "content": [
                        {
                            "type": "content",
                            "content": {"type": "text", "text": json.dumps({"deployed": True})},
                        }
                    ],
                    "rawOutput": {"deployed": True},
                }
            )
            await self._send_done_text("Approved and ran.")
            return {"stopReason": "end_turn"}
        await self._send_update(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": call_id,
                "status": "failed",
                "content": [
                    {"type": "content", "content": {"type": "text", "text": "approval denied"}}
                ],
            }
        )
        await self._send_done_text("Approval denied.")
        return {"stopReason": "end_turn"}

    async def _elicitation(self, *, freeform: bool) -> dict[str, Any]:
        if freeform:
            schema: dict[str, Any] = {
                "type": "object",
                "properties": {
                    "color": {"type": "string", "title": "Your favorite color?"}
                },
                "required": ["color"],
            }
            message = "Your favorite color?"
        else:
            schema = {
                "type": "object",
                "properties": {
                    "color": {
                        "type": "string",
                        "title": "Which color do you pick?",
                        "enum": ["blue", "green", "red"],
                    }
                },
                "required": ["color"],
            }
            message = "Which color do you pick?"
        status, payload = await self._client_request(
            "elicitation/create",
            {
                "sessionId": self.session_id,
                "mode": "form",
                "message": message,
                "requestedSchema": schema,
            },
        )
        if status == "cancelled":
            return {"stopReason": "cancelled"}
        if status == "ok" and isinstance(payload, Mapping) and payload.get("action") == "accept":
            content = payload.get("content")
            if isinstance(content, Mapping):
                value = content.get("color")
                if isinstance(value, str) and value:
                    await self._send_done_text(f"The answer is {value}.")
                    return {"stopReason": "end_turn"}
        await self._send_done_text("User declined.")
        return {"stopReason": "end_turn"}

    async def _elicitation_url(self) -> dict[str, Any]:
        status, _payload = await self._client_request(
            "elicitation/create",
            {
                "requestId": 7,
                "mode": "url",
                "elicitationId": "el-1",
                "url": "https://example.test/connect",
                "message": "Please authorize access.",
            },
        )
        if status == "cancelled":
            return {"stopReason": "cancelled"}
        if status == "error":
            await self._send_done_text("URL elicitation rejected.")
        else:
            await self._send_done_text("URL elicitation accepted.")
        return {"stopReason": "end_turn"}

    async def _fs_roundtrip(self) -> dict[str, Any]:
        cwd = str(self.session["cwd"])
        path = str(self._join(cwd, "fs_note.txt"))
        status, payload = await self._client_request(
            "fs/write_text_file",
            {"sessionId": self.session_id, "path": path, "content": "line1\nline2\nline3"},
        )
        if status != "ok":
            await self._send_done_text("fs write failed")
            return {"stopReason": "end_turn"}
        status, payload = await self._client_request(
            "fs/read_text_file",
            {"sessionId": self.session_id, "path": path, "line": 2, "limit": 1},
        )
        if status == "ok" and isinstance(payload, Mapping):
            content = str(payload.get("content") or "")
            await self._send_done_text(f"fs read: {content}")
        else:
            await self._send_done_text("fs read failed")
        return {"stopReason": "end_turn"}

    async def _fs_escape(self) -> dict[str, Any]:
        cwd = self.session["cwd"]
        path = str(self._join(str(self._parent(cwd)), "escape.txt"))
        status, payload = await self._client_request(
            "fs/write_text_file",
            {"sessionId": self.session_id, "path": path, "content": "escape"},
        )
        if status == "ok":
            await self._send_done_text("fs escape unexpectedly succeeded")
        else:
            code = payload.code if isinstance(payload, FakeRpcError) else "error"
            await self._send_done_text(f"fs rejected: {code}")
        return {"stopReason": "end_turn"}

    async def _metadata_events(self) -> dict[str, Any]:
        await self._send_update(
            {"sessionUpdate": "session_info_update", "title": "Renamed ACP session"}
        )
        await self._send_update({"sessionUpdate": "current_mode_update", "currentModeId": "plan"})
        await self._send_update(
            {
                "sessionUpdate": "config_option_update",
                "configOptions": [
                    {
                        "id": "model",
                        "name": "Model",
                        "type": "select",
                        "currentValue": "fake-model-2",
                        "options": [
                            {"value": "fake-model-2", "name": "Fake Model 2"},
                            {"value": "fake-model-3", "name": "Fake Model 3"},
                        ],
                    }
                ],
            }
        )
        return await self._plain("Metadata updated.")

    async def _plan_events(self) -> dict[str, Any]:
        await self._send_update(
            {
                "sessionUpdate": "plan",
                "entries": [
                    {
                        "content": "Inspect the workspace",
                        "priority": "high",
                        "status": "completed",
                    },
                    {
                        "content": "Apply the change",
                        "priority": "medium",
                        "status": "in_progress",
                    },
                ],
            }
        )
        await self._send_update(
            {
                "sessionUpdate": "available_commands_update",
                "availableCommands": [
                    {"name": "compact", "description": "Compact context"}
                ],
            }
        )
        return await self._plain("Plan and raw events handled.")

    async def _recall_codeword(self) -> dict[str, Any]:
        prompts = self.session.get("prompts")
        found: str | None = None
        if isinstance(prompts, list):
            for item in prompts[:-1]:
                if not isinstance(item, str):
                    continue
                match = _CODEWORD.search(item)
                if match is not None:
                    found = match.group(1)
        return await self._plain(found if found is not None else "unknown")

    # ------------------------------------------------------------------
    # Wire helpers
    # ------------------------------------------------------------------

    async def _say(self, text: str) -> None:
        chunks = _split_chunks(text)
        for chunk in chunks:
            await self._send_update(
                {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": chunk},
                }
            )
        self.final_text = text

    async def _send_done_text(self, text: str) -> None:
        await self._say(text)
        await self._send_update(_USAGE)

    async def _send_update(self, update: Mapping[str, Any]) -> None:
        await self.server.wire.notify(
            "session/update", {"sessionId": self.session_id, "update": dict(update)}
        )

    async def _client_request(
        self, method: str, params: Mapping[str, Any]
    ) -> tuple[str, Any]:
        request_task = asyncio.create_task(self.server.wire.request(method, params))
        cancel_task = asyncio.create_task(self.runtime.cancel.wait())
        try:
            done, _ = await asyncio.wait(
                {request_task, cancel_task},
                timeout=_REQUEST_TIMEOUT_S,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if request_task in done:
                try:
                    return "ok", request_task.result()
                except FakeRpcError as exc:
                    return "error", exc
            if cancel_task in done:
                request_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await request_task
                return "cancelled", None
            request_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await request_task
            return "timeout", None
        finally:
            if not cancel_task.done():
                cancel_task.cancel()
                with suppress(asyncio.CancelledError):
                    await cancel_task

    @staticmethod
    def _join(base: str, name: str) -> str:
        from pathlib import Path

        return str(Path(base) / name)

    @staticmethod
    def _parent(path: str) -> str:
        from pathlib import Path

        return str(Path(path).parent)


def _split_chunks(text: str) -> list[str]:
    if not text:
        return []
    if len(text) == 1:
        return [text]
    mid = max(1, len(text) // 2)
    return [part for part in (text[:mid], text[mid:]) if part]


__all__ = ["TurnRuntime", "TurnScript"]
