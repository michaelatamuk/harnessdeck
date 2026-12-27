"""Save a checkpoint with one task, then resume the same task with a new prompt.

Run from ``packages/harnessdeck-control``:

    python examples/checkpoint_resume.py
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
                prompt="remember cobalt",
                harness="mock",
                workspace=str(Path.cwd()),
                title="checkpoint demo",
            )
        )
        first = await service.wait_for_task(task.id, timeout=15)
        print(f"first run: {first.result_text!r} (checkpoint saved: {first.checkpoint_saved})")

        await service.resume_task(task.id, prompt="recall")
        second = await service.wait_for_task(task.id, timeout=15)
        print(f"resumed:   {second.result_text!r} (checkpoint saved: {second.checkpoint_saved})")
    finally:
        await service.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(default_db("checkpoint")), help="SQLite database path")
    args = parser.parse_args()
    asyncio.run(run(Path(args.db)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
