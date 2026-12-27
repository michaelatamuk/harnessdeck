"""Run one task through ControlService and print its events.

Run from ``packages/harnessdeck-control``:

    python examples/quickstart.py
    python examples/quickstart.py --db .harnessdeck/quick.db
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from _shared import default_db

from harnessdeck_control import ControlService, TaskRequest


async def run(db_path: Path) -> None:
    service = ControlService(db_path)
    await service.start()
    try:
        task = await service.submit(
            TaskRequest(
                prompt="hello control",
                harness="mock",
                workspace=str(Path.cwd()),
            )
        )
        done = await service.wait_for_task(task.id, timeout=15)
        print(f"task:   {done.id} ({done.status.value})")
        print(f"result: {done.result_text}")
        print("events:")
        for event in service.list_events(task_id=done.id):
            print(f"  [{event.type}] {event.message}")
    finally:
        await service.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(default_db("quickstart")), help="SQLite database path")
    args = parser.parse_args()
    asyncio.run(run(Path(args.db)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
