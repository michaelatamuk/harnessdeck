"""Validated configuration for one DeepSeek Harness adapter cycle."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ....core.models.mcp.mcp_server_spec import McpServerSpec


@dataclass(frozen=True, slots=True)
class DeepSeekConfig:
    """Validated, adapter-owned configuration for one DeepSeek Harness cycle."""

    dsh_home: str | None = None
    cwd: str | None = None
    runtime_cwd: str | None = None
    dsh_bin: str | None = None
    profile: str = "sdk"
    patches: tuple[str, ...] = ()
    env: Mapping[str, str] | None = field(default=None, repr=False)
    provider: str | None = None
    model: str | None = None
    reasoning_effort: str | None = None
    max_tokens: int | None = None
    base_url: str | None = None
    api_key: str | None = field(default=None, repr=False)
    approval_requests: bool = True
    user_questions: bool = True
    mcp_servers: tuple[McpServerSpec, ...] = ()
    initialize_timeout_s: float = 30.0
    request_timeout_s: float | None = None
    shutdown_timeout_s: float = 1.0
    event_buffer_capacity: int = 1024

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any] | None) -> DeepSeekConfig:
        """Validate config and return a DeepSeekConfig instance."""

        from .parser import DeepSeekConfigParser

        return cls(**DeepSeekConfigParser.parse(config))


__all__ = ["DeepSeekConfig"]
