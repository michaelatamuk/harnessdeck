"""``HarnessTurnError`` error type."""

from collections.abc import Mapping
from typing import Any

from ..harness_deck_error import HarnessDeckError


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
