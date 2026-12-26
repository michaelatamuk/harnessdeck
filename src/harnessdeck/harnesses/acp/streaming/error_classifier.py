"""Safe error classification for ACP JSON-RPC and transport failures."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ..support.serialization import json_safe, safe_error_message
from ..transport.rpc import AcpRpcError

_SESSION_TOKENS = (
    "resource not found",
    "session not found",
    "unknown session",
    "no such session",
    "session does not exist",
    "session is not active",
)
_AUTH_TOKENS = (
    "401",
    "403",
    "unauthorized",
    "invalid api key",
    "authentication",
    "auth_required",
    "authentication required",
)
_RATE_TOKENS = ("429", "rate limit", "too many requests")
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


def classify_acp_error(
    exc: BaseException | str,
    *,
    code: int | None = None,
    data: Any = None,
) -> HarnessTurnError:
    """Map an ACP RPC error, transport error, or message to a safe HarnessTurnError."""

    if isinstance(exc, HarnessTurnError):
        return exc
    details: dict[str, Any] = {}
    if isinstance(exc, AcpRpcError):
        raw_code: Any = exc.code
        message = safe_error_message(exc.message)
        raw_data: Any = exc.data
    else:
        raw_code = code
        message = safe_error_message(exc)
        raw_data = data
    lowered = message.lower()
    if raw_code is not None and isinstance(raw_code, int):
        details["rpc_code"] = raw_code
    if raw_data is not None:
        details["data"] = json_safe(raw_data)
    if raw_code == -32000 or "auth_required" in lowered or (
        "authentication required" in lowered
    ):
        return HarnessTurnError(
            message, code="acp_auth_required", category="authentication", details=details
        )
    if any(token in lowered for token in _AUTH_TOKENS):
        return HarnessTurnError(
            message, code="acp_auth_error", category="authentication", details=details
        )
    if raw_code == -32002 or any(token in lowered for token in _SESSION_TOKENS):
        return HarnessTurnError(
            message,
            code="acp_session_unavailable",
            category="checkpoint",
            details=details,
        )
    if raw_code == -32601 or "method not found" in lowered or "not supported" in lowered:
        return HarnessTurnError(
            message, code="acp_unsupported", category="protocol", details=details
        )
    if raw_code == -32602 or "invalid params" in lowered:
        return HarnessTurnError(
            message, code="acp_invalid_params", category="protocol", details=details
        )
    if raw_code == -32800 or "request cancelled" in lowered:
        return HarnessTurnError(
            message, code="acp_cancelled", category="harness", details=details
        )
    if raw_code == -32001 or "timed out" in lowered or "timeout" in lowered:
        return HarnessTurnError(
            message, code="acp_timeout", category="harness", retryable=True, details=details
        )
    if any(token in lowered for token in _RATE_TOKENS):
        return HarnessTurnError(
            message,
            code="acp_rate_limited",
            category="rate_limit",
            retryable=True,
            details=details,
        )
    if any(token in lowered for token in _PROVIDER_TOKENS):
        return HarnessTurnError(
            message,
            code="acp_provider_unavailable",
            category="provider",
            retryable=True,
            details=details,
        )
    return HarnessTurnError(message, code="acp_error", category="harness", details=details)


def classify_acp_data_error(data: Any, fallback: str) -> HarnessTurnError:
    """Classify an error payload that only carries a message/data object."""

    if isinstance(data, Mapping):
        message = data.get("message")
        if isinstance(message, str) and message.strip():
            return classify_acp_error(message, data=data)
    return classify_acp_error(fallback)


__all__ = ["classify_acp_data_error", "classify_acp_error"]
