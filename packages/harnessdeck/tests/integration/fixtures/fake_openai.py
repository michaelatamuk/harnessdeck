"""Tiny local OpenAI-compatible server used by integration tests.

It supports just enough of ``/v1/chat/completions`` (streaming and
non-streaming) to exercise a real openJiuwen ReActAgent without external
network access or API credentials.
"""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class FakeOpenAIState:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        self.release_slow = threading.Event()


class _Handler(BaseHTTPRequestHandler):
    server_version = "FakeOpenAI/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    @property
    def state(self) -> FakeOpenAIState:
        return self.server.fake_state  # type: ignore[attr-defined]

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self._send_json(400, {"error": {"message": "invalid JSON", "type": "invalid_request_error"}})
            return
        if not isinstance(body, dict):
            self._send_json(400, {"error": {"message": "invalid body", "type": "invalid_request_error"}})
            return
        self.state.requests.append(body)
        self.state.headers.append({str(key): str(value) for key, value in self.headers.items()})
        messages = body.get("messages") or []
        last_user = self._last_user_text(messages)
        lowered = last_user.lower()
        has_tool_result = any(message.get("role") == "tool" for message in messages)
        tool_result_count = sum(
            1
            for message in messages
            if isinstance(message, dict) and message.get("role") == "tool"
        )
        last_tool_text = ""
        for message in reversed(messages):
            if isinstance(message, dict) and message.get("role") == "tool":
                last_tool_text = str(message.get("content", "")).lower()
                break

        if "please-fail" in lowered:
            self._send_json(
                400,
                {
                    "error": {
                        "message": "fake provider rejected the request",
                        "type": "invalid_request_error",
                        "code": "fake_bad_request",
                    }
                },
            )
            return
        if "auth-401" in lowered:
            self._send_json(
                401,
                {
                    "error": {
                        "message": "Incorrect API key provided",
                        "type": "authentication_error",
                        "code": "invalid_api_key",
                    }
                },
            )
            return
        if "auth-403" in lowered:
            self._send_json(
                403,
                {
                    "error": {
                        "message": "Access denied for this model",
                        "type": "permission_error",
                        "code": "model_access_denied",
                    }
                },
            )
            return
        if "rate-429" in lowered:
            self._send_json(
                429,
                {
                    "error": {
                        "message": "Rate limit reached, retry later",
                        "type": "rate_limit_error",
                        "code": "rate_limit_exceeded",
                    }
                },
            )
            return
        if "server-500" in lowered:
            self._send_json(
                500,
                {
                    "error": {
                        "message": "Upstream provider failure",
                        "type": "server_error",
                    }
                },
            )
            return

        has_steering = any("STEER-TARGET" in str(message.get("content", "")) for message in messages)
        wants_mcp = "mcp" in lowered
        wants_structured = "structured" in lowered and "no-structured-please" not in lowered
        structured_retry = "structured-retry" in lowered
        if "workspace-read" in lowered:
            kind = "tool_result" if has_tool_result else "workspace_read_tool"
        elif "workspace-write" in lowered:
            kind = "tool_result" if has_tool_result else "workspace_write_tool"
        elif "ask-user" in lowered:
            kind = "ask_user_result" if has_tool_result else "ask_user_tool"
        elif has_steering:
            kind = "steered"
        elif "no-structured-please" in lowered:
            kind = "text"
        elif wants_structured and (
            not has_tool_result or (structured_retry and tool_result_count == 1)
        ):
            kind = "structured_tool"
        elif wants_structured:
            kind = "structured_result"
        elif has_tool_result and any(
            token in last_tool_text for token in ("denied", "approval", "rejected")
        ):
            kind = "tool_denied"
        elif wants_mcp and has_tool_result:
            kind = "mcp_result"
        elif wants_mcp:
            kind = "mcp_tool"
        elif has_tool_result:
            kind = "tool_result"
        elif "slow" in lowered:
            kind = "slow"
        elif "tool" in lowered:
            kind = "tool"
        else:
            kind = "text"

        tool_name = self._pick_tool_name(body, default="add", prompt=lowered)
        add_args = self._add_args(last_user)
        structured_args: str | None = None
        if kind == "ask_user_tool":
            tool_name = self._pick_tool_name(body, default="ask_user", prompt="ask_user")
            structured_args = json.dumps(
                {
                    "questions": [
                        {
                            "header": "Color",
                            "question": "What color do you prefer?",
                            "options": [
                                {"label": "Blue", "description": "Blue option"},
                                {"label": "Green", "description": "Green option"},
                            ],
                        }
                    ]
                }
            )
        elif kind == "workspace_read_tool":
            tool_name = self._pick_tool_name(body, default="read_file", prompt="read_file")
            structured_args = json.dumps({"file_path": "hello.txt"})
        elif kind == "workspace_write_tool":
            tool_name = self._pick_tool_name(body, default="write_file", prompt="write_file")
            structured_args = json.dumps(
                {"file_path": "written.txt", "content": "hello from persistent agent"}
            )
        if kind == "structured_tool":
            if structured_retry and tool_result_count == 0:
                structured_args = json.dumps({"answer": "not-an-integer"})
            else:
                structured_args = json.dumps({"answer": 42})
        if body.get("stream"):
            self._send_stream(
                kind,
                tool_name=tool_name,
                add_args=add_args,
                structured_args=structured_args,
            )
        else:
            self._send_json(
                200,
                self._completion(
                    kind,
                    tool_name=tool_name,
                    add_args=add_args,
                    structured_args=structured_args,
                ),
            )

    @staticmethod
    def _add_args(prompt: str) -> tuple[int, int]:
        match = re.search(r"\badd\s+(\d+)\s+and\s+(\d+)", prompt, re.IGNORECASE)
        if match is None:
            return (1, 2)
        return (int(match.group(1)), int(match.group(2)))

    @staticmethod
    def _tool_arguments(tool_name: str, add_args: tuple[int, int]) -> str:
        if "explode" in tool_name.lower():
            return "{}"
        return json.dumps({"a": add_args[0], "b": add_args[1]})

    @staticmethod
    def _pick_tool_name(body: dict[str, Any], *, default: str, prompt: str = "") -> str:
        names: list[str] = []
        for tool in body.get("tools") or []:
            if not isinstance(tool, dict):
                continue
            function = tool.get("function") if isinstance(tool.get("function"), dict) else tool
            name = str(function.get("name", ""))
            if name:
                names.append(name)
        if "structured" in prompt:
            for name in names:
                if "structured" in name.lower():
                    return name
            return "structured_output"
        for keyword in ("explode", "blowup", "add"):
            if keyword in prompt:
                for name in names:
                    if keyword in name.lower():
                        return name
        for name in names:
            if "add" in name.lower():
                return name
        return default

    @staticmethod
    def _last_user_text(messages: list[Any]) -> str:
        for message in reversed(messages):
            if isinstance(message, dict) and message.get("role") == "user":
                content = message.get("content", "")
                if isinstance(content, list):
                    return " ".join(
                        str(part.get("text", ""))
                        for part in content
                        if isinstance(part, dict)
                    )
                return str(content)
        return ""

    @staticmethod
    def _usage() -> dict[str, int]:
        return {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}

    def _chunk(
        self,
        delta: dict[str, Any],
        finish_reason: str | None = None,
        usage: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": "chatcmpl-fake",
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": "fake-model",
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
        }
        if usage is not None:
            payload["usage"] = usage
        return payload

    def _completion(
        self,
        kind: str,
        *,
        tool_name: str = "add",
        add_args: tuple[int, int] = (1, 2),
        structured_args: str | None = None,
    ) -> dict[str, Any]:
        arguments = (
            structured_args
            if structured_args is not None
            else self._tool_arguments(tool_name, add_args)
        )
        total = add_args[0] + add_args[1]
        if kind == "structured_tool":
            message: dict[str, Any] = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_structured_1",
                        "type": "function",
                        "function": {"name": tool_name, "arguments": arguments},
                    }
                ],
            }
            finish_reason = "tool_calls"
        elif kind == "structured_result":
            message = {"role": "assistant", "content": '{"answer": 42}'}
            finish_reason = "stop"
        elif kind in {
            "tool",
            "ask_user_tool",
            "workspace_read_tool",
            "workspace_write_tool",
        }:
            message: dict[str, Any] = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": tool_name, "arguments": arguments},
                    }
                ],
            }
            finish_reason = "tool_calls"
        elif kind == "mcp_tool":
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_mcp_1",
                        "type": "function",
                        "function": {"name": tool_name, "arguments": arguments},
                    }
                ],
            }
            finish_reason = "tool_calls"
        elif kind == "mcp_result":
            message = {"role": "assistant", "content": f"MCP answer is {total}."}
            finish_reason = "stop"
        elif kind == "tool_result":
            message = {"role": "assistant", "content": f"The answer is {total}."}
            finish_reason = "stop"
        elif kind == "ask_user_result":
            message = {"role": "assistant", "content": "User input received."}
            finish_reason = "stop"
        elif kind == "tool_denied":
            message = {"role": "assistant", "content": "The tool call was denied."}
            finish_reason = "stop"
        elif kind == "steered":
            message = {"role": "assistant", "content": "Steered answer."}
            finish_reason = "stop"
        else:
            message = {"role": "assistant", "content": "Hello from fake!"}
            finish_reason = "stop"
        return {
            "id": "chatcmpl-fake",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": "fake-model",
            "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
            "usage": self._usage(),
        }

    def _write_sse(self, payload: dict[str, Any] | str) -> None:
        data = payload if isinstance(payload, str) else json.dumps(payload)
        self.wfile.write(f"data: {data}\n\n".encode())
        self.wfile.flush()

    def _send_stream(
        self,
        kind: str,
        *,
        tool_name: str = "add",
        add_args: tuple[int, int] = (1, 2),
        structured_args: str | None = None,
    ) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        arguments = (
            structured_args
            if structured_args is not None
            else self._tool_arguments(tool_name, add_args)
        )
        split_at = arguments.index(",") + 1 if "," in arguments else len(arguments)
        total = add_args[0] + add_args[1]
        try:
            if kind == "text":
                self._write_sse(self._chunk({"role": "assistant", "content": "Hello "}))
                self._write_sse(self._chunk({"content": "from fake!"}))
                self._write_sse(self._chunk({}, "stop", self._usage()))
            elif kind == "structured_tool":
                self._write_sse(
                    self._chunk(
                        {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_structured_1",
                                    "type": "function",
                                    "function": {"name": tool_name, "arguments": arguments},
                                }
                            ],
                        }
                    )
                )
                self._write_sse(self._chunk({}, "tool_calls", self._usage()))
            elif kind == "structured_result":
                self._write_sse(
                    self._chunk({"role": "assistant", "content": '{"answer": 42}'})
                )
                self._write_sse(self._chunk({}, "stop", self._usage()))
            elif kind in {
                "tool",
                "ask_user_tool",
                "workspace_read_tool",
                "workspace_write_tool",
            }:
                self._write_sse(
                    self._chunk(
                        {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": tool_name,
                                        "arguments": arguments[:split_at],
                                    },
                                }
                            ],
                        }
                    )
                )
                self._write_sse(
                    self._chunk(
                        {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": arguments[split_at:]}}
                            ]
                        }
                    )
                )
                self._write_sse(self._chunk({}, "tool_calls", self._usage()))
            elif kind == "mcp_tool":
                self._write_sse(
                    self._chunk(
                        {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_mcp_1",
                                    "type": "function",
                                    "function": {"name": tool_name, "arguments": arguments},
                                }
                            ],
                        }
                    )
                )
                self._write_sse(self._chunk({}, "tool_calls", self._usage()))
            elif kind == "mcp_result":
                self._write_sse(self._chunk({"role": "assistant", "content": f"MCP answer is {total}."}))
                self._write_sse(self._chunk({}, "stop", self._usage()))
            elif kind == "tool_result":
                self._write_sse(self._chunk({"role": "assistant", "content": f"The answer is {total}."}))
                self._write_sse(self._chunk({}, "stop", self._usage()))
            elif kind == "ask_user_result":
                self._write_sse(
                    self._chunk({"role": "assistant", "content": "User input received."})
                )
                self._write_sse(self._chunk({}, "stop", self._usage()))
            elif kind == "tool_denied":
                self._write_sse(
                    self._chunk({"role": "assistant", "content": "The tool call was denied."})
                )
                self._write_sse(self._chunk({}, "stop", self._usage()))
            elif kind == "steered":
                self._write_sse(self._chunk({"role": "assistant", "content": "Steered answer."}))
                self._write_sse(self._chunk({}, "stop", self._usage()))
            elif kind == "slow":
                self._write_sse(self._chunk({"role": "assistant", "content": "working "}))
                # Block until the test releases us or the client has long gone.
                self.state.release_slow.wait(timeout=15)
                self._write_sse(self._chunk({"content": "done"}))
                self._write_sse(self._chunk({}, "stop", self._usage()))
            self._write_sse("[DONE]")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], state: FakeOpenAIState) -> None:
        super().__init__(address, _Handler)
        self.fake_state = state


class FakeOpenAIServer:
    """Context manager exposing an OpenAI-compatible base URL on localhost."""

    def __init__(self, *, ssl_certfile: str | None = None, ssl_keyfile: str | None = None) -> None:
        self.state = FakeOpenAIState()
        self.checkpoint_db = ""
        self._ssl_certfile = ssl_certfile
        self._ssl_keyfile = ssl_keyfile
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("server is not started")
        host, port = self._server.server_address[:2]
        scheme = "https" if self._ssl_certfile else "http"
        return f"{scheme}://{host}:{port}/v1"

    def __enter__(self) -> FakeOpenAIServer:
        self._server = _Server(("127.0.0.1", 0), self.state)
        if self._ssl_certfile is not None:
            import ssl

            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certfile=self._ssl_certfile, keyfile=self._ssl_keyfile)
            self._server.socket = context.wrap_socket(self._server.socket, server_side=True)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        self._thread.start()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.state.release_slow.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
