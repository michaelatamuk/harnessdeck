"""JSON-RPC 2.0 over stdio transport for ACP agents."""

from __future__ import annotations

import asyncio
import json
import os
from collections import deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import suppress
from typing import Any

from ..support.constants import STDIO_LIMIT
from ..support.serialization import safe_error_message
from .process_tree import kill_process_tree


class AcpRpcError(Exception):
    """JSON-RPC error, timeout, or transport failure from an ACP agent."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class AcpRpcProcess:
    """Own one ACP agent subprocess and its newline-delimited JSON-RPC 2.0 wire."""

    def __init__(
        self,
        command: Sequence[str],
        *,
        cwd: str,
        env: Mapping[str, str],
        request_timeout_s: float,
        close_timeout_s: float,
        on_notification: Callable[[str, Mapping[str, Any]], Awaitable[None]],
        on_request: Callable[[str, Mapping[str, Any]], Awaitable[Any]],
    ) -> None:
        self._command = list(command)
        self._cwd = cwd
        self._env = dict(env)
        self._request_timeout_s = request_timeout_s
        self._close_timeout_s = close_timeout_s
        self._on_notification = on_notification
        self._on_request = on_request
        self._process: asyncio.subprocess.Process | None = None
        self._stdout_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._request_tasks: set[asyncio.Task[None]] = set()
        self._pending: dict[str, asyncio.Future[Any]] = {}
        self._write_lock = asyncio.Lock()
        self._next_id = 1
        self._started = False
        self._closing = False
        self._stderr_tail: deque[str] = deque(maxlen=60)

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None else None

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def start(self) -> None:
        kwargs: dict[str, Any] = {}
        if os.name != "nt":
            kwargs["start_new_session"] = True
        self._process = await asyncio.create_subprocess_exec(
            *self._command,
            cwd=self._cwd,
            env=self._env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=STDIO_LIMIT,
            **kwargs,
        )
        self._started = True
        self._stdout_task = asyncio.create_task(self._read_stdout(), name="acp-stdout")
        self._stderr_task = asyncio.create_task(self._read_stderr(), name="acp-stderr")

    async def request(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
        use_default_timeout: bool = True,
    ) -> Any:
        if self._process is None or self._process.returncode is not None:
            raise AcpRpcError(-32000, "acp agent is not running")
        request_id = f"hd-{self._next_id}"
        self._next_id += 1
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        effective_timeout = timeout
        if effective_timeout is None and use_default_timeout:
            effective_timeout = self._request_timeout_s
        try:
            message: dict[str, Any] = {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
            }
            if params is not None:
                message["params"] = dict(params)
            await self._write(message)
            try:
                if effective_timeout is None:
                    return await future
                return await asyncio.wait_for(future, timeout=effective_timeout)
            except TimeoutError:
                raise AcpRpcError(-32001, f"acp agent request timed out: {method}") from None
        finally:
            self._pending.pop(request_id, None)

    async def notify(self, method: str, params: Mapping[str, Any] | None = None) -> None:
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = dict(params)
        await self._write(message)

    async def send_response(self, request_id: Any, result: Any) -> None:
        await self._write({"jsonrpc": "2.0", "id": request_id, "result": result})

    async def send_error(
        self, request_id: Any, code: int, message: str, data: Any = None
    ) -> None:
        error: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            error["data"] = data
        await self._write({"jsonrpc": "2.0", "id": request_id, "error": error})

    async def _write(self, payload: Mapping[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            raise AcpRpcError(-32000, "acp agent stdin is unavailable")
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        data = line.encode("utf-8")
        async with self._write_lock:
            try:
                process.stdin.write(data)
                await process.stdin.drain()
            except (BrokenPipeError, ConnectionResetError, OSError) as exc:
                raise AcpRpcError(
                    -32000, f"acp agent stdin is closed: {type(exc).__name__}"
                ) from None

    async def _read_stdout(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        failure: AcpRpcError | None = None
        while True:
            try:
                raw = await process.stdout.readline()
            except asyncio.CancelledError:
                raise
            except (ValueError, asyncio.LimitOverrunError):
                failure = AcpRpcError(-32003, "acp agent message exceeded the maximum line size")
                break
            except Exception:
                break
            if not raw:
                break
            try:
                message = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            await self._dispatch(message)
        if self._closing:
            return
        error = failure or AcpRpcError(
            -32000,
            f"acp agent exited: {self.stderr_tail() or 'no stderr'}",
        )
        self._fail_pending(error)

    async def _dispatch(self, message: Mapping[str, Any]) -> None:
        if "id" in message and ("result" in message or "error" in message):
            future = self._pending.pop(str(message["id"]), None)
            if future is None or future.done():
                return
            error = message.get("error")
            if isinstance(error, Mapping):
                raw_code = error.get("code")
                code = raw_code if isinstance(raw_code, int) and not isinstance(raw_code, bool) else -32000
                future.set_exception(
                    AcpRpcError(
                        code,
                        str(error.get("message", "acp agent error")),
                        error.get("data"),
                    )
                )
            else:
                future.set_result(message.get("result"))
            return
        method = message.get("method")
        if not isinstance(method, str):
            return
        raw_params = message.get("params")
        params: Mapping[str, Any] = raw_params if isinstance(raw_params, Mapping) else {}
        if "id" in message:
            task = asyncio.create_task(self._handle_request(message["id"], method, params))
            self._request_tasks.add(task)
            task.add_done_callback(self._request_tasks.discard)
            return
        try:
            await self._on_notification(method, params)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Notification handler failures are recorded by the connection layer;
            # the transport reader must keep serving responses and server requests.
            pass

    async def _handle_request(
        self, request_id: Any, method: str, params: Mapping[str, Any]
    ) -> None:
        try:
            result = await self._on_request(method, params)
        except AcpRpcError as exc:
            with suppress(Exception):
                await self.send_error(request_id, exc.code, safe_error_message(exc.message), exc.data)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            with suppress(Exception):
                await self.send_error(request_id, -32603, safe_error_message(exc))
        else:
            with suppress(Exception):
                await self.send_response(request_id, result)

    async def _read_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        while True:
            try:
                raw = await process.stderr.readline()
            except asyncio.CancelledError:
                raise
            except Exception:
                break
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace").rstrip()
            if line:
                self._stderr_tail.append(line)

    def stderr_tail(self) -> str:
        return safe_error_message(" | ".join(self._stderr_tail)) if self._stderr_tail else ""

    def _fail_pending(self, error: AcpRpcError) -> None:
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(error)
        self._pending.clear()

    async def close(self) -> None:
        """Close stdin, wait briefly for a clean exit, then kill the process tree."""

        if not self._started and self._process is None:
            return
        self._closing = True
        process = self._process
        self._process = None
        if process is not None:
            if process.stdin is not None:
                with suppress(Exception):
                    process.stdin.close()
                    await process.stdin.wait_closed()
            if process.returncode is None:
                try:
                    await asyncio.wait_for(process.wait(), timeout=self._close_timeout_s)
                except TimeoutError:
                    await kill_process_tree(process, force=True)
        await self._finish_tasks()
        self._fail_pending(AcpRpcError(-32000, "acp agent closed"))

    async def abort(self) -> None:
        """Kill the ACP agent process tree immediately."""

        if not self._started and self._process is None:
            return
        self._closing = True
        process = self._process
        self._process = None
        if process is not None:
            if process.stdin is not None:
                with suppress(Exception):
                    process.stdin.close()
            await kill_process_tree(process, force=True)
        await self._finish_tasks()
        self._fail_pending(AcpRpcError(-32000, "acp agent aborted"))

    async def _finish_tasks(self) -> None:
        tasks = [
            task
            for task in [self._stdout_task, self._stderr_task, *self._request_tasks]
            if task is not None and not task.done()
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._stdout_task = None
        self._stderr_task = None
        self._request_tasks.clear()


__all__ = ["AcpRpcError", "AcpRpcProcess"]
