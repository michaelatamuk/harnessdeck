"""HTTP API and dashboard smoke tests through uvicorn-free stdlib server."""

from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path
from typing import Any

from harnessdeck_control import ControlServer


def _request(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=5) as response:
        return int(response.status), json.loads(response.read().decode("utf-8"))


def _wait_for_task(
    base: str,
    task_id: str,
    *,
    statuses: tuple[str, ...] = ("completed", "failed"),
    timeout: float = 10.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = _request(f"{base}/api/tasks/{task_id}")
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
        assert "mock" in harnesses["harnesses"]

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
