"""``ResumePolicy`` enumeration."""

from enum import StrEnum


class ResumePolicy(StrEnum):
    """How ``start`` treats a supplied checkpoint."""

    NEW = "new"
    IF_AVAILABLE = "if_available"
    REQUIRE = "require"
