"""Validated configuration for one Claude Agent SDK harness session."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ....core.models.mcp.mcp_server_spec import McpServerSpec
from ....core.models.model.model_option import ModelOption


@dataclass(frozen=True, slots=True)
class ClaudeConfig:
    """Validated, adapter-owned configuration for one Claude harness."""

    cwd: str | None = None
    cli_path: str | None = None
    settings: str | None = None
    setting_sources: tuple[str, ...] = ()
    claude_config_dir: str | None = None
    env: Mapping[str, str] | None = field(default=None, repr=False)
    add_dirs: tuple[str, ...] = ()
    system_prompt: str | None = None
    system_prompt_mode: str = "append"
    model: str | None = None
    fallback_model: str | None = None
    models: tuple[ModelOption, ...] = ()
    effort: str | None = None
    thinking: Mapping[str, Any] | None = None
    max_turns: int | None = None
    max_budget_usd: float | None = None
    task_budget: Mapping[str, Any] | None = None
    include_partial_messages: bool = True
    permission_mode: str | None = "default"
    allowed_tools: tuple[str, ...] = ()
    disallowed_tools: tuple[str, ...] = ()
    require_tool_approval: bool = False
    mcp_servers: tuple[McpServerSpec, ...] = ()
    skills: tuple[str, ...] | str | None = None
    agents: Mapping[str, Mapping[str, Any]] | None = None
    hooks: Mapping[str, tuple[Any, ...]] | None = None
    sandbox: Mapping[str, Any] | None = None
    output_format: Mapping[str, Any] | None = None
    fork_session: bool = False
    continue_conversation: bool = False
    session_id: str | None = None
    session_store: Any | None = field(default=None, repr=False)
    session_store_flush: str = "batched"
    event_buffer_capacity: int = 1024

    @classmethod
    def from_mapping(cls, config: Mapping[str, Any] | None) -> ClaudeConfig:
        """Validate config and return a ClaudeConfig instance."""

        from .parser import ClaudeConfigParser

        return cls(**ClaudeConfigParser.parse(config))


__all__ = ["ClaudeConfig"]
