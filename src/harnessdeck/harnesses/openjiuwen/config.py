"""Validated configuration for one openJiuwen ReActAgent session."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...core.errors.system.configuration_error import ConfigurationError
from .mcp.mcp_server import parse_mcp_server

KNOWN_CONFIG_KEYS = frozenset(
    {
        "model_name",
        "model_provider",
        "api_key",
        "api_base",
        "verify_ssl",
        "max_iterations",
        "system_prompt",
        "tools",
        "mcp_servers",
        "checkpoint_db_path",
        "session_id",
        "event_buffer_capacity",
    }
)


@dataclass(frozen=True, slots=True)
class OpenJiuwenConfig:
    """Validated, adapter-owned configuration for one openJiuwen harness."""

    model_name: str
    model_provider: str = "OpenAI"
    api_key: str | None = field(default=None, repr=False)
    api_base: str | None = None
    verify_ssl: bool = True
    max_iterations: int = 5
    system_prompt: str | None = None
    tools: tuple[Any, ...] = ()
    mcp_servers: tuple[Any, ...] = field(default_factory=tuple, repr=False)
    checkpoint_db_path: str | None = None
    session_id: str | None = None
    event_buffer_capacity: int = 1024

    @classmethod
    def from_mapping(
        cls,
        config: Mapping[str, Any] | None,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> OpenJiuwenConfig:
        """Validate config and apply environment fallbacks for model credentials."""

        values = dict(config or {})
        unknown = sorted(set(values) - KNOWN_CONFIG_KEYS)
        if unknown:
            raise ConfigurationError(f"unknown openjiuwen harness config keys: {', '.join(unknown)}")
        env = os.environ if environ is None else environ

        def pick(key: str, *env_names: str, default: Any = None) -> Any:
            value = values.get(key)
            if value is not None:
                return value
            for name in env_names:
                env_value = env.get(name)
                if env_value is not None and env_value != "":
                    return env_value
            return default

        model_name = pick("model_name", "OPENJIUWEN_MODEL_NAME", "MODEL_NAME")
        if not isinstance(model_name, str) or not model_name.strip():
            raise ConfigurationError(
                "openjiuwen harness requires model_name (config key or OPENJIUWEN_MODEL_NAME)"
            )

        model_provider = pick(
            "model_provider", "OPENJIUWEN_MODEL_PROVIDER", "MODEL_PROVIDER", default="OpenAI"
        )
        if not isinstance(model_provider, str) or not model_provider.strip():
            raise ConfigurationError("model_provider must be a non-empty string")

        api_key = pick("api_key", "OPENJIUWEN_API_KEY", "OPENAI_API_KEY", "API_KEY")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ConfigurationError(
                "openjiuwen harness requires api_key (config key or OPENJIUWEN_API_KEY / OPENAI_API_KEY)"
            )

        api_base = pick("api_base", "OPENJIUWEN_API_BASE", "OPENAI_BASE_URL", "API_BASE")
        if not isinstance(api_base, str) or not api_base.strip():
            raise ConfigurationError(
                "openjiuwen harness requires api_base (config key or OPENJIUWEN_API_BASE / OPENAI_BASE_URL)"
            )

        verify_ssl_raw = pick("verify_ssl", "LLM_SSL_VERIFY", default=True)
        verify_ssl = coerce_bool(verify_ssl_raw, field_name="verify_ssl")

        max_iterations = values.get("max_iterations", 5)
        if isinstance(max_iterations, bool) or not isinstance(max_iterations, int):
            raise ConfigurationError("max_iterations must be an integer")
        if not 1 <= max_iterations <= 100:
            raise ConfigurationError("max_iterations must be between 1 and 100")

        system_prompt = values.get("system_prompt")
        if system_prompt is not None and not isinstance(system_prompt, str):
            raise ConfigurationError("system_prompt must be a string when provided")

        tools_value = values.get("tools", ())
        if isinstance(tools_value, (str, bytes)) or not isinstance(tools_value, Sequence):
            raise ConfigurationError("tools must be a sequence of openJiuwen tool objects")
        tools = tuple(tools_value)
        for tool in tools:
            if not hasattr(tool, "card"):
                raise ConfigurationError("each openjiuwen tool must expose a .card attribute")

        mcp_value = values.get("mcp_servers", ())
        if isinstance(mcp_value, (str, bytes, Mapping)) or not isinstance(mcp_value, Sequence):
            raise ConfigurationError("mcp_servers must be a sequence of server declarations")
        mcp_servers = tuple(parse_mcp_server(entry) for entry in mcp_value)

        raw_db = pick("checkpoint_db_path", "OPENJIUWEN_CHECKPOINT_DB")
        if raw_db is None:
            checkpoint_db_path: str | None = None
        elif not isinstance(raw_db, str) or not raw_db.strip():
            raise ConfigurationError("checkpoint_db_path must be a non-empty string when provided")
        else:
            checkpoint_db_path = normalize_checkpoint_db_path(raw_db)

        session_id = values.get("session_id")
        if session_id is not None and (not isinstance(session_id, str) or not session_id.strip()):
            raise ConfigurationError("session_id must be a non-empty string when provided")

        capacity = values.get("event_buffer_capacity", 1024)
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ConfigurationError("event_buffer_capacity must be a positive integer")

        return cls(
            model_name=model_name.strip(),
            model_provider=model_provider.strip(),
            api_key=api_key,
            api_base=api_base,
            verify_ssl=verify_ssl,
            max_iterations=max_iterations,
            system_prompt=system_prompt,
            tools=tools,
            mcp_servers=mcp_servers,
            checkpoint_db_path=checkpoint_db_path,
            session_id=session_id,
            event_buffer_capacity=capacity,
        )


def normalize_checkpoint_db_path(value: str) -> str:
    raw = value.strip()
    if raw == ":memory:":
        return raw
    return str(Path(raw).expanduser().resolve())


def coerce_bool(value: Any, *, field_name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
    raise ConfigurationError(f"{field_name} must be a boolean")
