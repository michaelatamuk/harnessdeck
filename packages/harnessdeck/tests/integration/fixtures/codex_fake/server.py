"""Fake Codex app-server speaking newline-delimited JSON-RPC over stdio."""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .state import FakeState, models_from_env
from .threads import (
    delete_thread,
    fork_thread,
    list_models,
    read_thread,
    require_thread,
    resume_thread,
    set_thread_name,
    start_thread,
    thread_payload,
)
from .turns import TurnRuntime, TurnScript
from .wire import FakeRpcError, FakeWire


class FakeCodexServer:
    """Deterministic stand-in for ``codex app-server --listen stdio://``."""

    def __init__(self) -> None:
        state_path = os.environ.get("HARNESSDECK_FAKE_CODEX_STATE", "").strip()
        self.state = FakeState(Path(state_path) if state_path else None)
        self.models = models_from_env()
        page_raw = os.environ.get("HARNESSDECK_FAKE_CODEX_MODEL_PAGE_SIZE", "").strip()
        self.model_page_size = int(page_raw) if page_raw.isdigit() else 0
        self.version = (
            os.environ.get("HARNESSDECK_FAKE_CODEX_VERSION", "0.180.0").strip()
            or "0.180.0"
        )
        self.wire = FakeWire()
        self.wire.set_response_observer(self._record_client_response)
        self.initialized = False
        self._initialize_requested = False
        self.active: dict[str, TurnRuntime] = {}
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
            else:
                await self._handle_notification(method, message.get("params"))
        await self._shutdown()

    async def notify(self, method: str, params: Mapping[str, Any]) -> None:
        await self.wire.notify(method, params)

    def clear_active(self, thread_id: str, turn_id: str) -> None:
        runtime = self.active.get(thread_id)
        if runtime is not None and runtime.turn_id == turn_id:
            self.active.pop(thread_id, None)

    # ------------------------------------------------------------------
    # Client messages
    # ------------------------------------------------------------------

    async def _handle_notification(self, method: str, params: Any) -> None:
        _ = params
        if method == "initialized":
            self.initialized = True

    async def _handle_request_message(self, message: Mapping[str, Any]) -> None:
        request_id = message.get("id")
        method = str(message.get("method") or "")
        raw_params = message.get("params")
        params = dict(raw_params) if isinstance(raw_params, Mapping) else {}
        self.state.log_request(method, params)
        response: dict[str, Any]
        try:
            result = await self._handle_request(method, params)
        except FakeRpcError as exc:
            error: dict[str, Any] = {"code": exc.code, "message": exc.message}
            if exc.data is not None:
                error["data"] = exc.data
            response = {"id": request_id, "error": error}
        except Exception as exc:
            response = {
                "id": request_id,
                "error": {
                    "code": -32603,
                    "message": f"{type(exc).__name__}: {exc}",
                },
            }
        else:
            response = {"id": request_id, "result": result}
        self.state.save()
        await self.wire.send(response)

    async def _handle_request(self, method: str, params: Mapping[str, Any]) -> Any:
        if method == "initialize":
            if self._initialize_requested:
                raise FakeRpcError(-32600, "Already initialized")
            self._initialize_requested = True
            return self._init_result()
        if not self.initialized:
            raise FakeRpcError(-32600, "Not initialized")
        if method == "thread/start":
            result, thread = start_thread(self.state, params)
            await self.wire.notify("thread/started", {"thread": thread_payload(thread)})
            return result
        if method == "thread/resume":
            result, _thread = resume_thread(self.state, params)
            return result
        if method == "thread/fork":
            result, thread = fork_thread(self.state, params)
            await self.wire.notify("thread/started", {"thread": thread_payload(thread)})
            return result
        if method == "thread/read":
            return read_thread(self.state, params)
        if method == "thread/name/set":
            thread_id, name = set_thread_name(self.state, params)
            await self.wire.notify(
                "thread/name/updated", {"threadId": thread_id, "threadName": name}
            )
            return {}
        if method == "thread/delete":
            thread_id = delete_thread(self.state, params)
            await self.wire.notify("thread/deleted", {"threadId": thread_id})
            return {}
        if method == "account/login/start":
            login_type = params.get("type")
            if login_type != "chatgptAuthTokens":
                raise FakeRpcError(-32602, f"unsupported login type: {login_type}")
            if not isinstance(params.get("accessToken"), str) or not isinstance(
                params.get("chatgptAccountId"), str
            ):
                raise FakeRpcError(-32602, "accessToken and chatgptAccountId are required")
            return {"type": "chatgptAuthTokens"}
        if method == "turn/start":
            return self._start_turn(params)
        if method == "turn/steer":
            return self._steer_turn(params)
        if method == "turn/interrupt":
            return self._interrupt_turn(params)
        if method == "model/list":
            return list_models(
                self.models, params, forced_page_size=self.model_page_size
            )
        raise FakeRpcError(-32601, f"method not found: {method}")

    # ------------------------------------------------------------------
    # Turns
    # ------------------------------------------------------------------

    def _start_turn(self, params: Mapping[str, Any]) -> dict[str, Any]:
        thread = require_thread(self.state, params)
        thread_id = str(thread["id"])
        if thread_id in self.active:
            raise FakeRpcError(-32600, "turn already active for thread")
        raw_input = params.get("input")
        if not isinstance(raw_input, list) or not raw_input:
            raise FakeRpcError(-32602, "input must be a non-empty array")
        items = [dict(item) for item in raw_input if isinstance(item, Mapping)]
        prompt = "".join(
            str(item.get("text", "")) for item in items if item.get("type") == "text"
        )
        turn_id = f"turn-{uuid.uuid4().hex[:16]}"
        runtime = TurnRuntime(
            thread_id=thread_id,
            turn_id=turn_id,
            prompt=prompt,
            input_items=items,
        )
        self.active[thread_id] = runtime
        self._spawn(TurnScript(self, thread, runtime).run())
        return {
            "turn": {
                "id": turn_id,
                "status": "inProgress",
                "items": [],
                "error": None,
            }
        }

    def _steer_turn(self, params: Mapping[str, Any]) -> dict[str, Any]:
        thread = require_thread(self.state, params)
        runtime = self.active.get(str(thread["id"]))
        if runtime is None:
            raise FakeRpcError(-32600, "no active turn for thread")
        if params.get("expectedTurnId") != runtime.turn_id:
            raise FakeRpcError(-32600, "expectedTurnId does not match the active turn")
        raw_input = params.get("input")
        if not isinstance(raw_input, list) or not raw_input:
            raise FakeRpcError(-32602, "input must be a non-empty array")
        text = "".join(
            str(item.get("text", ""))
            for item in raw_input
            if isinstance(item, Mapping) and item.get("type") == "text"
        )
        runtime.steer_texts.append(text)
        runtime.steer_event.set()
        return {"turnId": runtime.turn_id}

    def _interrupt_turn(self, params: Mapping[str, Any]) -> dict[str, Any]:
        thread = require_thread(self.state, params)
        runtime = self.active.get(str(thread["id"]))
        turn_id = params.get("turnId")
        if runtime is None or (isinstance(turn_id, str) and turn_id != runtime.turn_id):
            raise FakeRpcError(-32600, "no matching active turn to interrupt")
        runtime.interrupt.set()
        return {}

    # ------------------------------------------------------------------
    # Handshake and shutdown
    # ------------------------------------------------------------------

    def _init_result(self) -> dict[str, Any]:
        windows = os.name == "nt"
        return {
            "userAgent": (
                f"harnessdeck/{self.version} (fake; x86_64) dumb "
                "(harnessdeck; 0.1.0)"
            ),
            "codexHome": os.environ.get("CODEX_HOME") or str(Path.home() / ".codex"),
            "platformFamily": "windows" if windows else "unix",
            "platformOs": "windows" if windows else sys.platform,
        }

    def _record_client_response(self, method: str | None, result: Any, error: Any) -> None:
        self.state.log_client_response(method, result=result, error=error)
        self.state.save()

    def _spawn(self, coroutine: Any) -> None:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._task_done)

    def _task_done(self, task: asyncio.Task[Any]) -> None:
        self._tasks.discard(task)
        if not task.cancelled():
            task.exception()

    async def _shutdown(self) -> None:
        self.state.save()
        tasks = [task for task in self._tasks if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()


__all__ = ["FakeCodexServer"]
