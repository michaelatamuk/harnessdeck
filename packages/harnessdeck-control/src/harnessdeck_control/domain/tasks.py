"""Task request and result value objects for the control layer."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TaskRequest:
    """One unit of work to run through a HarnessDeck Core harness."""

    prompt: str
    harness: str = "mock"
    workspace: str = "."
    instructions: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("task prompt must be a non-empty string")
        if not isinstance(self.harness, str) or not self.harness.strip():
            raise ValueError("task harness must be a non-empty string")
        if not isinstance(self.workspace, str) or not self.workspace.strip():
            raise ValueError("task workspace must be a non-empty string")
        if not isinstance(self.instructions, str):
            raise ValueError("task instructions must be a string")
        object.__setattr__(self, "prompt", self.prompt.strip())
        object.__setattr__(self, "harness", self.harness.strip())
        object.__setattr__(self, "workspace", self.workspace.strip())
        object.__setattr__(self, "instructions", self.instructions.strip())


@dataclass(frozen=True, slots=True)
class TaskResult:
    """Outcome of one executed task."""

    harness: str
    status: str
    text: str


__all__ = ["TaskRequest", "TaskResult"]
