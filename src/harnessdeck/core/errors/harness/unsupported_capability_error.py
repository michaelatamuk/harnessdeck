"""``UnsupportedCapabilityError`` error type."""

from ..harness_deck_error import HarnessDeckError


class UnsupportedCapabilityError(HarnessDeckError):
    """The harness adapter does not support the requested operation."""
