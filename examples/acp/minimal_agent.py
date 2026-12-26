#!/usr/bin/env python3
"""Runnable minimal ACP v1 agent template for the HarnessDeck ``acp`` adapter.

This agent is deliberately small: it implements ``initialize``, ``session/new``,
``session/prompt``, ``session/cancel``, and ``session/update`` streaming, plus
the baseline error codes. It does not call an LLM, persist sessions, or connect
MCP servers; copy ``tests/integration/fixtures/acp_fake/`` for a fuller
reference with resume/load, permissions, elicitation, filesystem callbacks,
and scripted turns.

Run it through HarnessDeck with::

    config={"acp_command": (sys.executable, "examples/acp/minimal_agent.py")}
"""

from __future__ import annotations

import asyncio
import json
import sys
import threading
import uuid
from collections.abc import Mapping
from typing import Any


class _RpcProblem(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class MinimalAcpAgent:
    """Small stdio JSON-RPC 2.0 ACP v1 agent for demos and smoke tests."""

    def __init__(self) -> None:
        self._write_lock = asyncio.Lock()
        self._sessions: dict[str, asyncio.Event] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._initialized = False

    async def send(self, payload: Mapping[str, Any]) -> None:
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        async with self._write_lock:
            sys.stdout.buffer.write(line.encode("utf-8"))
            sys.stdout.buffer.flush()

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()

        def _read_stdin() -> None:
            try:
                for raw in sys.stdin.buffer:
                    loop.call_soon_threadsafe(queue.put_nowait, raw)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        threading.Thread(target=_read_stdin, daemon=True, name="minimal-acp-stdin").start()
        while True:
            raw = await queue.get()
            if raw is None:
                return
            try:
                message = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            method = message.get("method")
            if not isinstance(method, str):
                continue
            if "id" not in message:
                await self._handle_notification(method, message.get("params"))
                continue
            if method == "session/prompt":
                await self._accept_prompt(message)
            else:
                await self._handle_control(message)

    async def _handle_notification(self, method: str, raw_params: Any) -> None:
        if method != "session/cancel":
            return
        params = raw_params if isinstance(raw_params, Mapping) else {}
        session_id = params.get("sessionId")
        if isinstance(session_id, str):
            cancel = self._sessions.get(session_id)
            if cancel is not None:
                cancel.set()

    async def _handle_control(self, message: Mapping[str, Any]) -> None:
        request_id = message.get("id")
        method = str(message.get("method") or "")
        raw_params = message.get("params")
        params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
        try:
            if method == "initialize":
                result = self._initialize(params)
            elif not self._initialized:
                raise _RpcProblem(-32600, "Invalid request: ACP connection is not initialized")
            elif method == "session/new":
                result = self._session_new(params)
            else:
                raise _RpcProblem(-32601, f"method not found: {method}")
        except _RpcProblem as exc:
            await self._send_error(request_id, exc)
            return
        await self.send({"jsonrpc": "2.0", "id": request_id, "result": result})

    def _initialize(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if self._initialized:
            raise _RpcProblem(-32600, "Invalid request: already initialized")
        version = params.get("protocolVersion")
        if isinstance(version, bool) or not isinstance(version, int):
            raise _RpcProblem(-32602, "initialize.protocolVersion must be an integer")
        self._initialized = True
        return {
            "protocolVersion": 1,
            "agentCapabilities": {},
            "agentInfo": {
                "name": "harnessdeck-minimal-acp-agent",
                "title": "HarnessDeck Minimal ACP Agent",
                "version": "0.1.0",
            },
            "authMethods": [],
        }

    def _session_new(self, params: Mapping[str, Any]) -> dict[str, Any]:
        cwd = params.get("cwd")
        if not isinstance(cwd, str) or not cwd.strip():
            raise _RpcProblem(-32602, "session/new requires a cwd string")
        if not isinstance(params.get("mcpServers"), list):
            raise _RpcProblem(-32602, "session/new requires an mcpServers array")
        session_id = f"sess-{uuid.uuid4().hex[:12]}"
        self._sessions[session_id] = asyncio.Event()
        return {"sessionId": session_id}

    async def _accept_prompt(self, message: Mapping[str, Any]) -> None:
        request_id = message.get("id")
        raw_params = message.get("params")
        params = raw_params if isinstance(raw_params, Mapping) else {}
        try:
            session_id, prompt_text, cancel = self._prepare_prompt(params)
        except _RpcProblem as exc:
            await self._send_error(request_id, exc)
            return
        task: asyncio.Task[None] = asyncio.create_task(
            self._run_turn(request_id, session_id, prompt_text, cancel)
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _prepare_prompt(
        self, params: Mapping[str, Any]
    ) -> tuple[str, str, asyncio.Event]:
        if not self._initialized:
            raise _RpcProblem(-32600, "Invalid request: ACP connection is not initialized")
        session_id = params.get("sessionId")
        if not isinstance(session_id, str) or session_id not in self._sessions:
            raise _RpcProblem(-32002, "Resource not found", {"sessionId": session_id})
        blocks = params.get("prompt")
        if not isinstance(blocks, list) or not blocks:
            raise _RpcProblem(-32602, "prompt must be a non-empty ContentBlock array")
        texts: list[str] = []
        for block in blocks:
            if not isinstance(block, Mapping) or not isinstance(block.get("type"), str):
                raise _RpcProblem(-32602, "prompt content blocks must be objects")
            kind = block.get("type")
            if kind == "text" and isinstance(block.get("text"), str):
                texts.append(block["text"])
            elif kind == "resource_link":
                if not isinstance(block.get("uri"), str) or not isinstance(block.get("name"), str):
                    raise _RpcProblem(-32602, "resource_link requires uri and name strings")
            else:
                # This template advertises no promptCapabilities beyond the
                # baseline text and resource_link blocks.
                raise _RpcProblem(-32602, f"unsupported prompt content block type: {kind!r}")
        cancel = self._sessions[session_id]
        cancel.clear()
        return session_id, "\n".join(texts), cancel

    async def _run_turn(
        self, request_id: Any, session_id: str, prompt_text: str, cancel: asyncio.Event
    ) -> None:
        chunks = ["Hello from the minimal ACP agent: ", prompt_text]
        for chunk in chunks:
            if cancel.is_set():
                break
            await self.send(
                {
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "agent_message_chunk",
                            "content": {"type": "text", "text": chunk},
                        },
                    },
                }
            )
            await asyncio.sleep(0.01)
        await self.send(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": session_id,
                    "update": {
                        "sessionUpdate": "usage_update",
                        "used": max(1, len(prompt_text)),
                        "size": 4096,
                    },
                },
            }
        )
        await self.send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"stopReason": "cancelled" if cancel.is_set() else "end_turn"},
            }
        )

    async def _send_error(self, request_id: Any, exc: _RpcProblem) -> None:
        error: dict[str, Any] = {"code": exc.code, "message": exc.message}
        if exc.data is not None:
            error["data"] = exc.data
        await self.send({"jsonrpc": "2.0", "id": request_id, "error": error})


def main() -> None:
    asyncio.run(MinimalAcpAgent().run())


if __name__ == "__main__":
    main()
