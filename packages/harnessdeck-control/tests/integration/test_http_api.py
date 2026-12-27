"""HTTP API and dashboard smoke tests through uvicorn-free stdlib server."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from harnessdeck_control import ControlServer, ValidationError


def _request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request_headers = dict(headers or {})
    if data is not None:
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return int(response.status), json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        return int(exc.code), json.loads(body) if body else {}


def _wait_for_task(
    base: str,
    task_id: str,
    *,
    statuses: tuple[str, ...] = ("completed", "failed"),
    timeout: float = 10.0,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = _request(f"{base}/api/tasks/{task_id}", headers=headers)
        if status == 200 and body["status"] in statuses:
            return body
        time.sleep(0.05)
    raise AssertionError(f"task {task_id} did not reach {statuses} within {timeout}s")


def test_http_api_runs_task_and_serves_dashboard(tmp_path: Path) -> None:
    with ControlServer(db_path=tmp_path / "control.db", port=0) as server:
        base = server.base_url
        status, health = _request(f"{base}/api/health")
        assert status == 200
        assert health["status"] == "ok"
        assert health["service"] == "harnessdeck-control"

        with urllib.request.urlopen(f"{base}/", timeout=5) as response:
            html = response.read().decode("utf-8")
        assert "HarnessDeck Control" in html
        assert response.status == 200

        status, harnesses = _request(f"{base}/api/harnesses")
        assert status == 200
        assert harnesses["harnesses"] == [
            "claude",
            "codex",
            "deepseek",
            "openjiuwen",
            "acp",
            "mock",
        ]

        status, created = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={"prompt": "hello control", "harness": "mock", "workspace": str(tmp_path)},
        )
        assert status == 201
        task_id = created["id"]
        assert created["status"] == "queued"

        detail = _wait_for_task(base, task_id)
        assert detail["status"] == "completed"
        assert detail["result_text"] == "Echo: hello control"
        assert any(event["type"] == "task.completed" for event in detail["events"])

        status, listed = _request(f"{base}/api/tasks")
        assert status == 200
        assert any(task["id"] == task_id for task in listed["tasks"])

        status, events = _request(f"{base}/api/events?task_id={task_id}")
        assert status == 200
        assert all(event["task_id"] == task_id for event in events["events"])


def test_http_api_approval_flow(tmp_path: Path) -> None:
    with ControlServer(db_path=tmp_path / "control.db", port=0) as server:
        base = server.base_url
        status, created = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={
                "prompt": 'tool:deploy {"approval": true, "target": "staging"}',
                "harness": "mock",
                "workspace": str(tmp_path),
            },
        )
        assert status == 201
        task_id = created["id"]

        deadline = time.monotonic() + 10
        approval: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            status, payload = _request(f"{base}/api/approvals?status=pending&task_id={task_id}")
            assert status == 200
            if payload["approvals"]:
                approval = payload["approvals"][0]
                break
            time.sleep(0.05)
        assert approval is not None
        assert approval["tool_name"] == "deploy"

        status, resolved = _request(
            f"{base}/api/approvals/{approval['id']}/resolve",
            method="POST",
            payload={"approved": True, "reason": "ok from test"},
        )
        assert status == 200
        assert resolved["status"] == "approved"

        detail = _wait_for_task(base, task_id)
        assert detail["status"] == "completed"
        assert detail["result_text"] is not None
        assert "deployed to staging" in detail["result_text"]


def test_http_api_bearer_auth_and_non_loopback_guard(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="non-loopback"):
        ControlServer(db_path=tmp_path / "unsafe.db", host="0.0.0.0", port=0)

    with ControlServer(db_path=tmp_path / "auth.db", port=0, token="s3cret-token") as server:
        base = server.base_url
        status, _ = _request(f"{base}/api/health")
        assert status == 401
        status, _ = _request(
            f"{base}/api/health", headers={"Authorization": "Bearer wrong-token"}
        )
        assert status == 401
        status, body = _request(
            f"{base}/api/health", headers={"Authorization": "Bearer s3cret-token"}
        )
        assert status == 200
        assert body["status"] == "ok"

        with urllib.request.urlopen(f"{base}/", timeout=5) as response:
            assert response.status == 200
            assert "HarnessDeck Control" in response.read().decode("utf-8")

        status, created = _request(
            f"{base}/api/tasks",
            method="POST",
            headers={"Authorization": "Bearer s3cret-token"},
            payload={"prompt": "hello auth", "harness": "mock", "workspace": str(tmp_path)},
        )
        assert status == 201
        auth = {"Authorization": "Bearer s3cret-token"}
        detail = _wait_for_task(base, created["id"], headers=auth)
        # Polling without auth is rejected even after the task completed.
        status, _ = _request(f"{base}/api/tasks/{created['id']}")
        assert status == 401
        assert detail["status"] == "completed"


def test_http_api_cancel_waiting_task(tmp_path: Path) -> None:
    with ControlServer(db_path=tmp_path / "cancel.db", port=0) as server:
        base = server.base_url
        status, created = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={
                "prompt": 'tool:deploy {"approval": true, "target": "staging"}',
                "harness": "mock",
                "workspace": str(tmp_path),
            },
        )
        assert status == 201
        task_id = created["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            status, payload = _request(f"{base}/api/tasks/{task_id}")
            if status == 200 and payload["approvals"]:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("approval did not appear")

        status, body = _request(
            f"{base}/api/tasks/{task_id}/cancel", method="POST", payload={}
        )
        assert status == 200
        assert body["status"] == "cancelled"

        status, detail = _request(f"{base}/api/tasks/{task_id}")
        assert status == 200
        assert detail["status"] == "cancelled"
        assert any(event["type"] == "task.cancelled" for event in detail["events"])
