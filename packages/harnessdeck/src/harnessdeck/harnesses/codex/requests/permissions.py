"""Map Codex ``item/permissions/requestApproval`` requests to host approvals."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.turn_aborted import TurnAborted
from ..app_server.rpc import CodexRpcError
from ..support.serialization import json_safe

if TYPE_CHECKING:
    from ..connection import CodexConnection

PERMISSIONS_APPROVAL = "item/permissions/requestApproval"


class CodexPermissionsBridge:
    """Ask the host before granting additional sandbox permissions."""

    def __init__(self, connection: CodexConnection) -> None:
        self._connection = connection

    async def handle(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if self._connection.active_binding is None:
            raise CodexRpcError(-32000, "no active codex turn")
        raw_permissions = params.get("permissions")
        requested: dict[str, Any] = (
            dict(json_safe(raw_permissions)) if isinstance(raw_permissions, Mapping) else {}
        )
        arguments: dict[str, Any] = {"permissions": requested}
        for key in ("cwd", "reason"):
            if params.get(key) is not None:
                arguments[key] = json_safe(params[key])
        reason = str(params.get("reason") or "Codex requests additional permissions")
        try:
            response = await self._connection.harness.request_approval(
                tool_call_id=str(params.get("itemId") or f"codex-permissions-{uuid.uuid4().hex[:12]}"),
                tool_name="permissions",
                arguments=arguments,
                reason=reason,
            )
        except TurnAborted:
            return {"permissions": {}, "scope": "turn"}
        if not response.approved:
            return {"permissions": {}, "scope": "turn"}
        return {"permissions": requested, "scope": "turn"}


__all__ = ["PERMISSIONS_APPROVAL", "CodexPermissionsBridge"]
