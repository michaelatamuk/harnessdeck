"""``AbortMode`` enumeration."""

from enum import StrEnum


class AbortMode(StrEnum):
    """How aggressively an active turn should be stopped."""

    GRACEFUL = "graceful"
    FORCE = "force"
