"""``TurnStatus`` enumeration."""

from enum import StrEnum


class TurnStatus(StrEnum):
    """Terminal status of a turn."""

    COMPLETED = "completed"
    ABORTED = "aborted"
    FAILED = "failed"
