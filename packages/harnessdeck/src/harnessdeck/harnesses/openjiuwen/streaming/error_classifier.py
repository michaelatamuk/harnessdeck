"""Classification of openJiuwen/provider error messages into safe turn errors."""

from __future__ import annotations

_AUTH_TOKENS = ("401", "invalid api key", "incorrect api key", "unauthorized", "authentication")
_FORBIDDEN_TOKENS = ("403", "forbidden", "access denied", "model_access_denied", "permission denied")
_RATE_LIMIT_TOKENS = ("429", "rate limit", "rate_limit", "too many requests")
_PROVIDER_TOKENS = (
    "500",
    "502",
    "503",
    "504",
    "server error",
    "upstream",
    "unavailable",
    "timeout",
    "timed out",
    "connection reset",
    "connection refused",
)


def classify_openjiuwen_error(message: str) -> tuple[str, str, bool]:
    """Return ``(code, category, retryable)`` for an error message."""

    lowered = message.lower()
    if any(token in lowered for token in _AUTH_TOKENS):
        return "openjiuwen_auth_error", "authentication", False
    if any(token in lowered for token in _FORBIDDEN_TOKENS):
        return "openjiuwen_auth_error", "authorization", False
    if any(token in lowered for token in _RATE_LIMIT_TOKENS):
        return "openjiuwen_rate_limited", "rate_limit", True
    if any(token in lowered for token in _PROVIDER_TOKENS):
        return "openjiuwen_provider_unavailable", "provider", True
    return "openjiuwen_turn_error", "harness", False


__all__ = ["classify_openjiuwen_error"]
