"""Fake Agent Client Protocol (ACP v1) agent speaking newline-delimited JSON-RPC."""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .scripts import TurnRuntime, TurnScript
from .state import FakeAcpState
from .wire import FakeAcpWire, FakeRpcError

_FULL_CAPABILITIES: dict[str, Any] = {
    "loadSession": True,
    "promptCapabilities": {"image": True, "audio": True, "embeddedContext": True},
    "mcpCapabilities": {"http": True, "sse": True},
    "sessionCapabilities": {
        "resume": {},
        "delete": {},
        "list": {},
        "close": {},
        "systemPrompt": {"mode": {"override": {}}},
        "additionalDirectories": {},
    },
    "auth": {"logout": {}, "status": {}},
}
_LOAD_CAPABILITIES: dict[str, Any] = {
    "loadSession": True,
    "promptCapabilities": {"image": False, "audio": False, "embeddedContext": False},
    "mcpCapabilities": {"http": False, "sse": False},
    "sessionCapabilities": {},
    "auth": {},
}
_MINIMAL_CAPABILITIES: dict[str, Any] = {
    "loadSession": False,
    "promptCapabilities": {"image": False, "audio": False, "embeddedContext": False},
    "mcpCapabilities": {"http": False, "sse": False},
    "sessionCapabilities": {},
    "auth": {},
}


class FakeAcpAgent:
    """Deterministic stand-in for an ACP-compatible coding agent subprocess."""

    def __init__(self) -> None:
        state_path = os.environ.get("HARNESSDECK_FAKE_ACP_STATE", "").strip()
        self.state = FakeAcpState(Path(state_path) if state_path else None)
        profile = os.environ.get("HARNESSDECK_FAKE_ACP_PROFILE", "full").strip() or "full"
        self.profile = profile
        if profile == "load":
            self.agent_capabilities = {**_LOAD_CAPABILITIES}
        elif profile == "minimal":
            self.agent_capabilities = {**_MINIMAL_CAPABILITIES}
        else:
            self.agent_capabilities = {**_FULL_CAPABILITIES}
        raw_version = os.environ.get("HARNESSDECK_FAKE_ACP_PROTOCOL_VERSION", "1").strip()
        self.response_protocol_version = int(raw_version) if raw_version.isdigit() else 1
        self.auth_required = os.environ.get("HARNESSDECK_FAKE_ACP_AUTH", "").strip() == "1"
        self.authenticated = not self.auth_required
        self.initialized = False
        self.client_capabilities: dict[str, Any] = {}
        self.client_info: dict[str, Any] = {}
        self.active_sessions: set[str] = set()
        self.active_turns: dict[str, TurnRuntime] = {}
        self.wire = FakeAcpWire()
        self.wire.set_response_observer(self._record_client_response)
        self._tasks: set[asyncio.Task[Any]] = set()

    async def run(self) -> None:
        self.wire.start_reader()
        async for message in self.wire.messages():
            if self.wire.resolve_client_response(message):
                continue
            method = message.get("method")
            if not isinstance(method, str):
                continue
            if "id" in message:
                self._spawn(self._handle_request_message(message))
                # Let a spawned prompt handler start and register its active
                # turn before an immediately following session/cancel arrives.
                await asyncio.sleep(0)
            else:
                await self._handle_notification(method, message.get("params"))
        await self._shutdown()

    # ------------------------------------------------------------------
    # Client requests and notifications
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

    async def _handle_notification(self, method: str, raw_params: Any) -> None:
        params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
        self.state.log_request(method, params)
        if method == "session/cancel":
            session_id = params.get("sessionId")
            if isinstance(session_id, str):
                runtime = self.active_turns.get(session_id)
                if runtime is not None:
                    runtime.cancel.set()
        elif method == "$/cancel_request":
            return
        self.state.save()

    async def _handle_request(self, method: str, params: Mapping[str, Any]) -> Any:
        if method == "initialize":
            return self._initialize(params)
        if not self.initialized:
            raise FakeRpcError(-32600, "Invalid request: ACP connection is not initialized")
        if method == "authenticate":
            return self._authenticate(params)
        if method == "session/new":
            return self._session_new(params)
        if method == "session/load":
            return await self._session_load(params)
        if method == "session/resume":
            return self._session_resume(params)
        if method == "session/prompt":
            return await self._session_prompt(params)
        if method == "session/delete":
            return self._session_delete(params)
        if method == "session/close":
            return self._session_close(params)
        if method == "session/list":
            return self._session_list(params)
        raise FakeRpcError(-32601, f"method not found: {method}")

    # ------------------------------------------------------------------
    # Handshake and authentication
    # ------------------------------------------------------------------

    def _initialize(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if self.initialized:
            raise FakeRpcError(-32600, "Invalid request: already initialized")
        requested = params.get("protocolVersion")
        if isinstance(requested, bool) or not isinstance(requested, int):
            raise FakeRpcError(-32602, "initialize.protocolVersion must be an integer")
        caps = params.get("clientCapabilities")
        if caps is not None and not isinstance(caps, Mapping):
            raise FakeRpcError(-32602, "initialize.clientCapabilities must be an object")
        info = params.get("clientInfo")
        if info is not None and not isinstance(info, Mapping):
            raise FakeRpcError(-32602, "initialize.clientInfo must be an object")
        self.client_capabilities = dict(caps) if isinstance(caps, Mapping) else {}
        self.client_info = dict(info) if isinstance(info, Mapping) else {}
        self.initialized = True
        return {
            "protocolVersion": self.response_protocol_version,
            "agentCapabilities": self.agent_capabilities,
            "agentInfo": {
                "name": "acp-fake-agent",
                "title": "Fake ACP Agent",
                "version": "0.1.0",
            },
            "authMethods": self._auth_methods(),
        }

    def _auth_methods(self) -> list[dict[str, Any]]:
        if not self.auth_required:
            return []
        return [
            {
                "id": "agent-login",
                "name": "Agent login",
                "description": "Fake agent-handled login",
                "type": "agent",
            },
            {
                "id": "terminal-login",
                "name": "Terminal login",
                "type": "terminal",
                "args": ["--login"],
                "env": {"ACP_INTERACTIVE_LOGIN": "1"},
            },
        ]

    def _authenticate(self, params: Mapping[str, Any]) -> dict[str, Any]:
        method_id = params.get("methodId")
        if not isinstance(method_id, str) or not method_id:
            raise FakeRpcError(-32602, "authenticate.methodId must be a non-empty string")
        if method_id == "terminal-login":
            raise FakeRpcError(-32602, "terminal auth methods cannot use authenticate")
        if method_id != "agent-login" or not self.auth_required:
            raise FakeRpcError(-32602, f"unknown auth method: {method_id}")
        self.authenticated = True
        return {}

    def _require_authenticated(self) -> None:
        if not self.authenticated:
            raise FakeRpcError(
                -32000, "Authentication required", {"authMethods": self._auth_methods()}
            )

    # ------------------------------------------------------------------
    # Session setup
    # ------------------------------------------------------------------

    def _validate_setup(self, params: Mapping[str, Any]) -> dict[str, Any]:
        raw_cwd = params.get("cwd")
        if not isinstance(raw_cwd, str) or not Path(raw_cwd).is_absolute():
            raise FakeRpcError(-32602, "session cwd must be an absolute path string")
        cwd = raw_cwd
        mcp_servers = self._validate_mcp_servers(params.get("mcpServers"))
        system_prompt = self._validate_system_prompt(params.get("systemPrompt"))
        additional = self._validate_additional_directories(params.get("additionalDirectories"))
        if params.get("configOptions") not in (None, []):
            raise FakeRpcError(-32602, "configOptions are not supported by this fake agent")
        return {
            "cwd": cwd,
            "mcpServers": mcp_servers,
            "systemPrompt": system_prompt,
            "additionalDirectories": additional,
        }

    def _validate_mcp_servers(self, value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            raise FakeRpcError(-32602, "mcpServers must be an array")
        result: list[dict[str, Any]] = []
        for entry in value:
            if not isinstance(entry, Mapping):
                raise FakeRpcError(-32602, "each MCP server entry must be an object")
            transport = entry.get("type")
            name = entry.get("name")
            if not isinstance(name, str) or not name.strip():
                raise FakeRpcError(-32602, "MCP server requires a non-empty name")
            if transport in (None, "stdio"):
                command = entry.get("command")
                args = entry.get("args")
                env = entry.get("env")
                if not isinstance(command, str) or not Path(command).is_absolute():
                    raise FakeRpcError(-32602, "stdio MCP command must be an absolute path")
                if not isinstance(args, list) or any(not isinstance(a, str) for a in args):
                    raise FakeRpcError(-32602, "stdio MCP args must be an array of strings")
                if not isinstance(env, list) or any(
                    not isinstance(item, Mapping)
                    or not isinstance(item.get("name"), str)
                    or not isinstance(item.get("value"), str)
                    for item in env
                ):
                    raise FakeRpcError(-32602, "stdio MCP env must be a name/value array")
                result.append(
                    {
                        "type": "stdio",
                        "name": name,
                        "command": command,
                        "args": list(args),
                        "env": [dict(item) for item in env],
                    }
                )
                continue
            if transport in {"http", "sse"}:
                caps = self.agent_capabilities.get("mcpCapabilities", {})
                supported = isinstance(caps, Mapping) and caps.get(transport) is True
                if not supported:
                    raise FakeRpcError(-32602, f"{transport} MCP transport is not supported")
                url = entry.get("url")
                headers = entry.get("headers")
                if not isinstance(url, str) or not url.strip():
                    raise FakeRpcError(-32602, f"{transport} MCP server requires a url")
                if not isinstance(headers, list) or any(
                    not isinstance(item, Mapping)
                    or not isinstance(item.get("name"), str)
                    or not isinstance(item.get("value"), str)
                    for item in headers
                ):
                    raise FakeRpcError(-32602, f"{transport} MCP headers must be a name/value array")
                result.append(
                    {
                        "type": transport,
                        "name": name,
                        "url": url,
                        "headers": [dict(item) for item in headers],
                    }
                )
                continue
            raise FakeRpcError(-32602, f"unsupported MCP transport type: {transport!r}")
        return result

    def _validate_system_prompt(self, value: Any) -> dict[str, Any] | None:
        if value is None:
            return None
        session_caps = self.agent_capabilities.get("sessionCapabilities", {})
        system_caps = (
            session_caps.get("systemPrompt") if isinstance(session_caps, Mapping) else None
        )
        if not isinstance(system_caps, Mapping):
            raise FakeRpcError(-32602, "systemPrompt is not supported by this agent")
        if not isinstance(value, Mapping):
            raise FakeRpcError(-32602, "systemPrompt must be an object")
        mode = value.get("mode")
        if mode not in {"append", "override"}:
            raise FakeRpcError(-32602, "systemPrompt.mode must be append or override")
        if mode == "override":
            mode_caps = system_caps.get("mode")
            if not isinstance(mode_caps, Mapping) or "override" not in mode_caps:
                raise FakeRpcError(-32602, "systemPrompt override mode is not supported")
        content = value.get("content")
        if not isinstance(content, list) or not content:
            raise FakeRpcError(-32602, "systemPrompt.content must be a non-empty array")
        blocks: list[dict[str, Any]] = []
        for block in content:
            if (
                not isinstance(block, Mapping)
                or block.get("type") != "text"
                or not isinstance(block.get("text"), str)
                or not block["text"].strip()
            ):
                raise FakeRpcError(-32602, "systemPrompt only accepts non-empty text blocks")
            blocks.append({"type": "text", "text": block["text"]})
        return {"mode": mode, "content": blocks}

    def _validate_additional_directories(self, value: Any) -> list[str]:
        if value is None:
            return []
        session_caps = self.agent_capabilities.get("sessionCapabilities", {})
        caps = session_caps if isinstance(session_caps, Mapping) else {}
        if not isinstance(caps.get("additionalDirectories"), Mapping):
            raise FakeRpcError(-32602, "additionalDirectories are not supported by this agent")
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not Path(item).is_absolute() for item in value
        ):
            raise FakeRpcError(-32602, "additionalDirectories must be an array of absolute paths")
        return list(value)

    def _new_session_result(self, session_id: str) -> dict[str, Any]:
        result: dict[str, Any] = {"sessionId": session_id}
        if self.profile == "full":
            result["modes"] = {
                "currentModeId": "default",
                "availableModes": [
                    {"id": "default", "name": "Default"},
                    {"id": "plan", "name": "Plan"},
                ],
            }
            result["configOptions"] = [
                {
                    "id": "model",
                    "name": "Model",
                    "type": "select",
                    "currentValue": "fake-model",
                    "options": [
                        {"value": "fake-model", "name": "Fake Model"},
                        {"value": "fake-model-2", "name": "Fake Model 2"},
                    ],
                }
            ]
        return result

    def _session_new(self, params: Mapping[str, Any]) -> dict[str, Any]:
        self._require_authenticated()
        setup = self._validate_setup(params)
        session_id = f"sess-{uuid.uuid4().hex[:12]}"
        session: dict[str, Any] = {
            "id": session_id,
            "cwd": setup["cwd"],
            "mcpServers": setup["mcpServers"],
            "systemPrompt": setup["systemPrompt"],
            "additionalDirectories": setup["additionalDirectories"],
            "history": [],
            "prompts": [],
            "turns": 0,
            "title": None,
        }
        self.state.sessions[session_id] = session
        self.active_sessions.add(session_id)
        self.state.save()
        return self._new_session_result(session_id)

    async def _session_load(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if self.agent_capabilities.get("loadSession") is not True:
            raise FakeRpcError(-32601, "session/load is not supported by this agent")
        self._require_authenticated()
        session_id, session = self._existing_session(params)
        setup = self._validate_setup(params)
        if setup["cwd"] != session.get("cwd"):
            raise FakeRpcError(-32602, "session/load cwd does not match the saved session cwd")
        session["mcpServers"] = setup["mcpServers"]
        session["systemPrompt"] = setup["systemPrompt"]
        session["additionalDirectories"] = setup["additionalDirectories"]
        self.active_sessions.add(session_id)
        history = session.get("history")
        if isinstance(history, list):
            for entry in history:
                if not isinstance(entry, Mapping):
                    continue
                role = entry.get("role")
                text = entry.get("text")
                if not isinstance(text, str):
                    continue
                update_kind = (
                    "user_message_chunk" if role == "user" else "agent_message_chunk"
                )
                await self.wire.notify(
                    "session/update",
                    {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": update_kind,
                            "content": {"type": "text", "text": text},
                        },
                    },
                )
        return self._new_session_result(session_id)

    def _session_resume(self, params: Mapping[str, Any]) -> dict[str, Any]:
        session_caps = self.agent_capabilities.get("sessionCapabilities", {})
        if not isinstance(session_caps, Mapping) or not isinstance(
            session_caps.get("resume"), Mapping
        ):
            raise FakeRpcError(-32601, "session/resume is not supported by this agent")
        self._require_authenticated()
        session_id, session = self._existing_session(params)
        setup = self._validate_setup(params)
        if setup["cwd"] != session.get("cwd"):
            raise FakeRpcError(-32602, "session/resume cwd does not match the saved session cwd")
        session["mcpServers"] = setup["mcpServers"]
        session["systemPrompt"] = setup["systemPrompt"]
        session["additionalDirectories"] = setup["additionalDirectories"]
        self.active_sessions.add(session_id)
        return self._new_session_result(session_id)

    def _existing_session(self, params: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
        session_id = params.get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise FakeRpcError(-32602, "sessionId must be a non-empty string")
        session = self.state.sessions.get(session_id)
        if session is None:
            raise FakeRpcError(-32002, "Resource not found", {"sessionId": session_id})
        return session_id, session

    def _session_delete(self, params: Mapping[str, Any]) -> dict[str, Any]:
        session_caps = self.agent_capabilities.get("sessionCapabilities", {})
        if not isinstance(session_caps, Mapping) or not isinstance(
            session_caps.get("delete"), Mapping
        ):
            raise FakeRpcError(-32601, "session/delete is not supported by this agent")
        session_id = params.get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise FakeRpcError(-32602, "sessionId must be a non-empty string")
        self.state.sessions.pop(session_id, None)
        self.active_sessions.discard(session_id)
        runtime = self.active_turns.get(session_id)
        if runtime is not None:
            runtime.cancel.set()
        self.state.save()
        return {}

    def _session_close(self, params: Mapping[str, Any]) -> dict[str, Any]:
        session_id = params.get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise FakeRpcError(-32602, "sessionId must be a non-empty string")
        self.active_sessions.discard(session_id)
        runtime = self.active_turns.get(session_id)
        if runtime is not None:
            runtime.cancel.set()
        return {}

    def _session_list(self, params: Mapping[str, Any]) -> dict[str, Any]:
        session_caps = self.agent_capabilities.get("sessionCapabilities", {})
        if not isinstance(session_caps, Mapping) or not isinstance(
            session_caps.get("list"), Mapping
        ):
            raise FakeRpcError(-32601, "session/list is not supported by this agent")
        sessions = [
            {"sessionId": sid, "cwd": item.get("cwd"), "title": item.get("title")}
            for sid, item in self.state.sessions.items()
        ]
        return {"sessions": sessions}

    # ------------------------------------------------------------------
    # Prompt turns
    # ------------------------------------------------------------------

    async def _session_prompt(self, params: Mapping[str, Any]) -> dict[str, Any]:
        self._require_authenticated()
        session_id = params.get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise FakeRpcError(-32602, "sessionId must be a non-empty string")
        session = self.state.sessions.get(session_id)
        if session is None or session_id not in self.active_sessions:
            raise FakeRpcError(-32002, "Resource not found", {"sessionId": session_id})
        blocks = self._validate_prompt(params.get("prompt"))
        prompt_text = "\n".join(
            str(block.get("text") or "") for block in blocks if block.get("type") == "text"
        )
        prompts = session.setdefault("prompts", [])
        if isinstance(prompts, list):
            prompts.append(prompt_text)
        session["turns"] = int(session.get("turns", 0)) + 1
        history = session.setdefault("history", [])
        if isinstance(history, list):
            history.append({"role": "user", "text": prompt_text})
        self.state.save()
        runtime = TurnRuntime(session_id=session_id, prompt=prompt_text, blocks=blocks)
        self.active_turns[session_id] = runtime
        script = TurnScript(self, session, runtime)
        try:
            result = await script.run()
            if script.final_text and isinstance(history, list):
                history.append({"role": "agent", "text": script.final_text})
            return result
        finally:
            if self.active_turns.get(session_id) is runtime:
                self.active_turns.pop(session_id, None)
            self.state.save()

    def _validate_prompt(self, value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list) or not value:
            raise FakeRpcError(-32602, "prompt must be a non-empty ContentBlock array")
        prompt_caps = self.agent_capabilities.get("promptCapabilities", {})
        caps = prompt_caps if isinstance(prompt_caps, Mapping) else {}
        blocks: list[dict[str, Any]] = []
        for block in value:
            if not isinstance(block, Mapping):
                raise FakeRpcError(-32602, "prompt content blocks must be objects")
            kind = block.get("type")
            if kind == "text":
                if not isinstance(block.get("text"), str):
                    raise FakeRpcError(-32602, "text content block requires a string text")
            elif kind == "resource_link":
                if not isinstance(block.get("uri"), str) or not isinstance(block.get("name"), str):
                    raise FakeRpcError(-32602, "resource_link requires uri and name strings")
            elif kind == "image":
                if caps.get("image") is not True:
                    raise FakeRpcError(-32602, "image prompt content is not supported by this agent")
                if not isinstance(block.get("data"), str) or not isinstance(
                    block.get("mimeType"), str
                ):
                    raise FakeRpcError(-32602, "image content requires data and mimeType")
            elif kind == "audio":
                if caps.get("audio") is not True:
                    raise FakeRpcError(-32602, "audio prompt content is not supported by this agent")
                if not isinstance(block.get("data"), str) or not isinstance(
                    block.get("mimeType"), str
                ):
                    raise FakeRpcError(-32602, "audio content requires data and mimeType")
            elif kind == "resource":
                if caps.get("embeddedContext") is not True:
                    raise FakeRpcError(
                        -32602, "embedded resource prompt content is not supported by this agent"
                    )
                resource = block.get("resource")
                if not isinstance(resource, Mapping) or not isinstance(resource.get("uri"), str):
                    raise FakeRpcError(-32602, "resource content requires a resource mapping")
            else:
                raise FakeRpcError(-32602, f"unsupported prompt content block type: {kind!r}")
            blocks.append(dict(block))
        return blocks

    # ------------------------------------------------------------------
    # Plumbing
    # ------------------------------------------------------------------

    def _record_client_response(self, method: str | None, result: Any, error: Any) -> None:
        self.state.log_client_response(method, result=result, error=error)
        self.state.save()

    def _spawn(self, coroutine: Any) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)

        def _done(done_task: asyncio.Task[Any]) -> None:
            self._tasks.discard(done_task)
            if not done_task.cancelled():
                done_task.exception()

        task.add_done_callback(_done)

    async def _shutdown(self) -> None:
        self.state.save()
        tasks = [task for task in self._tasks if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self.active_turns.clear()
        self.state.save()


__all__ = ["FakeAcpAgent"]
