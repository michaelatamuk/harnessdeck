"""Exercise idempotent submission, delivery receipts, and outcome metrics.

Run from ``packages/harnessdeck-control``:

    python examples/durability.py
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from _shared import default_db

from harnessdeck_control import ControlService, TaskRequest


async def run(db_path: Path) -> None:
    service = ControlService(db_path, workers=1)
    await service.start()
    try:
        request = TaskRequest(
            prompt="hello durable control",
            harness="mock",
            workspace=str(Path.cwd()),
        )
        task = await service.submit(request, idempotency_key="durability-demo")
        replay = await service.submit(request, idempotency_key="durability-demo")
        print(f"idempotent replay: {task.id == replay.id} ({task.id})")

        done = await service.wait_for_task(task.id, timeout=15)
        print(f"task: {done.status.value} -> {done.result_text}")

        delivery = service.list_deliveries(task_id=done.id)[0]
        print(f"delivery: {delivery.kind} {delivery.status.value}")
        acked = await service.ack_delivery(delivery.id, receipt="demo-consumer")
        print(f"delivery acknowledged: {acked.status.value} ({acked.receipt})")

        metrics = service.metrics(owner="local")
        tasks = metrics["tasks"]
        delivered = metrics["deliveries"].get("delivered", 0)
        print(f"metrics: tasks={tasks['total']} tokens={tasks['total_tokens']} delivered={delivered}")
    finally:
        await service.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(default_db("durability")), help="SQLite database path")
    args = parser.parse_args()
    asyncio.run(run(Path(args.db)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
