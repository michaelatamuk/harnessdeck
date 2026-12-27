"""Task execution over HarnessDeck Core's public Runtime API."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from harnessdeck import (
    ApprovalHandler,
    Checkpoint,
    HostTool,
    McpServerSpec,
    ResumePolicy,
    Runtime,
    Skill,
    ToolEvent,
    TurnLifecycle,
    TurnStatus,
)

from ..domain import TaskRequest, TaskResult


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    """Result of one executed task turn."""

    result: TaskResult
    native_session_id: str | None
    checkpoint: Checkpoint | None
    usage_total_tokens: int
    cost_micros: int
    currency: str | None
    duration_ms: int
    error_code: str | None = None
    error_message: str | None = None


class TaskExecutor:
    """Run one task turn through a HarnessDeck Core session.

    The executor is deliberately a thin wrapper over the public Runtime API.
    Durable queues, scheduling, approval records, and audit storage live in the
    Control service and store, not here.
    """

    def __init__(self, runtime: Runtime | None = None) -> None:
        self._runtime = runtime if runtime is not None else Runtime()

    async def execute(
        self,
        request: TaskRequest,
        *,
        approvals: ApprovalHandler | None = None,
        tools: Sequence[HostTool] | None = None,
        skills: Sequence[Skill] | None = None,
        mcp_servers: Sequence[McpServerSpec | Mapping[str, Any]] | None = None,
        checkpoint: Checkpoint | None = None,
        on_tool_event: Callable[[ToolEvent], None] | None = None,
        config: Mapping[str, Any] | None = None,
    ) -> ExecutionOutcome:
        """Run one turn, report tool events, and export a checkpoint if supported."""

        async with await self._runtime.open(
            request.harness,
            workspace=request.workspace,
            instructions=request.instructions,
            tools=list(tools or ()),
            skills=list(skills or ()),
            mcp_servers=list(mcp_servers or ()),
            approvals=approvals,
            checkpoint=checkpoint,
            resume_policy=ResumePolicy.REQUIRE if checkpoint is not None else ResumePolicy.NEW,
            config=dict(config or {}),
        ) as session:
            receipt = await session.send(request.prompt)
            terminal: TurnLifecycle | None = None
            async for envelope in session.turn_events(receipt.turn_id):
                payload = envelope.payload
                if isinstance(payload, ToolEvent):
                    if on_tool_event is not None:
                        on_tool_event(payload)
                elif isinstance(payload, TurnLifecycle) and payload.result is not None:
                    terminal = payload
            if terminal is None or terminal.result is None:
                raise RuntimeError("turn stream ended without a terminal result")
            result = terminal.result
            native_session_id = session.native_session_id
            exported: Checkpoint | None = None
            try:
                exported = await session.export_checkpoint()
            except Exception:
                exported = None
        return ExecutionOutcome(
            result=TaskResult(
                harness=request.harness,
                status=result.status.value,
                text=result.final_text or "",
            ),
            native_session_id=native_session_id,
            checkpoint=exported,
            usage_total_tokens=int(result.usage.total_tokens or 0),
            cost_micros=int(result.usage.cost_micros or 0),
            currency=result.usage.currency,
            duration_ms=int(result.duration_ms or 0),
            error_code=result.error.code if result.error is not None else (
                None if result.status is TurnStatus.COMPLETED else result.status.value
            ),
            error_message=result.error.message if result.error is not None else None,
        )

    async def run(self, request: TaskRequest) -> TaskResult:
        """Execute one task with the requested harness and return its text result."""

        outcome = await self.execute(request)
        return outcome.result


__all__ = ["ExecutionOutcome", "TaskExecutor"]
