"""Route server-initiated Codex JSON-RPC requests to interaction bridges."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ..app_server.rpc import CodexRpcError
from .approvals import APPROVAL_METHODS, CodexApprovalBridge
from .auth import CHATGPT_AUTH_REFRESH, CodexAuthBridge
from .elicitation import MCP_ELICITATION, CodexElicitationBridge
from .permissions import PERMISSIONS_APPROVAL, CodexPermissionsBridge
from .tool_call import DYNAMIC_TOOL_CALL, CodexDynamicToolBridge
from .user_input import REQUEST_USER_INPUT, CodexUserInputBridge

if TYPE_CHECKING:
    from ..connection import CodexConnection


class CodexRequestRouter:
    """Dispatch app-server requests that need a host or adapter response."""

    def __init__(self, connection: CodexConnection) -> None:
        self._approvals = CodexApprovalBridge(connection)
        self._auth = CodexAuthBridge(connection)
        self._permissions = CodexPermissionsBridge(connection)
        self._elicitation = CodexElicitationBridge(connection)
        self._user_input = CodexUserInputBridge(connection)
        self._dynamic_tools = CodexDynamicToolBridge(connection)

    async def handle(self, method: str, params: Mapping[str, Any]) -> Any:
        if method in APPROVAL_METHODS:
            return await self._approvals.handle(method, params)
        if method == REQUEST_USER_INPUT:
            return await self._user_input.handle(params)
        if method == DYNAMIC_TOOL_CALL:
            return await self._dynamic_tools.handle(params)
        if method == PERMISSIONS_APPROVAL:
            return await self._permissions.handle(params)
        if method == MCP_ELICITATION:
            return await self._elicitation.handle(params)
        if method == CHATGPT_AUTH_REFRESH:
            return await self._auth.handle_refresh(params)
        raise CodexRpcError(-32601, f"unsupported codex server request: {method}")


__all__ = ["CodexRequestRouter"]
