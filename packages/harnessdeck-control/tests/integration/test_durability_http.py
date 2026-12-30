"""HTTP tests for idempotent submissions, attempt checks, and SSE cursors."""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from harnessdeck_control import ControlServer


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


def _wait_for_task(base: str, task_id: str, timeout: float = 10.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = _request(f"{base}/api/tasks/{task_id}")
        if status == 200 and body["status"] in {"completed", "failed"}:
            return body
        time.sleep(0.05)
    raise AssertionError(f"task {task_id} did not finish within {timeout}s")


def test_http_idempotency_and_attempt_checks(tmp_path: Path) -> None:
    with ControlServer(db_path=tmp_path / "control.db", port=0) as server:
        base = server.base_url
        payload = {"prompt": "hello idempotent", "harness": "mock", "workspace": str(tmp_path)}
        headers = {"Idempotency-Key": "request-1"}

        first_status, first = _request(
            f"{base}/api/tasks", method="POST", payload=payload, headers=headers
        )
        second_status, second = _request(
            f"{base}/api/tasks", method="POST", payload=payload, headers=headers
        )
        assert first_status == second_status == 201
        assert second["id"] == first["id"]

        conflict_status, conflict = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={**payload, "prompt": "different request"},
            headers=headers,
        )
        assert conflict_status == 409
        assert "idempotency key" in conflict["error"]

        body_status, body_replay = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={**payload, "idempotency_key": "request-2"},
        )
        assert body_status == 201
        header_replay_status, header_replay = _request(
            f"{base}/api/tasks",
            method="POST",
            payload=payload,
            headers={"Idempotency-Key": "request-2"},
        )
        assert header_replay_status == 201
        assert header_replay["id"] == body_replay["id"]

        done = _wait_for_task(base, first["id"])
        assert done["status"] == "completed"
        assert done["result_text"] == "Echo: hello idempotent"
        assert any(event["data"].get("attempt") == 1 for event in done["events"])

        mismatch_status, mismatch = _request(
            f"{base}/api/tasks/{first['id']}/cancel",
            method="POST",
            payload={"expected_attempt": 2},
        )
        assert mismatch_status == 409
        assert "attempt mismatch" in mismatch["error"]
        invalid_status, invalid = _request(
            f"{base}/api/tasks/{first['id']}/cancel",
            method="POST",
            payload={"expected_attempt": 0},
        )
        assert invalid_status == 400
        assert "expected_attempt" in invalid["error"]


def test_http_sse_replays_after_event_cursor(tmp_path: Path) -> None:
    with ControlServer(db_path=tmp_path / "cursor.db", port=0) as server:
        base = server.base_url
        status, created = _request(
            f"{base}/api/tasks",
            method="POST",
            payload={"prompt": "hello cursor", "harness": "mock", "workspace": str(tmp_path)},
        )
        assert status == 201
        done = _wait_for_task(base, created["id"])
        assert done["status"] == "completed"
        event_ids = [int(event["id"]) for event in done["events"]]
        assert len(event_ids) >= 2
        cursor = event_ids[0]

        connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
        connection.request(
            "GET",
            f"/api/events/stream?task_id={created['id']}",
            headers={"Last-Event-ID": str(cursor)},
        )
        response = connection.getresponse()
        assert response.status == 200
        try:
            seen: list[int] = []
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                line = response.readline()
                if not line:
                    break
                text = line.decode("utf-8").strip()
                if text.startswith("id:"):
                    seen.append(int(text[3:].strip()))
                if text.startswith("data:"):
                    payload = json.loads(text[5:].strip())
                    if payload.get("type") == "task.completed":
                        break
            assert seen
            assert all(event_id > cursor for event_id in seen)
            assert seen == sorted(set(seen))
            assert payload["task_id"] == created["id"]
        finally:
            connection.close()
