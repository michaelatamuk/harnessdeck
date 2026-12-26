"""``OutputChannel`` enumeration."""

from enum import StrEnum


class OutputChannel(StrEnum):
    ANSWER = "answer"
    REASONING = "reasoning"
    SYSTEM = "system"
