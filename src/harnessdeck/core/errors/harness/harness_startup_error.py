"""``HarnessStartupError`` error type."""

from ..harness_deck_error import HarnessDeckError


class HarnessStartupError(HarnessDeckError):
    """A harness adapter failed to open its native session."""
