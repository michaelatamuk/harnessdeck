"""HTTP tests for named-token per-owner task and automation scoping."""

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
    headers: dict[str, str],
    *,
    statuses: tuple[str, ...] = ("completed", "failed"),
    timeout: float = 10.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, body = _request(f"{base}/api/tasks/{task_id}", headers=headers)
        if status == 200 and body["status"] in statuses:
            return body
        time.sleep(0.05)
    raise AssertionError(f"task {task_id} did not reach {statuses} within {timeout}s")


def _wait_for_approval(base: str, task_id: str, headers: dict[str, str]) -> dict[str, Any]:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        status, payload = _request(
            f"{base}/api/approvals?status=pending&task_id={task_id}", headers=headers
        )
        if status == 200 and payload["approvals"]:
            return payload["approvals"][0]
        time.sleep(0.05)
    raise AssertionError(f"no pending approval for {task_id}")


def test_named_tokens_scope_tasks_approvals_events_and_automations(tmp_path: Path) -> None:
    with ControlServer(
        db_path=tmp_path / "scoped.db",
        port=0,
        tokens={"alice": "token-a", "bob": "token-b"},
    ) as server:
        base = server.base_url
        alice = {"Authorization": "Bearer token-a"}
        bob = {"Authorization": "Bearer token-b"}

        status, _ = _request(f"{base}/api/tasks")
        assert status == 401

        status, alice_task = _request(
            f"{base}/api/tasks",
            method="POST",
            headers=alice,
            payload={
                "prompt": 'tool:deploy {"approval": true, "target": "staging"}',
                "harness": "mock",
                "workspace": str(tmp_path),
            },
        )
        assert status == 201
        assert alice_task["owner"] == "alice"

        status, bob_task = _request(
            f"{base}/api/tasks",
            method="POST",
            headers=bob,
            payload={"prompt": "hello bob", "harness": "mock", "workspace": str(tmp_path)},
        )
        assert status == 201
        assert bob_task["owner"] == "bob"
        bob_done = _wait_for_task(base, bob_task["id"], bob)
        assert bob_done["result_text"] == "Echo: hello bob"

        # Bob cannot see or act on Alice's task.
        status, _ = _request(f"{base}/api/tasks/{alice_task['id']}", headers=bob)
        assert status == 404
        status, listed = _request(f"{base}/api/tasks", headers=bob)
        assert status == 200
        assert [task["id"] for task in listed["tasks"]] == [bob_task["id"]]
        status, events = _request(
            f"{base}/api/events?task_id={alice_task['id']}", headers=bob
        )
        assert status == 200
        assert events["events"] == []
        status, bob_events = _request(f"{base}/api/events", headers=bob)
        assert status == 200
        assert all(event["task_id"] == bob_task["id"] for event in bob_events["events"])

        approval = _wait_for_approval(base, alice_task["id"], alice)
        status, bob_approvals = _request(f"{base}/api/approvals", headers=bob)
        assert status == 200
        assert bob_approvals["approvals"] == []
        status, _ = _request(
            f"{base}/api/approvals/{approval['id']}/resolve",
            method="POST",
            headers=bob,
            payload={"approved": True},
        )
        assert status == 404
        status, resolved = _request(
            f"{base}/api/approvals/{approval['id']}/resolve",
            method="POST",
            headers=alice,
            payload={"approved": True, "reason": "alice approves"},
        )
        assert status == 200
        assert resolved["status"] == "approved"
        alice_done = _wait_for_task(base, alice_task["id"], alice)
        assert alice_done["status"] == "completed"

        # Automations are scoped too.
        status, schedule = _request(
            f"{base}/api/schedules",
            method="POST",
            headers=alice,
            payload={
                "name": "alice schedule",
                "prompt": "hello schedule",
                "interval_seconds": 3600,
                "harness": "mock",
                "workspace": str(tmp_path),
                "enabled": False,
            },
        )
        assert status == 201
        assert schedule["owner"] == "alice"
        status, webhook = _request(
            f"{base}/api/webhooks",
            method="POST",
            headers=alice,
            payload={
                "name": "alice hook",
                "prompt": "handle ticket",
                "harness": "mock",
                "workspace": str(tmp_path),
            },
        )
        assert status == 201
        assert webhook["owner"] == "alice"

        status, bob_schedules = _request(f"{base}/api/schedules", headers=bob)
        assert status == 200
        assert bob_schedules["schedules"] == []
        status, bob_webhooks = _request(f"{base}/api/webhooks", headers=bob)
        assert status == 200
        assert bob_webhooks["webhooks"] == []
        status, _ = _request(
            f"{base}/api/schedules/{schedule['id']}", headers=bob
        )
        assert status == 404
        status, _ = _request(
            f"{base}/api/schedules/{schedule['id']}/run", method="POST", headers=bob, payload={}
        )
        assert status == 404
        status, _ = _request(
            f"{base}/api/webhooks/{webhook['id']}", headers=bob
        )
        assert status == 404
        status, _ = _request(
            f"{base}/api/hooks/{webhook['id']}",
            method="POST",
            headers=bob,
            payload={"ticket": "T-1"},
        )
        assert status == 404
        status, _ = _request(
            f"{base}/api/webhooks/{webhook['id']}", method="DELETE", headers=bob
        )
        assert status == 404

        status, triggered = _request(
            f"{base}/api/hooks/{webhook['id']}",
            method="POST",
            headers=alice,
            payload={"ticket": "T-2"},
        )
        assert status == 201
        assert triggered["owner"] == "alice"
        triggered_done = _wait_for_task(base, triggered["id"], alice)
        assert triggered_done["status"] == "completed"

        status, _ = _request(
            f"{base}/api/tasks/{triggered['id']}/cancel", method="POST", headers=bob, payload={}
        )
        assert status == 404


def test_sse_stream_is_owner_scoped(tmp_path: Path) -> None:
    with ControlServer(
        db_path=tmp_path / "sse-scope.db",
        port=0,
        tokens={"alice": "token-a", "bob": "token-b"},
    ) as server:
        base = server.base_url
        alice = {"Authorization": "Bearer token-a"}
        bob = {"Authorization": "Bearer token-b"}
        status, alice_task = _request(
            f"{base}/api/tasks",
            method="POST",
            headers=alice,
            payload={"prompt": "hello alice", "harness": "mock", "workspace": str(tmp_path)},
        )
        assert status == 201
        _wait_for_task(base, alice_task["id"], alice)
        status, bob_task = _request(
            f"{base}/api/tasks",
            method="POST",
            headers=bob,
            payload={"prompt": "hello bob", "harness": "mock", "workspace": str(tmp_path)},
        )
        assert status == 201
        _wait_for_task(base, bob_task["id"], bob)

        connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
        connection.request("GET", "/api/events/stream", headers=bob)
        response = connection.getresponse()
        assert response.status == 200
        seen: list[dict[str, Any]] = []
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                line = response.readline()
                if not line:
                    break
                text = line.decode("utf-8").strip()
                if not text.startswith("data:"):
                    continue
                payload = json.loads(text[5:].strip())
                seen.append(payload)
                if payload.get("type") == "task.completed":
                    break
        finally:
            connection.close()
        assert seen
        assert all(payload["task_id"] == bob_task["id"] for payload in seen)
        assert not any(payload["task_id"] == alice_task["id"] for payload in seen)


def test_deliveries_and_metrics_are_owner_scoped(tmp_path: Path) -> None:
    with ControlServer(
        db_path=tmp_path / "delivery-scope.db",
        port=0,
        tokens={"alice": "token-a", "bob": "token-b"},
    ) as server:
        base = server.base_url
        alice = {"Authorization": "Bearer token-a"}
        bob = {"Authorization": "Bearer token-b"}
        status, task = _request(
            f"{base}/api/tasks",
            method="POST",
            headers=alice,
            payload={"prompt": "hello alice delivery", "harness": "mock", "workspace": str(tmp_path)},
        )
        assert status == 201
        _wait_for_task(base, task["id"], alice)

        status, alice_metrics = _request(f"{base}/api/metrics", headers=alice)
        assert status == 200
        assert alice_metrics["owner"] == "alice"
        assert alice_metrics["tasks"]["total"] == 1
        assert alice_metrics["deliveries"] == {"pending": 1}
        status, bob_metrics = _request(f"{base}/api/metrics", headers=bob)
        assert status == 200
        assert bob_metrics["owner"] == "bob"
        assert bob_metrics["tasks"]["total"] == 0
        assert bob_metrics["deliveries"] == {}

        status, alice_deliveries = _request(f"{base}/api/deliveries", headers=alice)
        assert status == 200
        assert len(alice_deliveries["deliveries"]) == 1
        delivery = alice_deliveries["deliveries"][0]
        assert delivery["payload"]["text"] == "Echo: hello alice delivery"
        status, bob_deliveries = _request(f"{base}/api/deliveries", headers=bob)
        assert status == 200
        assert bob_deliveries["deliveries"] == []
        status, _ = _request(f"{base}/api/deliveries/{delivery['id']}", headers=bob)
        assert status == 404
        status, _ = _request(
            f"{base}/api/deliveries/{delivery['id']}/ack",
            method="POST",
            headers=bob,
            payload={"receipt": "bob"},
        )
        assert status == 404
        status, acked = _request(
            f"{base}/api/deliveries/{delivery['id']}/ack",
            method="POST",
            headers=alice,
            payload={"receipt": "alice-receipt"},
        )
        assert status == 200
        assert acked["status"] == "delivered"
        assert acked["receipt"] == "alice-receipt"
        status, after = _request(f"{base}/api/metrics", headers=alice)
        assert status == 200
        assert after["deliveries"] == {"delivered": 1}


def test_token_configuration_validation(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="duplicate token value"):
        ControlServer(
            db_path=tmp_path / "bad.db",
            port=0,
            tokens={"alice": "same", "bob": "same"},
        )
    with pytest.raises(ValidationError, match="either token or tokens"):
        ControlServer(
            db_path=tmp_path / "bad.db",
            port=0,
            token="legacy",
            tokens={"alice": "token-a"},
        )
    with pytest.raises(ValidationError, match="non-loopback"):
        ControlServer(db_path=tmp_path / "bad.db", host="0.0.0.0", port=0)
