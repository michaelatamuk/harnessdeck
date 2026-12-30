"""Demonstrate named owner tokens isolating tasks over the HTTP API.

Run from ``packages/harnessdeck-control``:

    python examples/owner_scoping.py
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

from _shared import default_db

from harnessdeck_control import ControlServer, TaskRequest


def _get(url: str, token: str) -> dict[str, object]:
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(default_db("owner-scoping")), help="SQLite database path")
    args = parser.parse_args()
    with ControlServer(
        db_path=Path(args.db),
        port=0,
        workers=1,
        tokens={"alice": "alice-token", "bob": "bob-token"},
    ) as server:
        base = server.base_url
        # Create tasks through the service so the example does not depend on polling.
        server.call(
            server.service.submit(
                TaskRequest(prompt="hello alice", harness="mock", workspace=str(Path.cwd())),
                owner="alice",
            )
        )
        server.call(
            server.service.submit(
                TaskRequest(prompt="hello bob", harness="mock", workspace=str(Path.cwd())),
                owner="bob",
            )
        )
        alice_tasks = _get(f"{base}/api/tasks", "alice-token")["tasks"]
        bob_tasks = _get(f"{base}/api/tasks", "bob-token")["tasks"]
        print(f"alice sees: {[task['prompt'] for task in alice_tasks]}")
        print(f"bob sees:   {[task['prompt'] for task in bob_tasks]}")
        print(f"isolated: {len(alice_tasks) == 1 and len(bob_tasks) == 1}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
