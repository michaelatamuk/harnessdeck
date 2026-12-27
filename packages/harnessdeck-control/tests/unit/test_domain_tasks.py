"""Unit tests for Control task value objects."""

from __future__ import annotations

import pytest

from harnessdeck_control import TaskRequest


def test_task_request_normalizes_fields() -> None:
    request = TaskRequest(
        prompt="  remember cobalt  ",
        harness="  mock  ",
        workspace="  .  ",
        instructions="  be brief  ",
    )
    assert request.prompt == "remember cobalt"
    assert request.harness == "mock"
    assert request.workspace == "."
    assert request.instructions == "be brief"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"prompt": "  "},
        {"prompt": "x", "harness": "  "},
        {"prompt": "x", "workspace": "  "},
        {"prompt": "x", "instructions": 5},
    ],
)
def test_task_request_rejects_invalid_values(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        TaskRequest(**kwargs)  # type: ignore[arg-type]
