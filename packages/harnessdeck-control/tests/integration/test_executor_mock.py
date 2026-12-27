"""Control executes a task through HarnessDeck Core's public Runtime API."""

from __future__ import annotations

from harnessdeck_control import TaskExecutor, TaskRequest


async def test_executor_runs_a_mock_task() -> None:
    executor = TaskExecutor()
    result = await executor.run(TaskRequest(prompt="remember cobalt", harness="mock"))
    assert result.harness == "mock"
    assert result.status == "completed"
    assert result.text == "Stored: cobalt"
