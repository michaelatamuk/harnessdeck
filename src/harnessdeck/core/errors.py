"""Exception hierarchy for HarnessDeck."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class HarnessDeckError(Exception):
    """Base class for all HarnessDeck errors."""


class ConfigurationError(HarnessDeckError):
    """Invalid harness adapter or runtime configuration."""


class HarnessNotFoundError(HarnessDeckError):
    """No harness is registered under the requested name."""


class UnsupportedCapabilityError(HarnessDeckError):
    """The harness adapter does not support the requested operation."""


class StateError(HarnessDeckError):
    """The operation is not valid in the current lifecycle state."""


class ProtocolError(HarnessDeckError):
    """A harness adapter or codec violated the HarnessDeck contract."""


class CheckpointError(HarnessDeckError):
    """A checkpoint is missing, invalid, or incompatible."""


class HarnessStartupError(HarnessDeckError):
    """A harness adapter failed to open its native session."""


class HarnessTurnError(HarnessDeckError):
    """A harness adapter reports a safe, structured failure for the active turn."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "harness_error",
        category: str = "harness",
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
    """Adapters raise this from a turn hook after an abort request."""

    def __init__(self, finish_reason: str = "aborted") -> None:
        super().__init__(finish_reason)
        self.finish_reason = finish_reason
