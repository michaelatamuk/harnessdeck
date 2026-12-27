"""Safe error classification for Codex app-server and turn failures."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ..app_server.rpc import CodexRpcError
from ..support.serialization import json_safe, safe_error_message

_USAGE_LIMIT_INFO = frozenset(
    {
        "usagelimitexceeded",
        "sessionbudgetexceeded",
        "apikeyspendlimitexceeded",
        "projectspendlimitexceeded",
        "organizationspendlimitexceeded",
        "gatewayspendlimitexceeded",
        "toomanydenials",
    }
)
_RATE_LIMIT_INFO = frozenset({"ratelimitexceeded"})
_OVERLOAD_INFO = frozenset(
    {
        "serveroverloaded",
        "internalservererror",
        "flexunavailable",
        "policycapacityunavailable",
    }
)


def classify_codex_error(
    error: BaseException | str,
    *,
    code: Any = None,
    error_info: Any = None,
) -> HarnessTurnError:
    """Map a Codex RPC error, turn error, or exception to a safe HarnessTurnError."""

    if isinstance(error, HarnessTurnError):
        return error
    data: Mapping[str, Any] = {}
    if isinstance(error, CodexRpcError):
        raw_code: Any = error.code
        message = safe_error_message(error.message)
        if isinstance(error.data, Mapping):
            data = error.data
    else:
        raw_code = code
        message = safe_error_message(error)
    lowered = message.lower()
    info_key, http_status = _normalize_info(error_info)
    data_type = str(data.get("type") or "").lower().replace("_", "")

    if "user_input_unavailable" in lowered or "no user-input handler" in lowered:
        return HarnessTurnError(
            message,
            code="user_input_unavailable",
            category="interaction",
        )
    if "user_input_handler_failed" in lowered or "user-input handler failed" in lowered:
        return HarnessTurnError(
            message,
            code="user_input_handler_failed",
            category="interaction",
        )
    if data_type in {"modelprovidernotconfigured"} or (
        "model provider" in lowered and "not configured" in lowered
    ):
        return HarnessTurnError(
            message, code="codex_model_provider_unavailable", category="configuration"
        )
    if (
        "threadnotfound" in data_type
        or "sessionnotfound" in data_type
        or "rolloutnotfound" in data_type
        or any(
            token in lowered
            for token in (
                "thread not found",
                "no rollout found",
                "no such thread",
                "thread does not exist",
                "failed to load thread",
                "unknown thread",
            )
        )
    ):
        return HarnessTurnError(message, code="codex_thread_unavailable", category="checkpoint")
    if info_key == "unauthorized" or http_status in {401, 403} or any(
        token in lowered
        for token in ("401", "403", "unauthorized", "invalid api key", "authentication")
    ):
        return HarnessTurnError(message, code="codex_auth_error", category="authentication")
    if info_key in _USAGE_LIMIT_INFO:
        return HarnessTurnError(message, code="codex_usage_limit", category="rate_limit")
    if info_key in _RATE_LIMIT_INFO or http_status == 429 or any(
        token in lowered for token in ("429", "rate limit", "too many requests")
    ):
        return HarnessTurnError(
            message, code="codex_rate_limited", category="rate_limit", retryable=True
        )
    if info_key == "contextwindowexceeded":
        return HarnessTurnError(
            message, code="codex_context_window_exceeded", category="provider"
        )
    if info_key == "modelnotfound":
        return HarnessTurnError(message, code="codex_model_unavailable", category="provider")
    if info_key == "sandboxerror":
        return HarnessTurnError(message, code="codex_sandbox_error", category="harness")
    if info_key in _OVERLOAD_INFO or (http_status is not None and http_status >= 500) or raw_code == -32603:
        return HarnessTurnError(
            message,
            code="codex_provider_unavailable",
            category="provider",
            retryable=True,
        )
    if raw_code == -32001 or "timed out" in lowered or "timeout" in lowered:
        return HarnessTurnError(
            message, code="codex_timeout", category="harness", retryable=True
        )
    if raw_code == -32601 or "unsupported codex server request" in lowered:
        return HarnessTurnError(message, code="codex_unsupported", category="protocol")
    if "requires experimentalapi" in lowered:
        return HarnessTurnError(message, code="codex_protocol_error", category="protocol")
    return HarnessTurnError(message, code="codex_error", category="harness")


def classify_codex_turn_error(turn_error: Mapping[str, Any] | None) -> HarnessTurnError:
    """Classify the ``turn.error`` object from a failed ``turn/completed``."""

    payload = turn_error if isinstance(turn_error, Mapping) else {}
    message = payload.get("message")
    if not isinstance(message, str) or not message.strip():
        message = "codex turn failed"
    info = payload.get("codexErrorInfo")
    error = classify_codex_error(message, error_info=info)
    details: dict[str, Any] = {}
    if info is not None:
        details["codex_error_info"] = json_safe(info)
    additional = payload.get("additionalDetails")
    if isinstance(additional, str) and additional.strip():
        details["additional_details"] = safe_error_message(additional)
    if details:
        return HarnessTurnError(
            error.message,
            code=error.code,
            category=error.category,
            retryable=error.retryable,
            details=details,
        )
    return error


def _normalize_info(error_info: Any) -> tuple[str | None, int | None]:
    if isinstance(error_info, str):
        return error_info.lower().replace("_", ""), None
    if isinstance(error_info, Mapping):
        for key, value in error_info.items():
            normalized = str(key).lower().replace("_", "")
            if isinstance(value, Mapping):
                status = value.get("httpStatusCode")
                if isinstance(status, int) and not isinstance(status, bool):
                    return normalized, status
                return normalized, None
            return normalized, None
    return None, None


__all__ = ["classify_codex_error", "classify_codex_turn_error"]
