"""Stdlib HTTP API and static dashboard server for HarnessDeck Control."""

from __future__ import annotations

import asyncio
import hmac
import json
import queue
import threading
from collections.abc import Coroutine, Mapping, Sequence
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
    DeliveryRecord,
    DeliveryStatus,
    EventRecord,
    NotFoundError,
    Schedule,
    ScheduleRequest,
    Task,
    TaskRequest,
    ValidationError,
    Webhook,
    WebhookRequest,
    mcp_servers_to_dicts,
    skills_to_dicts,
)
from ..plugins import ControlPlugin, ControlProfile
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
        "priority": task.priority,
        "attempt": task.attempt,
        "max_attempts": task.max_attempts,
        "skills": skills_to_dicts(task.skills),
        "mcp_servers": mcp_servers_to_dicts(task.mcp_servers),
        "total_tokens": task.total_tokens,
        "cost_micros": task.cost_micros,
        "currency": task.currency,
        "duration_ms": task.duration_ms,
        "owner": task.owner,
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
        "attempt": record.attempt,
        "action_fingerprint": record.action_fingerprint,
    }


def _delivery_dict(record: DeliveryRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "task_id": record.task_id,
        "kind": record.kind,
        "status": record.status.value,
        "attempt": record.attempt,
        "payload": dict(record.payload),
        "created_at": record.created_at,
        "delivered_at": record.delivered_at,
        "receipt": record.receipt,
        "failure_reason": record.failure_reason,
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


def _schedule_dict(schedule: Schedule) -> dict[str, Any]:
    return {
        "id": schedule.id,
        "name": schedule.name,
        "prompt": schedule.prompt,
        "harness": schedule.harness,
        "workspace": schedule.workspace,
        "instructions": schedule.instructions,
        "interval_seconds": schedule.interval_seconds,
        "enabled": schedule.enabled,
        "next_run_at": schedule.next_run_at,
        "created_at": schedule.created_at,
        "updated_at": schedule.updated_at,
        "last_run_at": schedule.last_run_at,
        "last_task_id": schedule.last_task_id,
        "owner": schedule.owner,
    }


def _webhook_dict(webhook: Webhook) -> dict[str, Any]:
    return {
        "id": webhook.id,
        "name": webhook.name,
        "prompt": webhook.prompt,
        "harness": webhook.harness,
        "workspace": webhook.workspace,
        "instructions": webhook.instructions,
        "enabled": webhook.enabled,
        "created_at": webhook.created_at,
        "updated_at": webhook.updated_at,
        "last_triggered_at": webhook.last_triggered_at,
        "last_task_id": webhook.last_task_id,
        "hook_path": f"/api/hooks/{webhook.id}",
        "owner": webhook.owner,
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
        tokens: Mapping[str, str] | None = None,
        workers: int = 2,
        profile: ControlProfile | None = None,
        plugins: Sequence[ControlPlugin] = (),
    ) -> None:
        token_value = token.strip() if isinstance(token, str) and token.strip() else None
        tokens_value: dict[str, str] = {}
        if tokens is not None:
            if not isinstance(tokens, Mapping):
                raise ValidationError("tokens must be a mapping of owner to bearer token")
            seen_tokens: set[str] = set()
            for raw_owner, raw_token in tokens.items():
                if not isinstance(raw_owner, str) or not raw_owner.strip():
                    raise ValidationError("token owner must be a non-empty string")
                if not isinstance(raw_token, str) or not raw_token.strip():
                    raise ValidationError("token must be a non-empty string")
                owner = raw_owner.strip()
                token_text = raw_token.strip()
                if owner in tokens_value:
                    raise ValidationError(f"duplicate token owner: {owner!r}")
                if token_text in seen_tokens:
                    raise ValidationError("duplicate token value for different owners")
                seen_tokens.add(token_text)
                tokens_value[owner] = token_text
        if token_value is not None and tokens_value:
            raise ValidationError("pass either token or tokens, not both")
        if (
            host.strip().lower() not in _LOOPBACK_HOSTS
            and token_value is None
            and not tokens_value
        ):
            raise ValidationError(
                "binding Control to a non-loopback host requires --token "
                "(or --token-owner / HARNESSDECK_CONTROL_TOKEN)"
            )
        self.service = (
            service
            if service is not None
            else ControlService(
                db_path,
                workers=workers,
                profile=profile,
                plugins=plugins,
            )
        )
        self.host = host
        self._requested_port = port
        self.port: int = port
        self._token = token_value
        self._tokens = tokens_value
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None
        self._httpd: _ControlHTTPServer | None = None
        self._http_thread: threading.Thread | None = None
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()
        self._subscribers_lock = threading.Lock()
        self._running = False

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def auth_required(self) -> bool:
        return self._token is not None or bool(self._tokens)

    @property
    def running(self) -> bool:
        return self._running

    def subscribe_events(self) -> queue.Queue[dict[str, Any]]:
        subscriber: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1000)
        with self._subscribers_lock:
            self._subscribers.add(subscriber)
        return subscriber

    def unsubscribe_events(self, subscriber: queue.Queue[dict[str, Any]]) -> None:
        with self._subscribers_lock:
            self._subscribers.discard(subscriber)

    def _broadcast_event(self, event: EventRecord) -> None:
        payload = _event_dict(event)
        with self._subscribers_lock:
            subscribers = list(self._subscribers)
        for subscriber in subscribers:
            with suppress(queue.Full):
                subscriber.put_nowait(payload)

    def principal_for(self, authorization: str | None) -> str | None:
        """Return the owner principal for an Authorization header, or None."""

        if self._token is None and not self._tokens:
            return "local"
        if not authorization:
            return None
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() != "bearer":
            return None
        candidate = value.strip()
        if not candidate:
            return None
        if self._token is not None:
            return "local" if hmac.compare_digest(candidate, self._token) else None
        matched: str | None = None
        for owner, expected in self._tokens.items():
            if hmac.compare_digest(candidate, expected):
                matched = owner
        return matched

    def is_authorized(self, authorization: str | None) -> bool:
        """Check an Authorization header against the configured bearer token(s)."""

        return self.principal_for(authorization) is not None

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
        self.service.add_event_listener(self._broadcast_event)
        httpd = _ControlHTTPServer((self.host, self._requested_port), _ControlRequestHandler)
        httpd.control_server = self
        self._httpd = httpd
        self.port = int(httpd.server_address[1])
        self._running = True
        self._http_thread = threading.Thread(
            target=httpd.serve_forever,
            name="harnessdeck-control-http",
            daemon=True,
        )
        self._http_thread.start()
        return self

    def stop(self) -> None:
        """Stop the HTTP server, worker, and event loop."""

        self._running = False
        self.service.remove_event_listener(self._broadcast_event)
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

    def _authorize(self, path: str) -> bool:
        principal = self.control.principal_for(self.headers.get("Authorization"))
        self._owner = principal or "local"
        if path.startswith("/api/") and principal is None:
            self._send_json(
                401,
                {"error": "API token required"},
                headers={"WWW-Authenticate": "Bearer"},
            )
            return False
        return True

    def do_GET(self) -> None:
        try:
            path = urlsplit(self.path).path
            if not self._authorize(path):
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
            if not self._authorize(path):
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

    def do_DELETE(self) -> None:
        try:
            path = urlsplit(self.path).path
            if not self._authorize(path):
                return
            self._handle_delete()
        except NotFoundError as exc:
            self._send_json(404, {"error": str(exc)})
        except ConflictError as exc:
            self._send_json(409, {"error": str(exc)})
        except (ValidationError, ValueError) as exc:
            self._send_json(400, {"error": str(exc)})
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
        owner = self._owner
        if path == "/api/tasks":
            limit = _query_int(query, "limit", default=200, minimum=1, maximum=1000)
            tasks = [
                _task_dict(task)
                for task in self.control.service.list_tasks(limit=limit, owner=owner)
            ]
            self._send_json(200, {"tasks": tasks})
            return
        if path.startswith("/api/tasks/"):
            parts = _path_parts(path)
            if len(parts) == 3:
                task = self.control.service.get_task(parts[2], owner=owner)
                events = [
                    _event_dict(event)
                    for event in self.control.service.list_events(
                        task_id=task.id, limit=500, owner=owner
                    )
                ]
                approvals = [
                    _approval_dict(approval)
                    for approval in self.control.service.list_approvals(
                        task_id=task.id, owner=owner
                    )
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
                for approval in self.control.service.list_approvals(
                    status=status, task_id=task_id, owner=owner
                )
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
                    task_id=task_id, after_id=after_id, limit=limit, owner=owner
                )
            ]
            self._send_json(200, {"events": events})
            return
        if path == "/api/events/stream":
            self._handle_event_stream(query)
            return
        if path == "/api/metrics":
            self._send_json(200, self.control.service.metrics(owner=owner))
            return
        if path == "/api/deliveries":
            status_raw = _query_one(query, "status")
            if status_raw is not None:
                try:
                    delivery_status = DeliveryStatus(status_raw)
                except ValueError:
                    raise ValidationError(f"unknown delivery status: {status_raw!r}") from None
            else:
                delivery_status = None
            task_id = _query_one(query, "task_id")
            deliveries = [
                _delivery_dict(record)
                for record in self.control.service.list_deliveries(
                    status=delivery_status, task_id=task_id, owner=owner
                )
            ]
            self._send_json(200, {"deliveries": deliveries})
            return
        if path.startswith("/api/deliveries/"):
            parts = _path_parts(path)
            if len(parts) == 3:
                delivery = self.control.service.get_delivery(parts[2], owner=owner)
                self._send_json(200, _delivery_dict(delivery))
                return
        if path == "/api/schedules":
            schedules = [
                _schedule_dict(item)
                for item in self.control.service.list_schedules(owner=owner)
            ]
            self._send_json(200, {"schedules": schedules})
            return
        if path.startswith("/api/schedules/"):
            parts = _path_parts(path)
            if len(parts) == 3:
                schedule = self.control.service.get_schedule(parts[2], owner=owner)
                self._send_json(200, _schedule_dict(schedule))
                return
        if path == "/api/webhooks":
            webhooks = [
                _webhook_dict(item)
                for item in self.control.service.list_webhooks(owner=owner)
            ]
            self._send_json(200, {"webhooks": webhooks})
            return
        if path.startswith("/api/webhooks/"):
            parts = _path_parts(path)
            if len(parts) == 3:
                webhook = self.control.service.get_webhook(parts[2], owner=owner)
                self._send_json(200, _webhook_dict(webhook))
                return
        raise NotFoundError(f"not found: {path}")

    def _handle_event_stream(self, query: dict[str, list[str]]) -> None:
        task_id = _query_one(query, "task_id")
        owner = self._owner
        after_id = _query_int(query, "after_id", default=0, minimum=0, maximum=10**12)
        if after_id == 0:
            header = self.headers.get("Last-Event-ID")
            if header:
                try:
                    parsed = int(header.strip())
                except ValueError:
                    parsed = -1
                if parsed >= 0:
                    after_id = parsed
        control = self.control
        subscriber = control.subscribe_events()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.flush()
            last_id = after_id

            def write_event(payload: dict[str, Any]) -> bool:
                nonlocal last_id
                event_id = int(payload.get("id", 0))
                if event_id <= last_id:
                    return True
                if task_id is not None and payload.get("task_id") != task_id:
                    return True
                if control.service.task_owner(str(payload.get("task_id"))) != owner:
                    return True
                last_id = event_id
                data = json.dumps(payload, default=str)
                self.wfile.write(f"id: {event_id}\ndata: {data}\n\n".encode())
                self.wfile.flush()
                return True

            while True:
                batch = control.service.list_events(
                    task_id=task_id, after_id=last_id, limit=1000, owner=owner
                )
                for event in batch:
                    write_event(_event_dict(event))
                if len(batch) < 1000:
                    break
            while control.running:
                try:
                    payload = subscriber.get(timeout=1.0)
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    continue
                write_event(payload)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return
        finally:
            control.unsubscribe_events(subscriber)

    # ------------------------------------------------------------------
    # POST
    # ------------------------------------------------------------------

    def _handle_post(self) -> None:
        path = urlsplit(self.path).path
        owner = self._owner
        if path == "/api/tasks":
            payload = self._read_json_object()
            allowed = {
                "prompt",
                "harness",
                "workspace",
                "instructions",
                "title",
                "priority",
                "max_attempts",
                "skills",
                "mcp_servers",
                "idempotency_key",
            }
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown task fields: {', '.join(unknown)}")
            body_key = payload.get("idempotency_key")
            if body_key is not None and not isinstance(body_key, str):
                raise ValidationError("idempotency_key must be a string")
            header_key = self.headers.get("Idempotency-Key")
            if (
                body_key is not None
                and header_key is not None
                and body_key.strip() != header_key.strip()
            ):
                raise ValidationError("idempotency key differs between header and body")
            idempotency_key = body_key if body_key is not None else header_key
            request = TaskRequest(
                prompt=_required_string(payload, "prompt"),
                harness=_optional_string(payload, "harness", "mock"),
                workspace=_optional_string(payload, "workspace", "."),
                instructions=_optional_string(payload, "instructions", ""),
                title=_optional_string(payload, "title", ""),
                priority=_optional_int(payload, "priority", 0, minimum=-1000, maximum=1000),
                max_attempts=_optional_int(payload, "max_attempts", 1, minimum=1, maximum=10),
                skills=payload.get("skills", ()),
                mcp_servers=payload.get("mcp_servers", ()),
            )
            task = self.control.call(
                self.control.service.submit(
                    request, idempotency_key=idempotency_key, owner=owner
                )
            )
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
            task = self.control.call(
                self.control.service.resume_task(parts[2], prompt, owner=owner)
            )
            self._send_json(200, _task_dict(task))
            return
        if len(parts) == 4 and parts[:2] == ["api", "tasks"] and parts[3] == "cancel":
            payload = self._read_json_object()
            allowed = {"expected_attempt"}
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown cancel fields: {', '.join(unknown)}")
            expected_attempt = payload.get("expected_attempt")
            if expected_attempt is not None and (
                isinstance(expected_attempt, bool)
                or not isinstance(expected_attempt, int)
                or expected_attempt < 1
            ):
                raise ValidationError("expected_attempt must be a positive integer")
            task = self.control.call(
                self.control.service.cancel_task(
                    parts[2], expected_attempt=expected_attempt, owner=owner
                )
            )
            self._send_json(200, _task_dict(task))
            return
        if path == "/api/schedules":
            payload = self._read_json_object()
            allowed = {
                "name",
                "prompt",
                "interval_seconds",
                "harness",
                "workspace",
                "instructions",
                "enabled",
            }
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown schedule fields: {', '.join(unknown)}")
            raw_interval = payload.get("interval_seconds")
            if isinstance(raw_interval, bool) or not isinstance(raw_interval, (int, float)):
                raise ValidationError("interval_seconds must be a positive number")
            schedule_request = ScheduleRequest(
                prompt=_required_string(payload, "prompt"),
                interval_seconds=float(raw_interval),
                harness=_optional_string(payload, "harness", "mock"),
                workspace=_optional_string(payload, "workspace", "."),
                instructions=_optional_string(payload, "instructions", ""),
                name=_optional_string(payload, "name", ""),
                enabled=_optional_bool(payload, "enabled", True),
            )
            schedule = self.control.call(
                self.control.service.create_schedule(schedule_request, owner=owner)
            )
            self._send_json(201, _schedule_dict(schedule))
            return
        if len(parts) == 4 and parts[:2] == ["api", "schedules"] and parts[3] == "run":
            task = self.control.call(
                self.control.service.run_schedule_now(parts[2], owner=owner)
            )
            self._send_json(201, _task_dict(task))
            return
        if len(parts) == 4 and parts[:2] == ["api", "schedules"] and parts[3] in {"pause", "resume"}:
            schedule = self.control.call(
                self.control.service.set_schedule_enabled(
                    parts[2], parts[3] == "resume", owner=owner
                )
            )
            self._send_json(200, _schedule_dict(schedule))
            return
        if path == "/api/webhooks":
            payload = self._read_json_object()
            allowed = {"name", "prompt", "harness", "workspace", "instructions", "enabled"}
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown webhook fields: {', '.join(unknown)}")
            webhook_request = WebhookRequest(
                prompt=_required_string(payload, "prompt"),
                harness=_optional_string(payload, "harness", "mock"),
                workspace=_optional_string(payload, "workspace", "."),
                instructions=_optional_string(payload, "instructions", ""),
                name=_optional_string(payload, "name", ""),
                enabled=_optional_bool(payload, "enabled", True),
            )
            webhook = self.control.call(
                self.control.service.create_webhook(webhook_request, owner=owner)
            )
            self._send_json(201, _webhook_dict(webhook))
            return
        if len(parts) == 4 and parts[:2] == ["api", "webhooks"] and parts[3] in {"pause", "resume"}:
            webhook = self.control.call(
                self.control.service.set_webhook_enabled(
                    parts[2], parts[3] == "resume", owner=owner
                )
            )
            self._send_json(200, _webhook_dict(webhook))
            return
        if len(parts) == 3 and parts[:2] == ["api", "hooks"]:
            payload = self._read_json_value()
            task = self.control.call(
                self.control.service.trigger_webhook(parts[2], payload, owner=owner)
            )
            self._send_json(201, _task_dict(task))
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
                self.control.service.resolve_approval(
                    parts[2], approved=approved, reason=reason, owner=owner
                )
            )
            self._send_json(200, _approval_dict(approval))
            return
        if len(parts) == 4 and parts[:2] == ["api", "deliveries"] and parts[3] == "ack":
            payload = self._read_json_object()
            allowed = {"receipt"}
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown delivery ack fields: {', '.join(unknown)}")
            receipt = payload.get("receipt")
            if receipt is not None and not isinstance(receipt, str):
                raise ValidationError("receipt must be a string")
            delivery = self.control.call(
                self.control.service.ack_delivery(parts[2], receipt=receipt, owner=owner)
            )
            self._send_json(200, _delivery_dict(delivery))
            return
        if len(parts) == 4 and parts[:2] == ["api", "deliveries"] and parts[3] == "fail":
            payload = self._read_json_object()
            allowed = {"reason"}
            unknown = sorted(set(payload) - allowed)
            if unknown:
                raise ValidationError(f"unknown delivery fail fields: {', '.join(unknown)}")
            reason = payload.get("reason")
            if reason is not None and not isinstance(reason, str):
                raise ValidationError("reason must be a string")
            delivery = self.control.call(
                self.control.service.fail_delivery(parts[2], reason=reason, owner=owner)
            )
            self._send_json(200, _delivery_dict(delivery))
            return
        if len(parts) == 4 and parts[:2] == ["api", "deliveries"] and parts[3] == "retry":
            payload = self._read_json_object()
            unknown = sorted(set(payload))
            if unknown:
                raise ValidationError(f"unknown delivery retry fields: {', '.join(unknown)}")
            delivery = self.control.call(
                self.control.service.retry_delivery(parts[2], owner=owner)
            )
            self._send_json(200, _delivery_dict(delivery))
            return
        raise NotFoundError(f"not found: {path}")

    def _handle_delete(self) -> None:
        path = urlsplit(self.path).path
        owner = self._owner
        parts = _path_parts(path)
        if len(parts) == 3 and parts[:2] == ["api", "schedules"]:
            self.control.call(
                self.control.service.delete_schedule(parts[2], owner=owner)
            )
            self._send_json(200, {"deleted": parts[2]})
            return
        if len(parts) == 3 and parts[:2] == ["api", "webhooks"]:
            self.control.call(
                self.control.service.delete_webhook(parts[2], owner=owner)
            )
            self._send_json(200, {"deleted": parts[2]})
            return
        raise NotFoundError(f"not found: {path}")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _read_body(self) -> bytes:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return b""
        try:
            length = int(raw_length)
        except ValueError:
            raise ValidationError("invalid Content-Length") from None
        if length < 0 or length > _MAX_BODY_BYTES:
            raise ValidationError("request body is too large")
        return self.rfile.read(length) if length > 0 else b""

    def _read_json_value(self) -> Any:
        body = self._read_body()
        if not body:
            return None
        try:
            return json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValidationError("request body must be valid JSON") from None

    def _read_json_object(self) -> dict[str, Any]:
        body = self._read_body()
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


def _optional_bool(payload: dict[str, Any], key: str, default: bool) -> bool:
    value = payload.get(key, default)
    if not isinstance(value, bool):
        raise ValidationError(f"{key} must be a boolean")
    return value


def _optional_int(
    payload: dict[str, Any],
    key: str,
    default: int,
    *,
    minimum: int,
    maximum: int,
) -> int:
    value = payload.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{key} must be an integer")
    if value < minimum or value > maximum:
        raise ValidationError(f"{key} must be between {minimum} and {maximum}")
    return value


__all__ = ["ControlServer"]
