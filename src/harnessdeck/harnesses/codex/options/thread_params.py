"""Build thread/start, thread/resume, and thread/fork request parameters."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.harness.harness_context import HarnessContext
from ....core.models.mcp.mcp_server_spec import McpServerSpec
from ..config import CodexConfig
from ..support.serialization import json_safe


def build_thread_params(
    config: CodexConfig,
    context: HarnessContext,
    cwd: str,
    *,
    action: str,
    model: str | None,
    tool_specs: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Build params shared by start/resume/fork, plus their action-specific fields."""

    params: dict[str, Any] = {
        "cwd": cwd,
        "approvalPolicy": json_safe(config.approval_policy),
        "sandbox": config.sandbox,
    }
    if model:
        params["model"] = model
    if config.model_provider:
        params["modelProvider"] = config.model_provider
    if config.base_instructions:
        params["baseInstructions"] = config.base_instructions
    developer_instructions = _developer_instructions(config, context)
    if developer_instructions:
        params["developerInstructions"] = developer_instructions
    merged_config = _merged_config(config, [*config.mcp_servers, *context.mcp_servers])
    if merged_config:
        params["config"] = merged_config
    if action == "start":
        if config.ephemeral:
            params["ephemeral"] = True
        if config.thread_source:
            params["threadSource"] = config.thread_source
        if tool_specs:
            params["dynamicTools"] = [dict(spec) for spec in tool_specs]
    elif action == "fork":
        if config.ephemeral:
            params["ephemeral"] = True
        if config.thread_source:
            params["threadSource"] = config.thread_source
    elif action != "resume":
        raise ConfigurationError(f"unknown codex thread action: {action!r}")
    return params


def _developer_instructions(config: CodexConfig, context: HarnessContext) -> str | None:
    parts: list[str] = []
    if config.developer_instructions and config.developer_instructions.strip():
        parts.append(config.developer_instructions.strip())
    if context.instructions.strip():
        parts.append(context.instructions.strip())
    return "\n\n".join(parts) if parts else None


def _merged_config(
    config: CodexConfig, specs: Sequence[McpServerSpec]
) -> dict[str, Any]:
    base: dict[str, Any] = json_safe(dict(config.config_overrides or {}))
    if not specs:
        return base
    existing = base.get("mcp_servers")
    if existing is None:
        merged: dict[str, Any] = {}
    elif isinstance(existing, Mapping):
        merged = dict(existing)
    else:
        raise ConfigurationError("config_overrides.mcp_servers must be a mapping")
    seen = {str(key).lower() for key in merged}
    for spec in specs:
        key = spec.name.strip()
        if key.lower() in seen:
            raise ConfigurationError(f"duplicate MCP server name: {spec.name!r}")
        seen.add(key.lower())
        merged[key] = mcp_server_config(spec)
    base["mcp_servers"] = merged
    return base


def mcp_server_config(spec: McpServerSpec) -> dict[str, Any]:
    """Map one portable McpServerSpec onto a Codex ``mcp_servers`` table entry."""

    if spec.transport.value == "stdio":
        entry: dict[str, Any] = {
            "command": spec.command[0],
            "args": list(spec.command[1:]),
        }
        if spec.env:
            entry["env"] = dict(spec.env)
        if spec.cwd:
            entry["cwd"] = spec.cwd
    else:
        if not spec.url:
            raise ConfigurationError(f"MCP server {spec.name!r} requires a url")
        entry = {"url": spec.url}
        if spec.headers:
            entry["http_headers"] = dict(spec.headers)
    if spec.timeout_s is not None:
        entry["startup_timeout_sec"] = spec.timeout_s
        entry["tool_timeout_sec"] = spec.timeout_s
    return entry


__all__ = ["build_thread_params", "mcp_server_config"]
