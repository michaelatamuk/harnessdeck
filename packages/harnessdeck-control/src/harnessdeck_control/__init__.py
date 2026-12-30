"""HarnessDeck Control - management layer built on HarnessDeck Core."""

__version__ = "0.1.0"

from .api import ControlServer
from .domain import (
    ApprovalRecord,
    ApprovalStatus,
    ConflictError,
    ControlError,
    DeliveryRecord,
    DeliveryStatus,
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
from .plugins import (
    BaseControlPlugin,
    ControlPlugin,
    ControlProfile,
    load_entry_point_plugins,
    load_plugin,
    load_plugins,
)
from .service import ControlService
from .store import SQLiteStore

__all__ = [
    "ApprovalRecord",
    "ApprovalStatus",
    "BaseControlPlugin",
    "ConflictError",
    "ControlError",
    "ControlPlugin",
    "ControlProfile",
    "ControlServer",
    "ControlService",
    "DeliveryRecord",
    "DeliveryStatus",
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
    "load_entry_point_plugins",
    "load_plugin",
    "load_plugins",
]
