"""Create a schedule and a webhook, trigger both, and print their tasks.

Run from ``packages/harnessdeck-control``:

    python examples/automations.py
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from _shared import default_db

from harnessdeck_control import (
    ControlService,
    ScheduleRequest,
    WebhookRequest,
)


async def run(db_path: Path) -> None:
    service = ControlService(db_path, workers=2, scheduler_poll_seconds=0.05)
    await service.start()
    try:
        schedule = await service.create_schedule(
            ScheduleRequest(
                name="scheduled hello",
                prompt="hello from schedule",
                interval_seconds=3600,
                harness="mock",
                workspace=str(Path.cwd()),
                enabled=False,
            )
        )
        scheduled = await service.run_schedule_now(schedule.id)

        webhook = await service.create_webhook(
            WebhookRequest(
                name="ticket hook",
                prompt="Handle this support ticket.",
                harness="mock",
                workspace=str(Path.cwd()),
            )
        )
        print(f"webhook URL path: /api/hooks/{webhook.id}")
        hooked = await service.trigger_webhook(webhook.id, {"ticket": "TCK-1042"})

        for label, task in (("schedule task", scheduled), ("webhook task", hooked)):
            done = await service.wait_for_task(task.id, timeout=15)
            print(f"{label}: {done.status.value} | {done.result_text}")

        await service.delete_schedule(schedule.id)
        await service.delete_webhook(webhook.id)
    finally:
        await service.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(default_db("automations")), help="SQLite database path")
    args = parser.parse_args()
    asyncio.run(run(Path(args.db)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
