"""``ProtocolError`` error type."""

from ..harness_deck_error import HarnessDeckError


class ProtocolError(HarnessDeckError):
    """A harness adapter or codec violated the HarnessDeck contract."""
