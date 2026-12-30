"""Validated configuration for one openJiuwen ReActAgent session."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ...core.models.model.model_option import ModelOption
from .skills.remote_skill_spec import RemoteSkillSpec


@dataclass(frozen=True, slots=True)
class OpenJiuwenConfig:
    """Validated, adapter-owned configuration for one openJiuwen harness."""

    model_name: str
    model_provider: str = "OpenAI"
    api_key: str | None = field(default=None, repr=False)
    api_base: str | None = None
    verify_ssl: bool = True
    ssl_cert: str | None = None
    max_iterations: int = 5
    system_prompt: str | None = None
    temperature: float | None = None
    top_p: float | None = None
    max_tokens: int | None = None
    reasoning: Mapping[str, Any] | None = None
    output_schema: Mapping[str, Any] | None = None
    custom_headers: Mapping[str, str] | None = field(default=None, repr=False)
    tools: tuple[Any, ...] = ()
    mcp_servers: tuple[Any, ...] = field(default_factory=tuple, repr=False)
    rails: tuple[Any, ...] = ()
    skills: tuple[str, ...] = ()
    remote_skills: tuple[RemoteSkillSpec, ...] = field(default_factory=tuple, repr=False)
    allowed_tools: tuple[str, ...] | None = None
    require_tool_approval: bool = False
    models: tuple[ModelOption, ...] = ()
    checkpoint_db_path: str | None = None
    persistent_db_path: str | None = None
    persistent_window_management: bool = False
    persistent_workspace_read: bool = False
    persistent_workspace_write: bool = False
    session_id: str | None = None
    event_buffer_capacity: int = 1024
    log_dir: str | None = None
    console_logs: bool = False

    @classmethod
    def from_mapping(
        cls,
        config: Mapping[str, Any] | None,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> OpenJiuwenConfig:
        """Validate config and apply OPENJIUWEN_* environment fallbacks."""

        from .config_parser import OpenJiuwenConfigParser

        return cls(**OpenJiuwenConfigParser.parse(config, environ=environ))


__all__ = ["OpenJiuwenConfig"]
