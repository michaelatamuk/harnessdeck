"""Control-layer error hierarchy."""

from __future__ import annotations


class ControlError(Exception):
    """Base error for HarnessDeck Control operations."""


class NotFoundError(ControlError):
    """Requested control resource does not exist."""


class ConflictError(ControlError):
    """Requested control operation conflicts with current state."""


class ValidationError(ControlError):
    """Invalid control request input."""


__all__ = ["ConflictError", "ControlError", "NotFoundError", "ValidationError"]
