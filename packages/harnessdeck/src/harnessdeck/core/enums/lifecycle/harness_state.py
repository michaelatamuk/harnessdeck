"""``HarnessState`` enumeration."""

from enum import StrEnum


class HarnessState(StrEnum):
    """Lifecycle state of one harness instance."""

    NEW = "new"
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    FAILED = "failed"
