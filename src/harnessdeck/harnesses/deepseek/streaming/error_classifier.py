"""Safe error classification for DeepSeek SDK and runtime failures."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ..support.serialization import json_safe, safe_error_message

_SESSION_UNAVAILABLE_TOKENS = (
    "session not found",
    "session is missing",
    "unknown session",
    "no such session",
    "session does not exist",
    "missing, unreadable, incompatible, or occupied",
    "could not restore",
)
_AUTH_TOKENS = ("401", "403", "unauthorized", "invalid api key", "authentication")
_RATE_LIMIT_TOKENS = ("429", "rate limit", "too many requests")
_PROVIDER_TOKENS = (
    "500",
    "502",
    "503",
    "504",
    "server error",
    "overloaded",
    "unavailable",
    "provider failure",
)


def classify_deepseek_error(
    exc: BaseException, sdk: Mapping[str, Any] | None = None
) -> HarnessTurnError:
    """Map SDK/runtime exceptions to a safe HarnessTurnError."""

    if isinstance(exc, HarnessTurnError):
        return exc
    sdk = sdk or {}
    protocol = sdk.get("SdkProtocolError")
    transport = sdk.get("TransportClosedError")
    message = safe_error_message(exc)
    lowered = message.lower()
    if protocol is not None and isinstance(exc, protocol):
        return HarnessTurnError(message, code="deepseek_protocol_error", category="protocol")
    if transport is not None and isinstance(exc, transport):
        return HarnessTurnError(message, code="deepseek_transport_error", category="harness")
    if isinstance(exc, TimeoutError):
        return HarnessTurnError(
            message, code="deepseek_timeout", category="harness", retryable=True
        )
    code = getattr(exc, "code", None)
    data = getattr(exc, "data", None)
    details: dict[str, Any] = {}
    if isinstance(data, Mapping):
        details = {"data": json_safe(dict(data))}
    if code is not None:
        details.setdefault("rpc_code", code)
    if any(token in lowered for token in _SESSION_UNAVAILABLE_TOKENS):
        return HarnessTurnError(
            message, code="deepseek_session_unavailable", category="checkpoint", details=details
        )
    if any(token in lowered for token in _AUTH_TOKENS):
        return HarnessTurnError(
            message, code="deepseek_auth_error", category="authentication", details=details
        )
    if any(token in lowered for token in _RATE_LIMIT_TOKENS):
        return HarnessTurnError(
            message,
            code="deepseek_rate_limited",
            category="rate_limit",
            retryable=True,
            details=details,
        )
    if any(token in lowered for token in _PROVIDER_TOKENS):
        return HarnessTurnError(
            message,
            code="deepseek_provider_unavailable",
            category="provider",
            retryable=True,
            details=details,
        )
    if "timed out" in lowered or "timeout" in lowered:
        return HarnessTurnError(
            message, code="deepseek_timeout", category="harness", retryable=True, details=details
        )
    return HarnessTurnError(message, code="deepseek_error", category="harness", details=details)


def classify_deepseek_turn_error(reason: Mapping[str, Any]) -> HarnessTurnError:
    """Classify a failed ``turn/end`` reason object."""

    error = reason.get("error")
    if not isinstance(error, Mapping):
        return HarnessTurnError("deepseek turn failed", code="deepseek_error", category="harness")
    message = error.get("message")
    if not isinstance(message, str) or not message.strip():
        message = "deepseek turn failed"
    classified = classify_deepseek_error(RuntimeError(message))
    failure_code = error.get("code")
    if not isinstance(failure_code, (str, int)):
        return classified
    details = dict(classified.details)
    details["failure_code"] = failure_code
    return HarnessTurnError(
        classified.message,
        code=classified.code,
        category=classified.category,
        retryable=classified.retryable,
        details=details,
    )


__all__ = ["classify_deepseek_error", "classify_deepseek_turn_error"]
