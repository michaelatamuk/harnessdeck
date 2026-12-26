"""External ChatGPT token login and refresh handling for Codex."""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ..app_server.rpc import CodexRpcError, CodexRpcProcess
from ..support.serialization import safe_error_message

if TYPE_CHECKING:
    from ..config import CodexConfig

CHATGPT_AUTH_REFRESH = "account/chatgptAuthTokens/refresh"


class CodexAuthBridge:
    """Answer server token-refresh requests through the host provider callback."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    async def handle_refresh(self, params: Mapping[str, Any]) -> dict[str, Any]:
        provider = self._connection.config.chatgpt_auth_provider
        if provider is None:
            raise CodexRpcError(
                -32601,
                "external ChatGPT token refresh is not supported without chatgpt_auth_provider",
            )
        reason = params.get("reason")
        previous = params.get("previousAccountId")
        try:
            return await request_tokens(
                provider,
                reason=reason if isinstance(reason, str) else None,
                previous_account_id=previous if isinstance(previous, str) else None,
            )
        except Exception as exc:
            raise CodexRpcError(
                -32000, f"chatgpt token refresh failed: {safe_error_message(exc)}"
            ) from None


async def request_tokens(
    provider: Any,
    *,
    reason: str | None,
    previous_account_id: str | None,
) -> dict[str, Any]:
    """Call a sync or async host provider and normalize its token mapping."""

    result = provider(reason=reason, previous_account_id=previous_account_id)
    if inspect.isawaitable(result):
        result = await result
    return normalize_tokens(result)


def normalize_tokens(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("chatgpt_auth_provider must return a mapping of tokens")
    access = _first_text(value, ("accessToken", "access_token"))
    account = _first_text(value, ("chatgptAccountId", "chatgpt_account_id", "account_id"))
    if access is None or account is None:
        raise ValueError(
            "chatgpt_auth_provider must return accessToken and chatgptAccountId"
        )
    plan = value.get("chatgptPlanType", value.get("chatgpt_plan_type", value.get("plan_type")))
    if plan is not None and not isinstance(plan, str):
        raise ValueError("chatgptPlanType must be a string when provided")
    return {
        "accessToken": access,
        "chatgptAccountId": account,
        "chatgptPlanType": plan,
    }


async def start_external_login(rpc: CodexRpcProcess, config: CodexConfig) -> None:
    """Activate host-supplied external ChatGPT tokens after initialize."""

    provider = config.chatgpt_auth_provider
    if provider is None:
        return
    try:
        tokens = await request_tokens(
            provider, reason=None, previous_account_id=None
        )
    except Exception as exc:
        raise HarnessTurnError(
            f"chatgpt_auth_provider failed: {safe_error_message(exc)}",
            code="codex_auth_error",
            category="authentication",
        ) from None
    await rpc.request(
        "account/login/start", {"type": "chatgptAuthTokens", **tokens}
    )


def _first_text(value: Mapping[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        item = value.get(key)
        if isinstance(item, str) and item.strip():
            return item.strip()
    return None


__all__ = [
    "CHATGPT_AUTH_REFRESH",
    "CodexAuthBridge",
    "normalize_tokens",
    "request_tokens",
    "start_external_login",
]
