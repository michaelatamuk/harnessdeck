"""Portable MCP and HostTool configuration for ClaudeAgentOptions."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Sequence
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.mcp.mcp_server_spec import McpServerSpec
from ..support.constants import DEFAULT_MCP_SERVER_NAME
from ..support.serialization import safe_error_message


def build_mcp_servers(
    sdk: dict[str, Any],
    specs: Sequence[McpServerSpec],
    host_tools: Sequence[Any],
) -> dict[str, Any]:
    """Convert portable MCP specs and HostTools into Claude MCP configs."""

    servers: dict[str, Any] = {}
    seen: set[str] = set()
    for spec in specs:
        validate_mcp_spec(spec)
        key = spec.name.strip().lower()
        if key in seen:
            raise ConfigurationError(f"duplicate MCP server name: {spec.name!r}")
        seen.add(key)
        servers[spec.name] = mcp_config(spec)
    if host_tools:
        if DEFAULT_MCP_SERVER_NAME.lower() in seen:
            raise ConfigurationError(
                f"MCP server name {DEFAULT_MCP_SERVER_NAME!r} is reserved for portable HostTools"
            )
        sdk_tools = [
            sdk["SdkMcpTool"](
                name=tool.name,
                description=tool.description,
                input_schema=dict(tool.input_schema),
                handler=host_tool_handler(tool),
            )
            for tool in host_tools
        ]
        servers[DEFAULT_MCP_SERVER_NAME] = sdk["create_sdk_mcp_server"](
            name=DEFAULT_MCP_SERVER_NAME,
            version="1.0.0",
            tools=sdk_tools,
        )
    return servers


def validate_mcp_spec(spec: McpServerSpec) -> None:
    if spec.transport.value == "stdio" and spec.cwd is not None:
        raise ConfigurationError(
            f"Claude stdio MCP server {spec.name!r} does not support cwd; "
            "use an absolute script path in command instead"
        )
    if spec.timeout_s is not None and spec.timeout_s < 1.0:
        raise ConfigurationError(
            f"Claude MCP server {spec.name!r} timeout_s must be at least 1 second "
            "(mapped to toolTimeoutMs)"
        )


def mcp_config(spec: McpServerSpec) -> dict[str, Any]:
    if spec.transport.value == "stdio":
        config: dict[str, Any] = {
            "type": "stdio",
            "command": spec.command[0],
            "args": list(spec.command[1:]),
        }
        if spec.env:
            config["env"] = dict(spec.env)
    else:
        config = {"type": "http", "url": spec.url}
        if spec.headers:
            config["headers"] = dict(spec.headers)
    if spec.timeout_s is not None:
        config["toolTimeoutMs"] = int(spec.timeout_s * 1000)
    return config


def host_tool_handler(tool: Any) -> Callable[[dict[str, Any]], Any]:
    async def _handler(arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            result = await tool.invoke(arguments)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return {
                "content": [{"type": "text", "text": safe_error_message(exc)}],
                "is_error": True,
            }
        text = result if isinstance(result, str) else json.dumps(result, default=str, sort_keys=True)
        return {"content": [{"type": "text", "text": text}]}

    return _handler


__all__ = ["build_mcp_servers", "host_tool_handler", "mcp_config", "validate_mcp_spec"]
