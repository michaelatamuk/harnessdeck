"""``CheckpointError`` error type."""

from ..harness_deck_error import HarnessDeckError


class CheckpointError(HarnessDeckError):
    """A checkpoint is missing, invalid, or incompatible."""
