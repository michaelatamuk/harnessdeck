"""Map Claude tool permission requests to HarnessDeck approvals."""

from __future__ import annotations

import uuid
from typing import Any

from ....core.errors.harness.turn_aborted import TurnAborted
from ..streaming.turn_mapper import ClaudeTurnMapper


class ClaudePermissionBridge:
    """Adapter callback for ClaudeAgentOptions.can_use_tool."""

    def __init__(self, harness: Any, sdk: dict[str, Any]) -> None:
        self._harness = harness
        self._sdk = sdk

    async def can_use_tool(
        self, tool_name: str, input_data: dict[str, Any], context: Any
    ) -> Any:
        tool_use_id = getattr(context, "tool_use_id", None) or f"claude-tool-{uuid.uuid4().hex[:8]}"
        reason = (
            getattr(context, "title", None)
            or getattr(context, "description", None)
            or "Claude tool permission requested"
        )
        try:
            response = await self._harness.request_approval(
                tool_call_id=str(tool_use_id),
                tool_name=ClaudeTurnMapper.normalize_tool_name(tool_name),
                arguments=dict(input_data or {}),
                reason=str(reason),
            )
        except TurnAborted:
            return self._sdk["PermissionResultDeny"](message="approval cancelled", interrupt=True)
        if response.approved:
            return self._sdk["PermissionResultAllow"](updated_input=dict(input_data or {}))
        denied = response.reason or "approval denied"
        return self._sdk["PermissionResultDeny"](message=f"approval denied: {denied}")


__all__ = ["ClaudePermissionBridge"]
