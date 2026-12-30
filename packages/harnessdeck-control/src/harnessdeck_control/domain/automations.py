"""Schedule and webhook trigger value objects for Control automations."""

from __future__ import annotations

import math
from dataclasses import dataclass


def _validate_target(
    prompt: str,
    harness: str,
    workspace: str,
    instructions: str,
    name: str,
    enabled: bool,
) -> None:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")
    if not isinstance(harness, str) or not harness.strip():
        raise ValueError("harness must be a non-empty string")
    if not isinstance(workspace, str) or not workspace.strip():
        raise ValueError("workspace must be a non-empty string")
    if not isinstance(instructions, str):
        raise ValueError("instructions must be a string")
    if not isinstance(name, str):
        raise ValueError("name must be a string")
    if not isinstance(enabled, bool):
        raise ValueError("enabled must be a boolean")


@dataclass(frozen=True, slots=True)
class ScheduleRequest:
    """Input for creating one fixed-interval scheduled task."""

    prompt: str
    interval_seconds: float
    harness: str = "mock"
    workspace: str = "."
    instructions: str = ""
    name: str = ""
    enabled: bool = True

    def __post_init__(self) -> None:
        _validate_target(
            self.prompt, self.harness, self.workspace, self.instructions, self.name, self.enabled
        )
        interval = self.interval_seconds
        if (
            isinstance(interval, bool)
            or not isinstance(interval, (int, float))
            or not math.isfinite(float(interval))
            or float(interval) <= 0
        ):
            raise ValueError("interval_seconds must be a positive number")
        object.__setattr__(self, "interval_seconds", float(interval))
        object.__setattr__(self, "prompt", self.prompt.strip())
        object.__setattr__(self, "harness", self.harness.strip())
        object.__setattr__(self, "workspace", self.workspace.strip())
        object.__setattr__(self, "instructions", self.instructions.strip())
        object.__setattr__(self, "name", self.name.strip())


@dataclass(frozen=True, slots=True)
class Schedule:
    """A persisted recurring schedule."""

    id: str
    name: str
    prompt: str
    harness: str
    workspace: str
    instructions: str
    interval_seconds: float
    enabled: bool
    next_run_at: str
    created_at: str
    updated_at: str
    last_run_at: str | None = None
    last_task_id: str | None = None
    owner: str = "local"


@dataclass(frozen=True, slots=True)
class WebhookRequest:
    """Input for creating one webhook-triggered task template."""

    prompt: str
    harness: str = "mock"
    workspace: str = "."
    instructions: str = ""
    name: str = ""
    enabled: bool = True

    def __post_init__(self) -> None:
        _validate_target(
            self.prompt, self.harness, self.workspace, self.instructions, self.name, self.enabled
        )
        object.__setattr__(self, "prompt", self.prompt.strip())
        object.__setattr__(self, "harness", self.harness.strip())
        object.__setattr__(self, "workspace", self.workspace.strip())
        object.__setattr__(self, "instructions", self.instructions.strip())
        object.__setattr__(self, "name", self.name.strip())


@dataclass(frozen=True, slots=True)
class Webhook:
    """A persisted webhook trigger with an unguessable URL id."""

    id: str
    name: str
    prompt: str
    harness: str
    workspace: str
    instructions: str
    enabled: bool
    created_at: str
    updated_at: str
    last_triggered_at: str | None = None
    last_task_id: str | None = None
    owner: str = "local"


__all__ = ["Schedule", "ScheduleRequest", "Webhook", "WebhookRequest"]
