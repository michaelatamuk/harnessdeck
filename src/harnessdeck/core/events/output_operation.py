"""``OutputOperation`` enumeration."""

from enum import StrEnum


class OutputOperation(StrEnum):
    DELTA = "delta"
    SNAPSHOT = "snapshot"
    FINAL = "final"
