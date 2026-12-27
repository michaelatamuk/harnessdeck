"""Minimal task executor built on HarnessDeck Core's public API."""

from __future__ import annotations

from harnessdeck import Runtime

from ..domain import TaskRequest, TaskResult


class TaskExecutor:
    """Run one task through a HarnessDeck Core session.

    This is the seed for the Control worker layer. Durable queues, scheduling,
    approval inboxes, checkpoints, and audit storage belong in later layers.
    """

    def __init__(self, runtime: Runtime | None = None) -> None:
        self._runtime = runtime if runtime is not None else Runtime()

    async def run(self, request: TaskRequest) -> TaskResult:
        """Execute one task with the requested harness and return its text result."""

        async with await self._runtime.open(
            request.harness,
            workspace=request.workspace,
            instructions=request.instructions,
        ) as session:
            result = await session.run(request.prompt)
        return TaskResult(
            harness=request.harness,
            status=result.status.value,
            text=result.final_text or "",
        )


__all__ = ["TaskExecutor"]
