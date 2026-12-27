"""Submit one task to a running Control server over HTTP and wait for it.

Start a server first (for example ``python examples/dashboard_demo.py`` or
``hd-control serve``), then run from ``packages/harnessdeck-control``:

    python examples/http_client.py
    python examples/http_client.py --url http://127.0.0.1:8787 --prompt "hello control"
    python examples/http_client.py --token "$env:HARNESSDECK_CONTROL_TOKEN"
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from typing import Any


def _call(
    base: str,
    path: str,
    *,
    token: str | None = None,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return int(response.status), json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        return int(exc.code), json.loads(body) if body else {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8787", help="Control server URL")
    parser.add_argument("--token", default=None, help="optional bearer API token")
    parser.add_argument("--harness", default="mock", help="harness name (default: mock)")
    parser.add_argument("--prompt", default="hello control", help="task prompt")
    parser.add_argument("--workspace", default=".", help="workspace directory")
    parser.add_argument("--timeout", type=float, default=60.0, help="wait timeout in seconds")
    args = parser.parse_args()
    base = args.url.rstrip("/")

    status, harnesses = _call(base, "/api/harnesses", token=args.token)
    if status == 401:
        print("API token required; pass --token or set HARNESSDECK_CONTROL_TOKEN")
        return 2
    if status != 200:
        print(f"could not list harnesses: HTTP {status}: {harnesses}")
        return 1
    print("harnesses:", ", ".join(harnesses.get("harnesses", [])))

    status, created = _call(
        base,
        "/api/tasks",
        token=args.token,
        method="POST",
        payload={
            "prompt": args.prompt,
            "harness": args.harness,
            "workspace": args.workspace,
        },
    )
    if status != 201:
        print(f"could not create task: HTTP {status}: {created}")
        return 1
    task_id = str(created["id"])
    print(f"queued task {task_id} on {created['harness']}")

    deadline = time.monotonic() + args.timeout
    detail: dict[str, Any] = created
    while time.monotonic() < deadline:
        status, detail = _call(base, f"/api/tasks/{task_id}", token=args.token)
        if status != 200:
            print(f"could not read task: HTTP {status}: {detail}")
            return 1
        if detail["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.2)

    print(f"task:   {task_id} ({detail.get('status')})")
    if detail.get("result_text"):
        print(f"result: {detail['result_text']}")
    if detail.get("error_message"):
        print(f"error:  {detail.get('error_code')}: {detail['error_message']}")
    print("events:")
    for event in detail.get("events", []):
        print(f"  [{event['type']}] {event['message']}")
    return 0 if detail.get("status") == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
