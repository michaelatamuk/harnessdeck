"""Seed a local demo database and serve the Control dashboard.

Run from ``packages/harnessdeck-control``:

    python examples/dashboard_demo.py --reset
    # open http://127.0.0.1:8787

Use ``--seed-only`` to create the demo tasks and exit without starting the server.
For live openJiuwen/DeepSeek tasks, start the dashboard with ``hd-control serve
--opencode-config <path>`` instead.
"""

from __future__ import annotations

import argparse
import threading
from pathlib import Path

from _shared import default_db

from harnessdeck_control import ControlServer, TaskRequest


def _remove_db(db_path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.exists():
            candidate.unlink()


def seed_tasks(server: ControlServer, workspace: Path) -> None:
    service = server.service

    async def _submit(prompt: str, title: str = "") -> str:
        task = await service.submit(
            TaskRequest(
                prompt=prompt,
                harness="mock",
                workspace=str(workspace),
                title=title,
            )
        )
        return task.id

    def _wait(task_id: str) -> None:
        server.call(service.wait_for_task(task_id, timeout=15))

    hello = server.call(_submit("hello control"))
    _wait(hello)
    remember = server.call(_submit("remember cobalt", title="checkpoint demo"))
    _wait(remember)
    approval = server.call(
        _submit(
            'tool:deploy {"approval": true, "target": "staging"}',
            title="deploy staging (needs approval)",
        )
    )
    server.call(service.wait_for_pending_approval(approval, timeout=15))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="bind address")
    parser.add_argument("--port", type=int, default=8787, help="bind port")
    parser.add_argument("--db", default=str(default_db("demo")), help="SQLite database path")
    parser.add_argument("--reset", action="store_true", help="delete the demo database first")
    parser.add_argument(
        "--seed-only",
        action="store_true",
        help="seed the database and exit without serving the dashboard",
    )
    args = parser.parse_args()
    db_path = Path(args.db).expanduser().resolve()
    if args.reset:
        _remove_db(db_path)

    server = ControlServer(db_path=db_path, host=args.host, port=args.port)
    server.start()
    try:
        seed_tasks(server, Path.cwd())
        if args.seed_only:
            print(f"Seeded demo tasks in {db_path}")
            return 0
        print(f"HarnessDeck Control demo running at {server.base_url}")
        print(f"Database: {db_path}")
        print("Press Ctrl+C to stop.")
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
