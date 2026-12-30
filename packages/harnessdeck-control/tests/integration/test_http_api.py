"""HTTP API and dashboard smoke tests through uvicorn-free stdlib server."""

from __future__ import annotations

import http.client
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
            "openjiuwen-deep",
            "openjiuwen-persistent",
            "acp",
            "mock",
        ]

        status, created = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={
                "prompt": "hello control",
                "harness": "mock",
                "workspace": str(tmp_path),
                "priority": 5,
                "max_attempts": 3,
            },
        )
        assert status == 201
        task_id = created["id"]
        assert created["status"] == "queued"
        assert created["priority"] == 5
        assert created["attempt"] == 1
        assert created["max_attempts"] == 3

        status, invalid = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={"prompt": "bad", "harness": "mock", "workspace": str(tmp_path), "max_attempts": 0},
        )
        assert status == 400
        assert "max_attempts" in invalid["error"]

        detail = _wait_for_task(base, task_id)
        assert detail["status"] == "completed"
        assert detail["result_text"] == "Echo: hello control"
        assert detail["attempt"] == 1
        assert detail["max_attempts"] == 3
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


def test_http_api_event_stream_pushes_events(tmp_path: Path) -> None:
    with ControlServer(db_path=tmp_path / "sse.db", port=0) as server:
        connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
        connection.request("GET", "/api/events/stream")
        response = connection.getresponse()
        assert response.status == 200
        assert (response.getheader("Content-Type") or "").startswith("text/event-stream")
        try:
            status, created = _request(
                f"{server.base_url}/api/tasks",
                method="POST",
                payload={"prompt": "hello sse", "harness": "mock", "workspace": str(tmp_path)},
            )
            assert status == 201
            found: dict[str, Any] | None = None
            seen_lines: list[str] = []
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                line = response.readline()
                if not line:
                    break
                text = line.decode("utf-8").strip()
                if not text:
                    continue
                seen_lines.append(text)
                if text.startswith("data:"):
                    payload = json.loads(text[5:].strip())
                    if payload.get("type") == "task.completed":
                        found = payload
                        break
            assert found is not None, seen_lines
            assert found["task_id"] == created["id"]
            assert found["message"] == "Task completed"
        finally:
            connection.close()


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


def test_http_api_task_with_skills_and_mcp(tmp_path: Path) -> None:
    with ControlServer(db_path=tmp_path / "options.db", port=0) as server:
        base = server.base_url
        status, created = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={
                "prompt": "hello options",
                "harness": "mock",
                "workspace": str(tmp_path),
                "skills": [
                    {
                        "name": "greeter",
                        "description": "Greet briefly.",
                        "instructions": "Say hello.",
                    }
                ],
                "mcp_servers": [
                    {"name": "local-add", "command": "python", "args": ["-m", "server"]}
                ],
            },
        )
        assert status == 201
        assert [skill["name"] for skill in created["skills"]] == ["greeter"]
        assert created["skills"][0]["instructions"] == "Say hello."
        assert [server_item["name"] for server_item in created["mcp_servers"]] == ["local-add"]
        assert created["mcp_servers"][0]["transport"] == "stdio"

        detail = _wait_for_task(base, created["id"])
        assert detail["status"] == "completed"
        assert detail["result_text"] == "Echo: hello options"

        status, invalid = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={
                "prompt": "bad options",
                "harness": "mock",
                "workspace": str(tmp_path),
                "skills": [{"name": "x"}],
            },
        )
        assert status == 400
        assert "skill" in invalid["error"].lower()


def test_http_api_schedules_and_webhooks(tmp_path: Path) -> None:
    with ControlServer(db_path=tmp_path / "automations.db", port=0) as server:
        base = server.base_url
        status, schedule = _request(
            f"{base}/api/schedules",
            method="POST",
            payload={
                "name": "scheduled hello",
                "prompt": "hello scheduled",
                "interval_seconds": 3600,
                "harness": "mock",
                "workspace": str(tmp_path),
                "enabled": False,
            },
        )
        assert status == 201
        assert schedule["enabled"] is False
        schedule_id = schedule["id"]

        status, listed = _request(f"{base}/api/schedules")
        assert status == 200
        assert [item["id"] for item in listed["schedules"]] == [schedule_id]

        status, task = _request(f"{base}/api/schedules/{schedule_id}/run", method="POST", payload={})
        assert status == 201
        done = _wait_for_task(base, task["id"])
        assert done["status"] == "completed"
        assert done["result_text"] == "Echo: hello scheduled"

        status, resumed = _request(
            f"{base}/api/schedules/{schedule_id}/resume", method="POST", payload={}
        )
        assert status == 200
        assert resumed["enabled"] is True
        status, paused = _request(
            f"{base}/api/schedules/{schedule_id}/pause", method="POST", payload={}
        )
        assert status == 200
        assert paused["enabled"] is False

        status, deleted = _request(f"{base}/api/schedules/{schedule_id}", method="DELETE")
        assert status == 200
        assert deleted["deleted"] == schedule_id
        status, _ = _request(f"{base}/api/schedules/{schedule_id}")
        assert status == 404

        status, webhook = _request(
            f"{base}/api/webhooks",
            method="POST",
            payload={
                "name": "ticket hook",
                "prompt": "Handle this support ticket.",
                "harness": "mock",
                "workspace": str(tmp_path),
            },
        )
        assert status == 201
        assert webhook["hook_path"] == f"/api/hooks/{webhook['id']}"

        status, triggered = _request(
            f"{base}{webhook['hook_path']}",
            method="POST",
            payload={"ticket": "TCK-1042"},
        )
        assert status == 201
        detail = _wait_for_task(base, triggered["id"])
        assert detail["status"] == "completed"
        assert detail["result_text"] is not None
        assert "TCK-1042" in detail["result_text"]

        status, paused_hook = _request(
            f"{base}/api/webhooks/{webhook['id']}/pause", method="POST", payload={}
        )
        assert status == 200
        assert paused_hook["enabled"] is False
        status, error = _request(
            f"{base}{webhook['hook_path']}", method="POST", payload={"ticket": "TCK-1043"}
        )
        assert status == 409
        assert "disabled" in error["error"]

        status, _ = _request(f"{base}/api/webhooks/{webhook['id']}", method="DELETE")
        assert status == 200
        status, _ = _request(f"{base}/api/webhooks/{webhook['id']}")
        assert status == 404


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
