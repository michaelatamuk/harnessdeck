"""``LifecyclePhase`` enumeration."""

from enum import StrEnum


class LifecyclePhase(StrEnum):
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    ABORTED = "aborted"
