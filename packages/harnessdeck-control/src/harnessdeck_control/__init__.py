"""HarnessDeck Control - management layer built on HarnessDeck Core."""

from .domain import TaskRequest, TaskResult
from .executor import TaskExecutor

__version__ = "0.1.0"

__all__ = ["TaskExecutor", "TaskRequest", "TaskResult", "__version__"]
