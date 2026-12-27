"""``ConfigurationError`` error type."""

from ..harness_deck_error import HarnessDeckError


class ConfigurationError(HarnessDeckError):
    """Invalid harness adapter or runtime configuration."""
