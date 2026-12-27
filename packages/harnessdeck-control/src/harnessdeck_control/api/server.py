"""Stdlib HTTP API and static dashboard server for HarnessDeck Control."""

from __future__ import annotations

import asyncio
import hmac
import json
import threading
from collections.abc import Coroutine
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import parse_qs, unquote, urlsplit

from .. import __version__
from ..domain import (
    ApprovalRecord,
    ApprovalStatus,
    ConflictError,
    ControlError,
    EventRecord,
    NotFoundError,
    Task,
    TaskRequest,
    ValidationError,
)
from ..service import ControlService

T = TypeVar("T")
_MAX_BODY_BYTES = 1_048_576
_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _task_dict(task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "prompt": task.prompt,
        "harness": task.harness,
        "workspace": task.workspace,
        "instructions": task.instructions,
        "status": task.status.value,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "result_text": task.result_text,
        "error_code": task.error_code,
        "error_message": task.error_message,
        "native_session_id": task.native_session_id,
        "checkpoint_saved": task.checkpoint_saved,
        "total_tokens": task.total_tokens,
        "cost_micros": task.cost_micros,
        "currency": task.currency,
        "duration_ms": task.duration_ms,
    }


def _approval_dict(record: ApprovalRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "task_id": record.task_id,
        "request_id": record.request_id,
        "tool_name": record.tool_name,
        "arguments": dict(record.arguments),
        "reason": record.reason,
        "status": record.status.value,
        "created_at": record.created_at,
        "resolved_at": record.resolved_at,
        "resolution_reason": record.resolution_reason,
    }


def _event_dict(record: EventRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "task_id": record.task_id,
        "type": record.type,
        "message": record.message,
        "data": dict(record.data),
        "created_at": record.created_at,
    }


class ControlServer:
    """Run the Control async service and an HTTP API + dashboard in background threads."""

    def __init__(
        self,
        *,
        db_path: str | Path,
        service: ControlService | None = None,
        host: str = "127.0.0.1",
        port: int = 8765,
        token: str | None = None,
        workers: int = 2,
    ) -> None:
        token_value = token.strip() if isinstance(token, str) and token.strip() else None
        if host.strip().lower() not in _LOOPBACK_HOSTS and token_value is None:
            raise ValidationError(
                "binding Control to a non-loopback host requires --token "
                "(or HARNESSDECK_CONTROL_TOKEN)"
            )
        self.service = (
            service if service is not None else ControlService(db_path, workers=workers)
        )
        self.host = host
        self._requested_port = port
        self.port: int = port
        self._token = token_value
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None
        self._httpd: _ControlHTTPServer | None = None
        self._http_thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def auth_required(self) -> bool:
        return self._token is not None

    def is_authorized(self, authorization: str | None) -> bool:
        """Check an Authorization header against the configured bearer token."""

        token = self._token
        if token is None:
            return True
        if not authorization:
            return False
        scheme, _, value = authorization.partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(value.strip(), token)

    def start(self) -> ControlServer:
        """Start the async service, HTTP API, and dashboard."""

        if self._loop is not None:
            return self
        loop = asyncio.new_event_loop()
        self._loop = loop
        self._loop_thread = threading.Thread(
            target=self._run_loop,
            args=(loop,),
            name="harnessdeck-control-loop",
            daemon=True,
        )
        self._loop_thread.start()
        self.call(self.service.start())
        httpd = _ControlHTTPServer((self.host, self._requested_port), _ControlRequestHandler)
        httpd.control_server = self
        self._httpd = httpd
        self.port = int(httpd.server_address[1])
        self._http_thread = threading.Thread(
            target=httpd.serve_forever,
            name="harnessdeck-control-http",
            daemon=True,
        )
        self._http_thread.start()
        return self

    def stop(self) -> None:
        """Stop the HTTP server, worker, and event loop."""

        httpd = self._httpd
        self._httpd = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if self._http_thread is not None:
            self._http_thread.join(timeout=5)
            self._http_thread = None
        loop = self._loop
        if loop is not None:
            with suppress(Exception):
                self.call(self.service.stop())
            loop.call_soon_threadsafe(loop.stop)
            if self._loop_thread is not None:
                self._loop_thread.join(timeout=5)
                self._loop_thread = None
            with suppress(Exception):
                loop.close()
            self._loop = None

    def __enter__(self) -> ControlServer:
        return self.start()

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.stop()

    @staticmethod
    def _run_loop(loop: asyncio.AbstractEventLoop) -> None:
        asyncio.set_event_loop(loop)
        loop.run_forever()

    def call(self, coroutine: Coroutine[Any, Any, T], timeout: float = 30.0) -> T:
        """Run one coroutine on the service event loop and return its result."""

        loop = self._loop
        if loop is None:
            raise RuntimeError("ControlServer is not started")
        future = asyncio.run_coroutine_threadsafe(coroutine, loop)
        return future.result(timeout=timeout)


class _ControlHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True
    control_server: ControlServer


class _ControlRequestHandler(BaseHTTPRequestHandler):
    server: _ControlHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        return

    @property
    def control(self) -> ControlServer:
        return self.server.control_server

    def do_GET(self) -> None:
        try:
            path = urlsplit(self.path).path
            if path.startswith("/api/") and not self.control.is_authorized(
                self.headers.get("Authorization")
            ):
                self._send_json(
                    401,
                    {"error": "API token required"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
                return
            self._handle_get()
        except NotFoundError as exc:
            self._send_json(404, {"error": str(exc)})
        except (ValidationError, ValueError) as exc:
            self._send_json(400, {"error": str(exc)})
        except ConflictError as exc:
            self._send_json(409, {"error": str(exc)})
        except ControlError as exc:
            self._send_json(400, {"error": str(exc)})
        except Exception:
            self._send_json(500, {"error": "internal error"})

    def do_POST(self) -> None:
        try:
            path = urlsplit(self.path).path
            if path.startswith("/api/") and not self.control.is_authorized(
                self.headers.get("Authorization")
            ):
                self._send_json(
                    401,
                    {"error": "API token required"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
                return
            self._handle_post()
        except NotFoundError as exc:
            self._send_json(404, {"error": str(exc)})
        except (ValidationError, ValueError) as exc:
            self._send_json(400, {"error": str(exc)})
        except ConflictError as exc:
            self._send_json(409, {"error": str(exc)})
        except ControlError as exc:
            self._send_json(400, {"error": str(exc)})
        except Exception:
            self._send_json(500, {"error": "internal error"})

    # ------------------------------------------------------------------
    # GET
    # ------------------------------------------------------------------

    def _handle_get(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path in {"/", "/index.html"}:
            self._send_static("index.html", "text/html; charset=utf-8")
            return
        if path == "/app.js":
            self._send_static("app.js", "text/javascript; charset=utf-8")
            return
        if path == "/style.css":
            self._send_static("style.css", "text/css; charset=utf-8")
            return
        if path == "/api/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "service": "harnessdeck-control",
                    "version": __version__,
                    "workers": self.control.service.workers,
                },
            )
            return
        if path == "/api/harnesses":
            self._send_json(200, {"harnesses": list(self.control.service.harnesses())})
            return
        if path == "/api/tasks":
            limit = _query_int(query, "limit", default=200, minimum=1, maximum=1000)
            tasks = [_task_dict(task) for task in self.control.service.list_tasks(limit=limit)]
            self._send_json(200, {"tasks": tasks})
            return
        if path.startswith("/api/tasks/"):
            parts = _path_parts(path)
            if len(parts) == 3:
                task = self.control.service.get_task(parts[2])
                events = [
                    _event_dict(event)
                    for event in self.control.service.list_events(task_id=task.id, limit=500)
                ]
                approvals = [
                    _approval_dict(approval)
                    for approval in self.control.service.list_approvals(task_id=task.id)
                ]
                self._send_json(
                    200,
                    {**_task_dict(task), "events": events, "approvals": approvals},
                )
                return
        if path == "/api/approvals":
            status_raw = _query_one(query, "status")
            status = ApprovalStatus(status_raw) if status_raw else None
            task_id = _query_one(query, "task_id")
            approvals = [
                _approval_dict(approval)
                for approval in self.control.service.list_approvals(status=status, task_id=task_id)
            ]
            self._send_json(200, {"approvals": approvals})
            return
        if path == "/api/events":
            task_id = _query_one(query, "task_id")
            after_id = _query_int(query, "after_id", default=0, minimum=0, maximum=10**12)
            limit = _query_int(query, "limit", default=500, minimum=1, maximum=1000)
            events = [
                _event_dict(event)
                for event in self.control.service.list_events(
                    task_id=task_id, after_id=after_id, limit=limit
                )
            ]
            self._send_json(200, {"events": events})
            return
        raise NotFoundError(f"not found: {path}")

    # ------------------------------------------------------------------
    # POST
    # ------------------------------------------------------------------

    def _handle_post(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/tasks":
            payload = self._read_json_object()
            allowed = {"prompt", "harness", "workspace", "instructions", "title"}
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown task fields: {', '.join(unknown)}")
            request = TaskRequest(
                prompt=_required_string(payload, "prompt"),
                harness=_optional_string(payload, "harness", "mock"),
                workspace=_optional_string(payload, "workspace", "."),
                instructions=_optional_string(payload, "instructions", ""),
                title=_optional_string(payload, "title", ""),
            )
            task = self.control.call(self.control.service.submit(request))
            self._send_json(201, _task_dict(task))
            return
        parts = _path_parts(path)
        if len(parts) == 4 and parts[:2] == ["api", "tasks"] and parts[3] == "resume":
            payload = self._read_json_object()
            allowed = {"prompt"}
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown resume fields: {', '.join(unknown)}")
            prompt = payload.get("prompt")
            if prompt is not None and not isinstance(prompt, str):
                raise ValidationError("prompt must be a string")
            task = self.control.call(self.control.service.resume_task(parts[2], prompt))
            self._send_json(200, _task_dict(task))
            return
        if len(parts) == 4 and parts[:2] == ["api", "tasks"] and parts[3] == "cancel":
            task = self.control.call(self.control.service.cancel_task(parts[2]))
            self._send_json(200, _task_dict(task))
            return
        if len(parts) == 4 and parts[:2] == ["api", "approvals"] and parts[3] == "resolve":
            payload = self._read_json_object()
            allowed = {"approved", "reason"}
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown approval fields: {', '.join(unknown)}")
            approved = payload.get("approved")
            if not isinstance(approved, bool):
                raise ValidationError("approved must be a boolean")
            reason = payload.get("reason")
            if reason is not None and not isinstance(reason, str):
                raise ValidationError("reason must be a string")
            approval = self.control.call(
                self.control.service.resolve_approval(parts[2], approved=approved, reason=reason)
            )
            self._send_json(200, _approval_dict(approval))
            return
        raise NotFoundError(f"not found: {path}")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _read_json_object(self) -> dict[str, Any]:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return {}
        try:
            length = int(raw_length)
        except ValueError:
            raise ValidationError("invalid Content-Length") from None
        if length < 0 or length > _MAX_BODY_BYTES:
            raise ValidationError("request body is too large")
        body = self.rfile.read(length) if length > 0 else b""
        if not body:
            return {}
        try:
            value = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValidationError("request body must be valid JSON") from None
        if not isinstance(value, dict):
            raise ValidationError("request body must be a JSON object")
        return value

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, filename: str, content_type: str) -> None:
        path = _WEB_DIR / filename
        if not path.is_file():
            raise NotFoundError("dashboard asset not found")
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def _path_parts(path: str) -> list[str]:
    return [unquote(part) for part in path.strip("/").split("/") if part]


def _query_one(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    value = values[0].strip()
    return value or None


def _query_int(
    query: dict[str, list[str]],
    key: str,
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    raw = _query_one(query, key)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValidationError(f"{key} must be an integer") from None
    if value < minimum or value > maximum:
        raise ValidationError(f"{key} must be between {minimum} and {maximum}")
    return value


def _required_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{key} must be a non-empty string")
    return value.strip()


def _optional_string(payload: dict[str, Any], key: str, default: str) -> str:
    value = payload.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{key} must be a string")
    return value.strip()


__all__ = ["ControlServer"]
