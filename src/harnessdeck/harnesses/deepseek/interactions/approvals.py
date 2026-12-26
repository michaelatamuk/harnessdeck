"""DeepSeek ``approval/request`` server-request handling."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.turn_aborted import TurnAborted
from ..support.serialization import safe_error_message

if TYPE_CHECKING:
    from ..connection import DeepSeekConnection

APPROVAL_REQUEST = "approval/request"


class DeepSeekApprovalBridge:
    """Drain SDK incoming requests on a worker thread and answer approvals."""

    def __init__(self, connection: DeepSeekConnection, sdk: dict[str, Any]) -> None:
        self._connection = connection
        self._sdk = sdk
        self._client: Any = None
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()

    def start(self, client: Any) -> None:
        self._client = client
        self._stopping.clear()
        thread = threading.Thread(
            target=self._request_loop, name="deepseek-approval-bridge", daemon=True
        )
        self._thread = thread
        thread.start()

    def stop(self) -> None:
        self._stopping.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _request_loop(self) -> None:
        client = self._client
        while not self._stopping.is_set() and client is not None:
            try:
                incoming = client.next_request()
            except BaseException:
                break
            method = str(getattr(incoming, "method", ""))
            request_id = getattr(incoming, "id", None)
            payload = getattr(incoming, "payload", {}) or {}
            try:
                if method == APPROVAL_REQUEST and isinstance(payload, Mapping):
                    decision = self._decide(payload)
                    client.respond(request_id, {"outcome": decision})
                else:
                    client.respond_error(
                        request_id,
                        code=-32601,
                        message=f"unsupported deepseek server request: {method}",
                    )
            except BaseException:
                break

    def _decide(self, payload: Mapping[str, Any]) -> str:
        try:
            params = self._sdk["ApprovalRequestParams"].model_validate(dict(payload))
        except Exception:
            return "rejected"
        tool_name = str(params.toolName)
        call_id = str(params.callId) if params.callId else f"deepseek-approval-{uuid.uuid4().hex[:12]}"
        reason = str(params.reason) if params.reason else f"DeepSeek tool {tool_name} requires approval"
        arguments: dict[str, Any] = {"session_id": params.sessionId}
        if params.reason:
            arguments["reason"] = params.reason
        try:
            approved = self._connection.call_on_loop(
                self._ask_host(call_id, tool_name, arguments, reason)
            )
        except Exception:
            return "rejected"
        return "allowed-once" if approved else "rejected"

    async def _ask_host(
        self,
        call_id: str,
        tool_name: str,
        arguments: Mapping[str, Any],
        reason: str,
    ) -> bool:
        try:
            response = await self._connection.harness.request_approval(
                tool_call_id=call_id,
                tool_name=tool_name,
                arguments=arguments,
                reason=reason,
            )
        except TurnAborted:
            return False
        except Exception:
            return False
        return bool(response.approved)


def approval_error_text(exc: BaseException) -> str:
    return safe_error_message(exc)


__all__ = ["APPROVAL_REQUEST", "DeepSeekApprovalBridge"]
