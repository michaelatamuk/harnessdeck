"""Validated configuration for one ACP adapter cycle."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ....core.models.mcp.mcp_server_spec import McpServerSpec


@dataclass(frozen=True, slots=True)
class AcpConfig:
    """Validated, adapter-owned configuration for one ACP harness cycle."""

    acp_bin: str | None = None
    acp_args: tuple[str, ...] = ()
    acp_command: tuple[str, ...] = ()
    cwd: str | None = None
    env: Mapping[str, str] | None = field(default=None, repr=False)
    mcp_servers: tuple[McpServerSpec, ...] = ()
    protocol_version: int = 1
    auth_method_id: str | None = None
    additional_directories: tuple[str, ...] = ()
    system_prompt_mode: str | None = None
    request_timeout_s: float = 30.0
    cancel_grace_s: float = 10.0
    close_timeout_s: float = 5.0
    event_buffer_capacity: int = 1024

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any] | None) -> AcpConfig:
        """Validate config and return an AcpConfig instance."""

        from .parser import AcpConfigParser

        return cls(**AcpConfigParser.parse(config))


__all__ = ["AcpConfig"]
