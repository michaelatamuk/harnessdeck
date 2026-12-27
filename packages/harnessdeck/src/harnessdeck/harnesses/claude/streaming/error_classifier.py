"""Safe error classification for Claude Agent SDK results and exceptions."""

from __future__ import annotations

from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ..support.serialization import safe_error_message


def classify_claude_result_error(result_message: Any, sdk: dict[str, Any]) -> HarnessTurnError:
    """Map an error ResultMessage into a safe HarnessTurnError."""

    subtype = str(getattr(result_message, "subtype", "") or "")
    errors = getattr(result_message, "errors", None) or ()
    raw_parts = [str(item) for item in errors if item]
    result_text = getattr(result_message, "result", None)
    if isinstance(result_text, str) and result_text:
        raw_parts.append(result_text)
    if not raw_parts:
        raw_parts.append(subtype or "claude turn failed")
    raw = " ".join(raw_parts)
    status = getattr(result_message, "api_error_status", None)
    lowered = raw.lower()
    if "budget" in subtype.lower() or "max_budget" in subtype.lower() or "budget" in lowered:
        return HarnessTurnError(
            safe_error_message(raw),
            code="claude_budget_exceeded",
            category="budget",
            retryable=False,
        )
    if "max_turns" in subtype.lower():
        return HarnessTurnError(
            safe_error_message(raw),
            code="claude_max_turns",
            category="harness",
            retryable=False,
        )
    auth_tokens = ("authentication", "unauthorized", "invalid api key", "permission denied")
    if status in {401, 403} or any(token in lowered for token in auth_tokens):
        return HarnessTurnError(
            safe_error_message(raw),
            code="claude_auth_error",
            category="authentication" if status != 403 else "authorization",
            retryable=False,
        )
    if status == 429 or "rate limit" in lowered or "rate_limit" in lowered:
        return HarnessTurnError(
            safe_error_message(raw),
            code="claude_rate_limited",
            category="rate_limit",
            retryable=True,
        )
    if (status is not None and status >= 500) or any(
        token in lowered for token in ("server error", "service unavailable", "overloaded", "timeout")
    ):
        return HarnessTurnError(
            safe_error_message(raw),
            code="claude_provider_unavailable",
            category="provider",
            retryable=True,
        )
    return HarnessTurnError(
        safe_error_message(raw),
        code="claude_error",
        category="harness",
        retryable=False,
    )


def classify_claude_exception(exc: BaseException, sdk: dict[str, Any]) -> HarnessTurnError:
    """Map a Claude SDK/CLI exception into a safe HarnessTurnError."""

    if isinstance(exc, HarnessTurnError):
        return exc
    not_found = sdk.get("CLINotFoundError")
    connection = sdk.get("CLIConnectionError")
    process = sdk.get("ProcessError")
    decode = sdk.get("CLIJSONDecodeError")
    if not_found is not None and isinstance(exc, not_found):
        return HarnessTurnError(
            safe_error_message(exc),
            code="claude_cli_not_found",
            category="configuration",
            retryable=False,
        )
    if decode is not None and isinstance(exc, decode):
        return HarnessTurnError(
            safe_error_message(exc),
            code="claude_protocol_error",
            category="protocol",
            retryable=False,
        )
    message = safe_error_message(exc)
    lowered = message.lower()
    if connection is not None and isinstance(exc, connection):
        session_missing = any(
            token in lowered
            for token in (
                "no conversation found",
                "session not found",
                "no session found",
                "session does not exist",
            )
        )
        if "resume" in lowered or session_missing or ("session" in lowered and "not found" in lowered):
            return HarnessTurnError(message, code="claude_session_unavailable", category="checkpoint")
        return HarnessTurnError(message, code="claude_connection_error", category="harness")
    if process is not None and isinstance(exc, process):
        status = getattr(exc, "exit_code", None)
        return HarnessTurnError(
            message,
            code="claude_process_error",
            category="harness",
            details={"exit_code": status} if status is not None else {},
        )
    if any(token in lowered for token in ("authentication", "unauthorized", "invalid api key")):
        return HarnessTurnError(message, code="claude_auth_error", category="authentication")
    if "rate limit" in lowered or "429" in lowered:
        return HarnessTurnError(message, code="claude_rate_limited", category="rate_limit", retryable=True)
    return HarnessTurnError(message, code="claude_sdk_error", category="harness")


__all__ = ["classify_claude_exception", "classify_claude_result_error"]
