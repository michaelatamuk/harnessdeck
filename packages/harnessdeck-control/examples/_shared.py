"""Small helpers shared by the HarnessDeck Control examples."""

from __future__ import annotations

from pathlib import Path

from harnessdeck_control import ApprovalRecord, ApprovalStatus, ControlService


def default_db(name: str) -> Path:
    """Return a repo-local, gitignored default database path."""

    return Path.cwd() / ".harnessdeck" / f"control-{name}.db"


async def wait_for_pending_approval(
    service: ControlService,
    task_id: str,
    *,
    timeout: float = 15.0,
) -> ApprovalRecord:
    """Wait until a task has one pending approval."""

    import asyncio

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        pending = service.list_approvals(status=ApprovalStatus.PENDING, task_id=task_id)
        if pending:
            return pending[0]
        if loop.time() >= deadline:
            raise TimeoutError(f"no pending approval for task {task_id}")
        await asyncio.sleep(0.02)
