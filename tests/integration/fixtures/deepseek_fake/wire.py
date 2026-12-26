"""JSONL stdio wire and server-request plumbing for the fake DSH runtime."""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from collections.abc import AsyncIterator, Callable, Mapping
from typing import Any


class FakeRpcError(Exception):
    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class FakeWire:
    """Read newline-delimited JSON from stdin and write JSON-RPC frames to stdout."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._pending: dict[str, asyncio.Future[Any]] = {}
        self._pending_methods: dict[str, str] = {}
        self._next_id = 0
        self._write_lock = asyncio.Lock()
        self._on_client_response: Callable[[str | None, Any, Any], None] | None = None

    def set_response_observer(
        self, callback: Callable[[str | None, Any, Any], None]
    ) -> None:
        self._on_client_response = callback

    def start_reader(self) -> None:
        loop = asyncio.get_running_loop()
        self.loop = loop

        def _read() -> None:
            try:
                for raw in sys.stdin.buffer:
                    loop.call_soon_threadsafe(self.queue.put_nowait, raw)
            finally:
                loop.call_soon_threadsafe(self.queue.put_nowait, None)

        threading.Thread(target=_read, daemon=True, name="dsh-fake-stdin").start()

    def stop(self) -> None:
        self.queue.put_nowait(None)

    async def messages(self) -> AsyncIterator[dict[str, Any]]:
        while True:
            raw = await self.queue.get()
            if raw is None:
                return
            try:
                message = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if isinstance(message, dict):
                yield message

    async def send(self, payload: Mapping[str, Any]) -> None:
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        async with self._write_lock:
            sys.stdout.buffer.write(line.encode("utf-8"))
            sys.stdout.buffer.flush()

    async def notify(self, method: str, params: Mapping[str, Any]) -> None:
        await self.send({"jsonrpc": "2.0", "method": method, "params": dict(params)})

    async def request(self, method: str, params: Mapping[str, Any]) -> Any:
        self._next_id += 1
        request_id = f"srv-{self._next_id}"
        loop = self.loop or asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        self._pending[request_id] = future
        self._pending_methods[request_id] = method
        await self.send(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": dict(params)}
        )
        try:
            return await future
        finally:
            self._pending.pop(request_id, None)
            self._pending_methods.pop(request_id, None)

    def resolve_client_response(self, message: Mapping[str, Any]) -> bool:
        request_id = message.get("id")
        if not isinstance(request_id, str) or request_id not in self._pending:
            return False
        future = self._pending.get(request_id)
        method = self._pending_methods.get(request_id)
        if future is None or future.done():
            return True
        error = message.get("error")
        result = message.get("result")
        if self._on_client_response is not None:
            self._on_client_response(method, result, error)
        if isinstance(error, Mapping):
            future.set_exception(
                FakeRpcError(
                    int(error.get("code", -32000)),
                    str(error.get("message", "fake client request failed")),
                    error.get("data"),
                )
            )
        else:
            future.set_result(result)
        return True


__all__ = ["FakeRpcError", "FakeWire"]
