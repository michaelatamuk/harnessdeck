"""Show two approval-gated tasks decided by a host policy.

Staging is auto-approved; production is denied. The same approval inbox and
worker pool handle both tasks concurrently.

Run from ``packages/harnessdeck-control``:

    python examples/approvals.py
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from _shared import default_db, wait_for_pending_approval

from harnessdeck_control import ControlService, TaskRequest


async def run(db_path: Path) -> None:
    service = ControlService(db_path, workers=2)
    await service.start()
    try:
        staging = await service.submit(
            TaskRequest(
                prompt='tool:deploy {"approval": true, "target": "staging"}',
                harness="mock",
                workspace=str(Path.cwd()),
                title="deploy staging",
            )
        )
        production = await service.submit(
            TaskRequest(
                prompt='tool:deploy {"approval": true, "target": "production"}',
                harness="mock",
                workspace=str(Path.cwd()),
                title="deploy production",
            )
        )

        for task, target in ((staging, "staging"), (production, "production")):
            approval = await wait_for_pending_approval(service, task.id)
            allowed = target != "production"
            reason = "staging is allowed" if allowed else "production needs a person"
            resolved = await service.resolve_approval(
                approval.id, approved=allowed, reason=reason
            )
            print(
                f"{target}: approval {resolved.status.value} for "
                f"{resolved.tool_name}({dict(resolved.arguments)})"
            )

        for label, task in (("staging", staging), ("production", production)):
            done = await service.wait_for_task(task.id, timeout=15)
            print(f"{label} task: {done.status.value} | {done.result_text}")
    finally:
        await service.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(default_db("approvals")), help="SQLite database path")
    args = parser.parse_args()
    asyncio.run(run(Path(args.db)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
