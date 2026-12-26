"""``HarnessNotFoundError`` error type."""

from ..harness_deck_error import HarnessDeckError


class HarnessNotFoundError(HarnessDeckError):
    """No harness is registered under the requested name."""
