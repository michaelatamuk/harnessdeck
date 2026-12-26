"""Exception hierarchy for HarnessDeck."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class HarnessDeckError(Exception):
    """Base class for all HarnessDeck errors."""


class ConfigurationError(HarnessDeckError):
    """Invalid driver or runtime configuration."""


class DriverNotFoundError(HarnessDeckError):
    """No driver is registered under the requested name."""


class UnsupportedCapabilityError(HarnessDeckError):
    """The driver does not support the requested operation."""


class StateError(HarnessDeckError):
    """The operation is not valid in the current lifecycle state."""


class ProtocolError(HarnessDeckError):
    """A driver or codec violated the HarnessDeck contract."""


class CheckpointError(HarnessDeckError):
    """A checkpoint is missing, invalid, or incompatible."""


class ProviderStartupError(HarnessDeckError):
    """A driver failed to open its native session."""


class ProviderTurnError(HarnessDeckError):
    """A driver reports a safe, structured failure for the active turn."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "provider_error",
        category: str = "provider",
        retryable: bool = False,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.category = category
        self.retryable = retryable
        self.details = dict(details or {})


class TurnAborted(Exception):
    """Drivers raise this from a turn hook after an abort request."""

    def __init__(self, finish_reason: str = "aborted") -> None:
        super().__init__(finish_reason)
        self.finish_reason = finish_reason
