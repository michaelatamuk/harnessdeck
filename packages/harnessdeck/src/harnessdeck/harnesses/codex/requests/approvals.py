"""Map Codex approval server requests to HarnessDeck approvals."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ....core.errors.harness.turn_aborted import TurnAborted
from ..app_server.rpc import CodexRpcError
from ..support.serialization import json_safe

if TYPE_CHECKING:
    from ..connection import CodexConnection

MODERN_COMMAND_APPROVAL = "item/commandExecution/requestApproval"
MODERN_FILE_APPROVAL = "item/fileChange/requestApproval"
LEGACY_COMMAND_APPROVAL = "execCommandApproval"
LEGACY_PATCH_APPROVAL = "applyPatchApproval"
APPROVAL_METHODS = frozenset(
    {
        MODERN_COMMAND_APPROVAL,
        MODERN_FILE_APPROVAL,
        LEGACY_COMMAND_APPROVAL,
        LEGACY_PATCH_APPROVAL,
    }
)


class CodexApprovalBridge:
    """Server-request bridge for command and file-change approvals."""

    def __init__(self, connection: CodexConnection) -> None:
        self._connection = connection

    async def handle(self, method: str, params: Mapping[str, Any]) -> Any:
        if self._connection.active_binding is None:
            raise CodexRpcError(-32000, "no active codex turn")
        if method == MODERN_COMMAND_APPROVAL:
            return await self._modern_command(params)
        if method == MODERN_FILE_APPROVAL:
            return await self._modern_file(params)
        if method == LEGACY_COMMAND_APPROVAL:
            return await self._legacy_command(params)
        if method == LEGACY_PATCH_APPROVAL:
            return await self._legacy_patch(params)
        raise CodexRpcError(-32601, f"unsupported codex approval request: {method}")

    async def _modern_command(self, params: Mapping[str, Any]) -> dict[str, Any]:
        arguments: dict[str, Any] = {}
        for key in ("command", "cwd", "reason", "networkApprovalContext"):
            if params.get(key) is not None:
                arguments[key] = json_safe(params[key])
        reason = str(params.get("reason") or "Codex command execution requires approval")
        approved = await self._request(
            tool_call_id=str(params.get("itemId") or _fallback_id()),
            tool_name="command_execution",
            arguments=arguments,
            reason=reason,
        )
        if approved is None:
            return {"decision": "cancel"}
        return {"decision": "accept" if approved else "decline"}

    async def _modern_file(self, params: Mapping[str, Any]) -> dict[str, Any]:
        arguments: dict[str, Any] = {}
        for key in ("grantRoot", "reason"):
            if params.get(key) is not None:
                arguments[key] = json_safe(params[key])
        reason = str(params.get("reason") or "Codex file change requires approval")
        approved = await self._request(
            tool_call_id=str(params.get("itemId") or _fallback_id()),
            tool_name="file_change",
            arguments=arguments,
            reason=reason,
        )
        if approved is None:
            return {"decision": "cancel"}
        return {"decision": "accept" if approved else "decline"}

    async def _legacy_command(self, params: Mapping[str, Any]) -> dict[str, Any]:
        command = params.get("command")
        arguments = {
            "command": json_safe(command if command is not None else []),
            "cwd": params.get("cwd"),
            "reason": params.get("reason"),
        }
        approved = await self._request(
            tool_call_id=str(params.get("callId") or _fallback_id()),
            tool_name="command_execution",
            arguments={key: value for key, value in arguments.items() if value is not None},
            reason=str(params.get("reason") or "Codex command execution requires approval"),
        )
        return {"decision": _legacy_decision(approved)}

    async def _legacy_patch(self, params: Mapping[str, Any]) -> dict[str, Any]:
        arguments: dict[str, Any] = {
            "file_changes": json_safe(params.get("fileChanges") or {}),
        }
        if params.get("grantRoot") is not None:
            arguments["grant_root"] = str(params["grantRoot"])
        approved = await self._request(
            tool_call_id=str(params.get("callId") or _fallback_id()),
            tool_name="file_change",
            arguments=arguments,
            reason=str(params.get("reason") or "Codex file change requires approval"),
        )
        return {"decision": _legacy_decision(approved)}

    async def _request(
        self,
        *,
        tool_call_id: str,
        tool_name: str,
        arguments: Mapping[str, Any],
        reason: str,
    ) -> bool | None:
        """Return True/False, or None when the active turn was aborted."""

        try:
            response = await self._connection.harness.request_approval(
                tool_call_id=tool_call_id,
                tool_name=tool_name,
                arguments=arguments,
                reason=reason,
            )
        except TurnAborted:
            return None
        return bool(response.approved)


def _fallback_id() -> str:
    return f"codex-approval-{uuid.uuid4().hex[:12]}"


def _legacy_decision(approved: bool | None) -> str:
    if approved is None:
        return "abort"
    return "approved" if approved else "denied"


__all__ = ["APPROVAL_METHODS", "CodexApprovalBridge"]
