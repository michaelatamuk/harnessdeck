"""Task, approval, and event value objects for the control layer."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from harnessdeck import McpServerSpec, Skill

from .task_options import normalize_mcp_servers, normalize_skills


class TaskStatus(StrEnum):
    """Lifecycle status of one managed task."""

    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ApprovalStatus(StrEnum):
    """Lifecycle status of one approval request."""

    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class TaskRequest:
    """One unit of work to run through a HarnessDeck Core harness."""

    prompt: str
    harness: str = "mock"
    workspace: str = "."
    instructions: str = ""
    title: str = ""
    priority: int = 0
    max_attempts: int = 1
    skills: tuple[Skill, ...] = ()
    mcp_servers: tuple[McpServerSpec, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("task prompt must be a non-empty string")
        if not isinstance(self.harness, str) or not self.harness.strip():
            raise ValueError("task harness must be a non-empty string")
        if not isinstance(self.workspace, str) or not self.workspace.strip():
            raise ValueError("task workspace must be a non-empty string")
        if not isinstance(self.instructions, str):
            raise ValueError("task instructions must be a string")
        if not isinstance(self.title, str):
            raise ValueError("task title must be a string")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("task priority must be an integer")
        if (
            isinstance(self.max_attempts, bool)
            or not isinstance(self.max_attempts, int)
            or not 1 <= self.max_attempts <= 10
        ):
            raise ValueError("task max_attempts must be an integer between 1 and 10")
        object.__setattr__(self, "prompt", self.prompt.strip())
        object.__setattr__(self, "harness", self.harness.strip())
        object.__setattr__(self, "workspace", self.workspace.strip())
        object.__setattr__(self, "instructions", self.instructions.strip())
        object.__setattr__(self, "title", self.title.strip())
        object.__setattr__(self, "skills", normalize_skills(self.skills))
        object.__setattr__(self, "mcp_servers", normalize_mcp_servers(self.mcp_servers))


@dataclass(frozen=True, slots=True)
class TaskResult:
    """Outcome of one executed task turn."""

    harness: str
    status: str
    text: str


@dataclass(frozen=True, slots=True)
class Task:
    """A persisted managed task."""

    id: str
    title: str
    prompt: str
    harness: str
    workspace: str
    instructions: str
    status: TaskStatus
    created_at: str
    updated_at: str
    result_text: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    native_session_id: str | None = None
    checkpoint_saved: bool = False
    priority: int = 0
    attempt: int = 1
    max_attempts: int = 1
    skills: tuple[Skill, ...] = ()
    mcp_servers: tuple[McpServerSpec, ...] = ()
    total_tokens: int = 0
    cost_micros: int = 0
    currency: str | None = None
    duration_ms: int = 0
    checkpoint_fingerprint: str | None = None
    owner: str = "local"


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    """A persisted host approval request."""

    id: str
    task_id: str
    request_id: str
    tool_name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)
    reason: str | None = None
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: str = ""
    resolved_at: str | None = None
    resolution_reason: str | None = None
    attempt: int = 1
    action_fingerprint: str = ""


@dataclass(frozen=True, slots=True)
class EventRecord:
    """One persisted task event for live views and audit."""

    id: int
    task_id: str
    type: str
    message: str
    data: Mapping[str, Any]
    created_at: str


__all__ = [
    "ApprovalRecord",
    "ApprovalStatus",
    "EventRecord",
    "Task",
    "TaskRequest",
    "TaskResult",
    "TaskStatus",
]
