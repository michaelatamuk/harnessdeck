"""Thread lifecycle and model/list handlers for the fake app-server."""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Mapping
from typing import Any

from .state import FakeState
from .wire import FakeRpcError

DEFAULT_MODEL = "codex-mini"
DEFAULT_PROVIDER = "openai"
_START_PARAM_KEYS = (
    "cwd",
    "model",
    "modelProvider",
    "approvalPolicy",
    "approvalsReviewer",
    "sandbox",
    "baseInstructions",
    "developerInstructions",
    "config",
    "ephemeral",
    "dynamicTools",
    "threadSource",
)


def now_seconds() -> int:
    return int(time.time())


def thread_payload(thread: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": thread["id"],
        "sessionId": thread.get("sessionId", thread["id"]),
        "cliVersion": thread.get("cliVersion", "0.180.0"),
        "createdAt": thread.get("createdAt", 0),
        "updatedAt": thread.get("updatedAt", thread.get("createdAt", 0)),
        "cwd": thread.get("cwd", os.getcwd()),
        "ephemeral": bool(thread.get("ephemeral", False)),
        "model": thread.get("model", DEFAULT_MODEL),
        "modelProvider": thread.get("modelProvider", DEFAULT_PROVIDER),
        "name": thread.get("name"),
        "preview": thread.get("preview", ""),
        "projectId": None,
        "forkedFromId": thread.get("forkedFromId"),
        "attachedToThreadId": None,
        "agentNickname": None,
        "agentRole": None,
        "canAcceptDirectInput": True,
        "source": thread.get("source", "appServer"),
        "threadSource": thread.get("threadSource"),
        "gitInfo": thread.get("gitInfo"),
        "status": {"type": "idle"},
        "turns": [],
    }


def start_thread(state: FakeState, params: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    thread_id = str(uuid.uuid4())
    timestamp = now_seconds()
    model = params.get("model") if isinstance(params.get("model"), str) else DEFAULT_MODEL
    provider = (
        params.get("modelProvider")
        if isinstance(params.get("modelProvider"), str)
        else DEFAULT_PROVIDER
    )
    thread: dict[str, Any] = {
        "id": thread_id,
        "sessionId": thread_id,
        "cliVersion": "0.180.0",
        "createdAt": timestamp,
        "updatedAt": timestamp,
        "cwd": str(params.get("cwd") or os.getcwd()),
        "ephemeral": bool(params.get("ephemeral", False)),
        "model": model or DEFAULT_MODEL,
        "modelProvider": provider or DEFAULT_PROVIDER,
        "forkedFromId": None,
        "name": None,
        "preview": "",
        "source": "appServer",
        "threadSource": params.get("threadSource")
        if isinstance(params.get("threadSource"), str)
        else None,
        "turns": [],
        "dynamicTools": _copy_tools(params.get("dynamicTools")),
        "usageTotal": {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0},
        "startParams": {
            key: params[key] for key in _START_PARAM_KEYS if key in params
        },
    }
    state.threads[thread_id] = thread
    return thread_response(thread, params), thread


def resume_thread(state: FakeState, params: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    thread = require_thread(state, params)
    saved_provider = thread.get("modelProvider", DEFAULT_PROVIDER)
    requested_provider = params.get("modelProvider")
    if isinstance(requested_provider, str) and requested_provider != saved_provider:
        raise FakeRpcError(
            -32600,
            f"model provider mismatch: thread uses {saved_provider!r}",
            {"type": "modelProviderMismatch"},
        )
    if isinstance(params.get("model"), str) and params["model"]:
        thread["model"] = params["model"]
    if isinstance(params.get("cwd"), str) and params["cwd"]:
        thread["cwd"] = params["cwd"]
    thread["updatedAt"] = now_seconds()
    return thread_response(thread, params), thread


def fork_thread(state: FakeState, params: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    source = require_thread(state, params)
    thread_id = str(uuid.uuid4())
    timestamp = now_seconds()
    source_params = source.get("startParams") if isinstance(source.get("startParams"), Mapping) else {}
    start_params = dict(source_params)
    if isinstance(params.get("cwd"), str) and params["cwd"]:
        start_params["cwd"] = params["cwd"]
    thread: dict[str, Any] = {
        "id": thread_id,
        "sessionId": source.get("sessionId", source["id"]),
        "cliVersion": source.get("cliVersion", "0.180.0"),
        "createdAt": timestamp,
        "updatedAt": timestamp,
        "cwd": str(params.get("cwd") or source.get("cwd") or os.getcwd()),
        "ephemeral": bool(params.get("ephemeral", False)),
        "model": str(params.get("model") or source.get("model") or DEFAULT_MODEL),
        "modelProvider": str(source.get("modelProvider") or DEFAULT_PROVIDER),
        "forkedFromId": source["id"],
        "name": source.get("name"),
        "preview": source.get("preview", ""),
        "source": source.get("source", "appServer"),
        "threadSource": source.get("threadSource"),
        "turns": list(source.get("turns") or []),
        "dynamicTools": _copy_tools(source.get("dynamicTools")),
        "usageTotal": {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0},
        "startParams": start_params,
    }
    state.threads[thread_id] = thread
    return thread_response(thread, params), thread


def read_thread(state: FakeState, params: Mapping[str, Any]) -> dict[str, Any]:
    thread = require_thread(state, params)
    return {"thread": thread_payload(thread)}


def set_thread_name(state: FakeState, params: Mapping[str, Any]) -> tuple[str, str]:
    thread = require_thread(state, params)
    name = params.get("name")
    if not isinstance(name, str) or not name.strip():
        raise FakeRpcError(-32602, "name must be a non-empty string")
    cleaned = name.strip()
    thread["name"] = cleaned
    thread["updatedAt"] = now_seconds()
    return str(thread["id"]), cleaned


def delete_thread(state: FakeState, params: Mapping[str, Any]) -> str:
    thread_id = params.get("threadId")
    if not isinstance(thread_id, str) or not thread_id:
        raise FakeRpcError(-32602, "threadId is required")
    thread = state.threads.get(thread_id)
    if thread is None:
        return thread_id
    if thread.get("ephemeral"):
        raise FakeRpcError(-32600, "ephemeral threads cannot be deleted")
    state.threads.pop(thread_id, None)
    return thread_id


def thread_response(
    thread: Mapping[str, Any], params: Mapping[str, Any]
) -> dict[str, Any]:
    start_params = thread.get("startParams") if isinstance(thread.get("startParams"), Mapping) else {}
    return {
        "thread": thread_payload(thread),
        "model": thread.get("model", DEFAULT_MODEL),
        "modelProvider": thread.get("modelProvider", DEFAULT_PROVIDER),
        "cwd": thread.get("cwd", os.getcwd()),
        "approvalPolicy": params.get(
            "approvalPolicy", start_params.get("approvalPolicy", "on-request")
        ),
        "approvalsReviewer": params.get("approvalsReviewer", "user"),
        "sandbox": params.get("sandbox", start_params.get("sandbox", "read-only")),
    }


def require_thread(state: FakeState, params: Mapping[str, Any]) -> dict[str, Any]:
    thread_id = params.get("threadId")
    if not isinstance(thread_id, str) or not thread_id:
        raise FakeRpcError(-32602, "threadId is required")
    thread = state.threads.get(thread_id)
    if thread is None:
        raise FakeRpcError(-32600, "thread not found", {"type": "threadNotFound"})
    return thread


def list_models(
    models: list[dict[str, Any]],
    params: Mapping[str, Any],
    *,
    forced_page_size: int,
) -> dict[str, Any]:
    provider = params.get("modelProvider")
    if provider not in (None, "", DEFAULT_PROVIDER):
        raise FakeRpcError(
            -32600,
            f"model provider {provider!r} is not configured",
            {"type": "modelProviderNotConfigured"},
        )
    visible = [
        model
        for model in models
        if params.get("includeHidden") is True or not model.get("hidden", False)
    ]
    size = forced_page_size if forced_page_size > 0 else max(len(visible), 1)
    limit = params.get("limit")
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0:
        size = min(size, limit)
    size = max(size, 1)
    raw_cursor = params.get("cursor")
    offset = int(raw_cursor) if isinstance(raw_cursor, str) and raw_cursor.isdigit() else 0
    page = visible[offset : offset + size]
    next_offset = offset + size
    next_cursor = str(next_offset) if next_offset < len(visible) else None
    return {"data": page, "nextCursor": next_cursor}


def _copy_tools(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, Mapping)]


__all__ = [
    "DEFAULT_MODEL",
    "DEFAULT_PROVIDER",
    "delete_thread",
    "fork_thread",
    "list_models",
    "now_seconds",
    "read_thread",
    "require_thread",
    "resume_thread",
    "set_thread_name",
    "start_thread",
    "thread_payload",
    "thread_response",
]
