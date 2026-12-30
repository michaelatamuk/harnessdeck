"""Registration and cleanup of MCP servers for one openJiuwen agent."""

from __future__ import annotations

import contextlib
import uuid
from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ..support.serialization import shorten
from .mcp_server import OpenJiuwenMcpServer


class McpServerRegistrar:
    """Mount portable/native MCP servers on an openJiuwen agent and clean them up."""

    def __init__(self, sdk: dict[str, Any], ability_manager: Any) -> None:
        self._sdk = sdk
        self._ability_manager = ability_manager
        self._server_ids: list[str] = []

    async def mount_all(self, entries: tuple[Any, ...]) -> None:
        """Register all configured MCP servers; raises on the first failure."""

        if not entries:
            return
        for entry in entries:
            timeout_s: float | None = None
            if isinstance(entry, OpenJiuwenMcpServer):
                server_config = self.to_native_config(entry)
                timeout_s = entry.timeout_s
            else:
                server_config = entry
            server_name = str(getattr(server_config, "server_name", "mcp"))
            server_id = getattr(server_config, "server_id", None)
            if not isinstance(server_id, str) or not server_id:
                raise HarnessTurnError(
                    f"MCP server {server_name!r} is missing server_id",
                    code="openjiuwen_mcp_config_invalid",
                    category="configuration",
                )
            result = await self._sdk["Runner"].resource_mgr.add_mcp_server(
                server_config,
                tag=["harnessdeck"],
                timeout=timeout_s,
            )
            if result is not None and hasattr(result, "is_err") and result.is_err():
                message = ""
                if hasattr(result, "msg"):
                    try:
                        message = shorten(str(result.msg()))
                    except Exception:
                        message = ""
                raise HarnessTurnError(
                    f"failed to mount MCP server {server_name!r}: {message or 'connection failed'}",
                    code="openjiuwen_mcp_mount_failed",
                    category="configuration",
                )
            self._server_ids.append(server_id)
            ability_result = self._ability_manager.add(server_config)
            failed = getattr(ability_result, "added", True) is False
            reason = str(getattr(ability_result, "reason", "") or "")
            if failed and reason not in {"duplicate_tool", "already_exists"}:
                raise HarnessTurnError(
                    f"failed to register MCP server {server_name!r} with the agent: {reason or 'rejected'}",
                    code="openjiuwen_mcp_register_failed",
                    category="configuration",
                )

    def to_native_config(self, entry: Any) -> Any:
        """Convert a portable MCP server declaration into a native SDK config."""
        if not isinstance(entry, OpenJiuwenMcpServer):
            return entry
        return self._to_native_config(entry)

    def _to_native_config(self, entry: OpenJiuwenMcpServer) -> Any:
        server_id = f"hd-{uuid.uuid4().hex[:10]}-{entry.name}"
        if entry.transport == "stdio":
            params: dict[str, Any] = {
                "command": entry.command[0],
                "args": list(entry.command[1:]),
                "encoding_error_handler": "strict",
            }
            if entry.env:
                params["env"] = dict(entry.env)
            if entry.cwd is not None:
                params["cwd"] = entry.cwd
            if entry.timeout_s is not None:
                params["timeout_s"] = entry.timeout_s
            return self._sdk["McpServerConfig"](
                server_id=server_id,
                server_name=entry.name,
                server_path="",
                client_type="stdio",
                params=params,
            )
        params = {}
        if entry.timeout_s is not None:
            params["timeout_s"] = entry.timeout_s
        return self._sdk["McpServerConfig"](
            server_id=server_id,
            server_name=entry.name,
            server_path=entry.url or "",
            client_type="streamable-http",
            params=params,
            auth_headers=dict(entry.headers),
        )

    async def unmount_all(self) -> None:
        """Remove every MCP server this registrar mounted; never raises."""

        server_ids = list(self._server_ids)
        self._server_ids.clear()
        if not server_ids:
            return
        resource_mgr = self._sdk["Runner"].resource_mgr
        for server_id in server_ids:
            with contextlib.suppress(Exception):
                await resource_mgr.remove_mcp_server(server_id=server_id, ignore_exception=True)
