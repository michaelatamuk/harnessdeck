"""Validated configuration for one Codex app-server harness session."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ....core.models.mcp.mcp_server_spec import McpServerSpec


@dataclass(frozen=True, slots=True)
class CodexConfig:
    """Validated, adapter-owned configuration for one Codex harness."""

    codex_bin: str = "codex"
    codex_home: str | None = None
    cwd: str | None = None
    env: Mapping[str, str] | None = field(default=None, repr=False)
    sandbox: str = "read-only"
    approval_policy: Any = "on-request"
    model: str | None = None
    model_provider: str | None = None
    effort: str | None = None
    thread_name: str | None = None
    thread_source: str | None = None
    base_instructions: str | None = None
    developer_instructions: str | None = None
    config_overrides: Mapping[str, Any] | None = None
    mcp_servers: tuple[McpServerSpec, ...] = ()
    fork_session: bool = False
    ephemeral: bool = False
    require_tool_approval: bool = False
    output_schema: Mapping[str, Any] | None = None
    chatgpt_auth_provider: Callable[..., Any] | None = field(default=None, repr=False)
    request_timeout_s: float = 30.0
    close_timeout_s: float = 5.0
    event_buffer_capacity: int = 1024

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any] | None) -> CodexConfig:
        """Validate config and return a CodexConfig instance."""

        from .parser import CodexConfigParser

        return cls(**CodexConfigParser.parse(config))


__all__ = ["CodexConfig"]
