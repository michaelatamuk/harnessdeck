"""``TurnPhase`` enumeration."""

from enum import StrEnum


class TurnPhase(StrEnum):
    STARTED = "started"
    FINISHED = "finished"
    ABORTED = "aborted"
    FAILED = "failed"

TERMINAL_TURN_PHASES = frozenset({TurnPhase.FINISHED, TurnPhase.ABORTED, TurnPhase.FAILED})
