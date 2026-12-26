"""``StateError`` error type."""

from ..harness_deck_error import HarnessDeckError


class StateError(HarnessDeckError):
    """The operation is not valid in the current lifecycle state."""
