"""HarnessDeck Control - management layer built on HarnessDeck Core."""

__version__ = "0.1.0"

from .api import ControlServer
from .domain import (
    ApprovalRecord,
    ApprovalStatus,
    ConflictError,
    ControlError,
    EventRecord,
    NotFoundError,
    Schedule,
    ScheduleRequest,
    Task,
    TaskRequest,
    TaskResult,
    TaskStatus,
    ValidationError,
    Webhook,
    WebhookRequest,
)
from .executor import ExecutionOutcome, TaskExecutor
from .service import ControlService
from .store import SQLiteStore

__all__ = [
    "ApprovalRecord",
    "ApprovalStatus",
    "ConflictError",
    "ControlError",
    "ControlServer",
    "ControlService",
    "EventRecord",
    "ExecutionOutcome",
    "NotFoundError",
    "SQLiteStore",
    "Schedule",
    "ScheduleRequest",
    "Task",
    "TaskExecutor",
    "TaskRequest",
    "TaskResult",
    "TaskStatus",
    "ValidationError",
    "Webhook",
    "WebhookRequest",
    "__version__",
]
