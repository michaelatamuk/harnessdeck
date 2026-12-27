"""Fake DeepSeek Harness JSON-RPC runtime speaking the DSH wire protocol."""

from __future__ import annotations

import asyncio
import os
import sys
import time
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .scripts import TurnScript
from .session_store import append_event, create_session, require_session
from .state import FakeDeepSeekState
from .wire import FakeRpcError, FakeWire

_USER_QUESTIONS = "user-question/ask"


class FakeDeepSeekServer:
    """Deterministic stand-in for the bundled DSH runtime subprocess."""

    def __init__(self) -> None:
        state_path = os.environ.get("HARNESSDECK_FAKE_DEEPSEEK_STATE", "").strip()
        self.state = FakeDeepSeekState(Path(state_path) if state_path else None)
        self.wire = FakeWire()
        self.wire.set_response_observer(self._record_client_response)
        self.initialized = False
        self.approval_requests = False
        self.user_questions = False
        self.route: dict[str, Any] = {}
        self.initial_cwd = ""
        self.session_cwds: dict[str, str] = {}
        self.active_tasks: dict[str, set[asyncio.Task[Any]]] = {}
        self._tasks: set[asyncio.Task[Any]] = set()

    async def run(self) -> None:
        self._record_launch()
        self.wire.start_reader()
        async for message in self.wire.messages():
            if self.wire.resolve_client_response(message):
                continue
            method = message.get("method")
            if not isinstance(method, str):
                continue
            if "id" in message:
                self._spawn(self._handle_request_message(message))
        await self._shutdown()

    # ------------------------------------------------------------------
    # Client messages
    # ------------------------------------------------------------------

    async def _handle_request_message(self, message: Mapping[str, Any]) -> None:
        request_id = message.get("id")
        method = str(message.get("method") or "")
        raw_params = message.get("params")
        params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
        self.state.log_request(method, params)
        try:
            result = await self._handle_request(method, params)
        except FakeRpcError as exc:
            error: dict[str, Any] = {"code": exc.code, "message": exc.message}
            if exc.data is not None:
                error["data"] = exc.data
            self.state.save()
            await self.wire.send({"jsonrpc": "2.0", "id": request_id, "error": error})
            return
        except Exception as exc:
            self.state.save()
            await self.wire.send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {
                        "code": -32603,
                        "message": f"{type(exc).__name__}: {exc}",
                    },
                }
            )
            return
        self.state.save()
        await self.wire.send({"jsonrpc": "2.0", "id": request_id, "result": result})
        if method == "shutdown":
            self.wire.stop()

    async def _handle_request(self, method: str, params: Mapping[str, Any]) -> Any:
        if method == "initialize":
            return self._initialize(params)
        if not self.initialized:
            raise FakeRpcError(
                -32002, f"{method} rejected until the initialize handshake completes"
            )
        if method == "session/query":
            return self._queue_prompt(params, query=True)
        if method == "session/prompt":
            return self._queue_prompt(params, query=False)
        if method == "session/resume":
            return self._resume(params)
        if method == "session/wait":
            return await self._wait(params)
        if method == "session/working-directory/get":
            return self._get_working_directory(params)
        if method == "session/working-directory/set":
            return self._set_working_directory(params)
        if method == "shutdown":
            return {}
        raise FakeRpcError(-32601, f"method not found: {method}")

    # ------------------------------------------------------------------
    # Handshake and route
    # ------------------------------------------------------------------

    def _initialize(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if self.initialized:
            raise FakeRpcError(-32600, "Already initialized")
        cwd = _non_empty_text(params.get("cwd"), "initialize.cwd")
        provider = _non_empty_text(params.get("provider"), "initialize.provider")
        model = _non_empty_text(params.get("model"), "initialize.model")
        effort = params.get("reasoningEffort")
        if effort is not None:
            effort = _non_empty_text(effort, "initialize.reasoningEffort")
            if effort == "extreme":
                raise FakeRpcError(
                    -32603, f"unsupported reasoning effort: {effort}"
                )
        max_tokens = params.get("maxTokens")
        if max_tokens is not None and (
            isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0
        ):
            raise FakeRpcError(-32602, "initialize.maxTokens must be a positive integer")
        if provider == "fake-missing-provider":
            raise FakeRpcError(-32603, f"provider not configured: {provider}")
        if model.startswith("fake-unsupported"):
            raise FakeRpcError(-32603, f"unsupported model: {model}")
        approval_requests = params.get("approvalRequests")
        if approval_requests is not None and not isinstance(approval_requests, bool):
            raise FakeRpcError(-32602, "initialize.approvalRequests must be a boolean")
        capabilities = params.get("capabilities")
        if capabilities is not None and not isinstance(capabilities, Mapping):
            raise FakeRpcError(-32602, "initialize.capabilities must be an object")
        user_questions = bool(
            isinstance(capabilities, Mapping) and capabilities.get("userQuestions") is True
        )
        self.initial_cwd = cwd
        self.approval_requests = bool(approval_requests)
        self.user_questions = user_questions
        self.route = {
            "cwd": cwd,
            "provider": provider,
            "model": model,
            "reasoningEffort": effort,
            "maxTokens": max_tokens,
        }
        self.initialized = True
        return {
            "serverInfo": {
                "name": "deepseek-harness-sdk-runtime",
                "version": "0.0.1",
            }
        }

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------

    def _queue_prompt(self, params: Mapping[str, Any], *, query: bool) -> dict[str, Any]:
        method = "session/query" if query else "session/prompt"
        session_id = _non_empty_text(params.get("sessionId"), f"{method}.sessionId")
        blocks = _validate_content_blocks(params.get("contentBlocks"))
        _validate_time_zone(params.get("timeZone"))
        session = self.state.sessions.get(session_id)
        if session is None:
            session = create_session(
                self.state,
                session_id,
                cwd=self.initial_cwd,
                provider=str(self.route.get("provider") or ""),
                model=str(self.route.get("model") or ""),
            )
        self.session_cwds.setdefault(session_id, str(session.get("cwd") or self.initial_cwd))
        message_id = f"msg-{uuid.uuid4().hex[:16]}"
        prompt = "\n".join(
            str(block.get("text") or "")
            for block in blocks
            if block.get("type") == "text"
        )
        self._spawn_turn(session_id, message_id, prompt, blocks)
        if query:
            return {"kind": "prompt", "messageId": message_id}
        return {"messageId": message_id}

    def _resume(self, params: Mapping[str, Any]) -> dict[str, Any]:
        unknown = sorted(set(params) - {"sessionId", "permissionMode"})
        if unknown:
            raise FakeRpcError(
                -32602, "session/resume received unknown fields: " + ", ".join(unknown)
            )
        session_id = _non_empty_text(params.get("sessionId"), "session/resume.sessionId")
        permission_mode = params.get("permissionMode")
        if permission_mode is not None:
            _non_empty_text(permission_mode, "session/resume.permissionMode")
        if session_id not in self.state.sessions:
            raise FakeRpcError(-32000, f"session not found: {session_id}")
        session = self.state.sessions[session_id]
        self.session_cwds[session_id] = str(session.get("cwd") or self.initial_cwd)
        return {}

    async def _wait(self, params: Mapping[str, Any]) -> dict[str, Any]:
        session_id = _non_empty_text(params.get("sessionId"), "session/wait.sessionId")
        if session_id not in self.state.sessions:
            raise FakeRpcError(-32000, f"session not found: {session_id}")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 20.0
        while self.active_tasks.get(session_id):
            if loop.time() >= deadline:
                raise FakeRpcError(-32603, f"session/wait timed out for {session_id}")
            await asyncio.sleep(0.02)
        return {}

    def _get_working_directory(self, params: Mapping[str, Any]) -> dict[str, str]:
        session_id = _non_empty_text(
            params.get("sessionId"), "session/working-directory/get.sessionId"
        )
        session = self.state.sessions.get(session_id)
        if session is None:
            session = create_session(
                self.state,
                session_id,
                cwd=self.initial_cwd,
                provider=str(self.route.get("provider") or ""),
                model=str(self.route.get("model") or ""),
            )
        cwd = self.session_cwds.get(session_id) or str(session.get("cwd") or self.initial_cwd)
        return {"cwd": cwd}

    def _set_working_directory(self, params: Mapping[str, Any]) -> dict[str, str]:
        session_id = _non_empty_text(
            params.get("sessionId"), "session/working-directory/set.sessionId"
        )
        raw_path = _non_empty_text(
            params.get("path"), "session/working-directory/set.path"
        )
        session = self.state.sessions.get(session_id)
        if session is None:
            session = create_session(
                self.state,
                session_id,
                cwd=self.initial_cwd,
                provider=str(self.route.get("provider") or ""),
                model=str(self.route.get("model") or ""),
            )
        base = self.session_cwds.get(session_id) or str(session.get("cwd") or self.initial_cwd)
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            candidate = Path(base) / candidate
        resolved = candidate.resolve()
        if not resolved.is_dir():
            raise FakeRpcError(-32603, f"working directory does not exist: {resolved}")
        self.session_cwds[session_id] = str(resolved)
        session["cwd"] = str(resolved)
        return {"cwd": str(resolved)}

    # ------------------------------------------------------------------
    # Events and server notifications
    # ------------------------------------------------------------------

    async def emit_event(
        self, session_id: str, event_type: str, data: Mapping[str, Any]
    ) -> dict[str, Any]:
        session = require_session(self.state, session_id)
        event = append_event(session, event_type, dict(data), event_time=time.time())
        await self.wire.notify("session.event", {"sessionId": session_id, "event": event})
        self.state.save()
        return event

    async def notify_status(self, session_id: str, status: str) -> None:
        await self.wire.notify(
            "session.status", {"sessionId": session_id, "status": status}
        )
        if status == "idle":
            self.state.save()

    # ------------------------------------------------------------------
    # Launch and task plumbing
    # ------------------------------------------------------------------

    def _record_launch(self) -> None:
        argv = list(sys.argv[1:])
        profile = "sdk"
        patches: list[dict[str, Any]] = []
        index = 0
        while index < len(argv):
            if argv[index] == "--profile" and index + 1 < len(argv):
                profile = argv[index + 1]
                index += 2
                continue
            if argv[index] == "--patch" and index + 1 < len(argv):
                patch_path = argv[index + 1]
                content: str | None = None
                try:
                    content = Path(patch_path).read_text(encoding="utf-8")
                except OSError:
                    content = None
                patches.append(
                    {
                        "path": patch_path,
                        "exists": content is not None,
                        "content": content,
                    }
                )
                index += 2
                continue
            index += 1
        entry = {
            "argv": argv,
            "profile": profile,
            "patches": patches,
            "cwd": os.getcwd(),
            "dsh_home": os.environ.get("DSH_HOME", ""),
            "has_api_key": bool(os.environ.get("DEEPSEEK_API_KEY")),
            "has_base_url": bool(os.environ.get("DEEPSEEK_BASE_URL")),
            "marker": os.environ.get("HARNESSDECK_FAKE_MARKER"),
        }
        self.state.log_launch(entry)
        self.state.save()

    def _spawn_turn(
        self,
        session_id: str,
        message_id: str,
        prompt: str,
        blocks: list[dict[str, Any]],
    ) -> None:
        script = TurnScript(self, session_id, message_id, prompt, blocks)
        task = asyncio.create_task(script.run())
        self._tasks.add(task)
        self.active_tasks.setdefault(session_id, set()).add(task)

        def _done(done_task: asyncio.Task[Any]) -> None:
            self._tasks.discard(done_task)
            active = self.active_tasks.get(session_id)
            if active is not None:
                active.discard(done_task)
                if not active:
                    self.active_tasks.pop(session_id, None)
            if not done_task.cancelled():
                done_task.exception()

        task.add_done_callback(_done)

    def _spawn(self, coroutine: Any) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)

        def _done(done_task: asyncio.Task[Any]) -> None:
            self._tasks.discard(done_task)
            if not done_task.cancelled():
                done_task.exception()

        task.add_done_callback(_done)

    def _record_client_response(self, method: str | None, result: Any, error: Any) -> None:
        self.state.log_client_response(method, result=result, error=error)
        self.state.save()

    async def _shutdown(self) -> None:
        self.state.save()
        tasks = [task for task in self._tasks if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self.active_tasks.clear()
        self.state.save()


def _non_empty_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FakeRpcError(-32602, f"{label} must be a non-empty string")
    return value


def _validate_content_blocks(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise FakeRpcError(-32602, "contentBlocks must be a non-empty array")
    blocks: list[dict[str, Any]] = []
    for block in value:
        if not isinstance(block, Mapping):
            raise FakeRpcError(-32602, "content blocks must be objects")
        kind = block.get("type")
        if kind == "text":
            text = block.get("text")
            if not isinstance(text, str):
                raise FakeRpcError(-32602, "text content block requires a string text")
            blocks.append({"type": "text", "text": text})
        elif kind == "image":
            data = block.get("data")
            mime = block.get("mimeType")
            if not isinstance(data, str) or not data or not isinstance(mime, str) or not mime:
                raise FakeRpcError(
                    -32602, "image content block requires data and mimeType strings"
                )
            blocks.append({"type": "image", "data": data, "mimeType": mime})
        else:
            raise FakeRpcError(-32602, f"unsupported content block type: {kind!r}")
    if all(
        block.get("type") == "text" and not str(block.get("text") or "").strip()
        for block in blocks
    ):
        raise FakeRpcError(-32602, "contentBlocks must not contain only blank text")
    return blocks


def _validate_time_zone(value: Any) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not value.strip():
        raise FakeRpcError(
            -32603, f"invalid timeZone {value!r}; expected UTC or an IANA Area/Location name"
        )
    if value == "UTC":
        return
    parts = value.split("/")
    if len(parts) >= 2 and all(
        part and all(char.isalnum() or char in "_-+" for char in part) for part in parts
    ):
        return
    raise FakeRpcError(
        -32603, f"invalid timeZone {value!r}; expected UTC or an IANA Area/Location name"
    )


__all__ = ["FakeDeepSeekServer"]
