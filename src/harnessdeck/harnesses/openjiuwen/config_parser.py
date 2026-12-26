"""Validation and environment fallback parsing for openJiuwen configuration."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from ...core.errors.system.configuration_error import ConfigurationError
from ...core.models.model.model_option import ModelOption
from .checkpoint.paths import normalize_checkpoint_db_path
from .mcp.mcp_server import parse_mcp_server

KNOWN_CONFIG_KEYS = frozenset(
    {
        "model_name",
        "model_provider",
        "api_key",
        "api_base",
        "verify_ssl",
        "ssl_cert",
        "max_iterations",
        "system_prompt",
        "temperature",
        "top_p",
        "max_tokens",
        "custom_headers",
        "tools",
        "mcp_servers",
        "rails",
        "skills",
        "allowed_tools",
        "require_tool_approval",
        "models",
        "checkpoint_db_path",
        "session_id",
        "event_buffer_capacity",
        "log_dir",
        "console_logs",
    }
)


class OpenJiuwenConfigParser:
    """Parse raw config mappings into validated OpenJiuwenConfig keyword values."""

    @classmethod
    def parse(
        cls,
        config: Mapping[str, Any] | None,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        values = dict(config or {})
        unknown = sorted(set(values) - KNOWN_CONFIG_KEYS)
        if unknown:
            raise ConfigurationError(f"unknown openjiuwen harness config keys: {', '.join(unknown)}")
        env = os.environ if environ is None else environ

        def pick(key: str, env_name: str, *, default: Any = None) -> Any:
            value = values.get(key)
            if value is not None:
                return value
            env_value = env.get(env_name)
            if env_value is not None and env_value != "":
                return env_value
            return default

        model_name = cls._required_text(pick("model_name", "OPENJIUWEN_MODEL_NAME"), "model_name")
        model_provider = cls._required_text(
            pick("model_provider", "OPENJIUWEN_MODEL_PROVIDER", default="OpenAI"),
            "model_provider",
        )
        api_key = cls._required_text(pick("api_key", "OPENJIUWEN_API_KEY"), "api_key")
        api_base = cls._required_text(pick("api_base", "OPENJIUWEN_API_BASE"), "api_base")
        verify_ssl = cls._bool(
            pick("verify_ssl", "OPENJIUWEN_VERIFY_SSL", default=True), "verify_ssl"
        )
        models = cls._models(values.get("models"), model_name)
        return {
            "model_name": model_name,
            "model_provider": model_provider,
            "api_key": api_key,
            "api_base": api_base,
            "verify_ssl": verify_ssl,
            "ssl_cert": cls._ssl_cert(values.get("ssl_cert")),
            "max_iterations": cls._int(values.get("max_iterations", 5), "max_iterations", 1, 100),
            "system_prompt": cls._optional_text(values.get("system_prompt"), "system_prompt"),
            "temperature": cls._float(values.get("temperature"), "temperature", 0.0, 2.0),
            "top_p": cls._float(values.get("top_p"), "top_p", 0.0, 1.0, exclusive_min=True),
            "max_tokens": cls._optional_int(values.get("max_tokens"), "max_tokens", 1, 10_000_000),
            "custom_headers": cls._string_map(values.get("custom_headers"), "custom_headers"),
            "tools": cls._tools(values.get("tools", ())),
            "mcp_servers": cls._mcp_servers(values.get("mcp_servers", ())),
            "rails": cls._rails(values.get("rails", ())),
            "skills": cls._skills(values.get("skills", ())),
            "allowed_tools": cls._allowed_tools(values.get("allowed_tools")),
            "require_tool_approval": cls._bool(
                values.get("require_tool_approval", False), "require_tool_approval"
            ),
            "models": models,
            "checkpoint_db_path": cls._checkpoint_db(pick("checkpoint_db_path", "OPENJIUWEN_CHECKPOINT_DB")),
            "session_id": cls._optional_text(values.get("session_id"), "session_id"),
            "event_buffer_capacity": cls._int(
                values.get("event_buffer_capacity", 1024), "event_buffer_capacity", 1, 10_000_000
            ),
            "log_dir": cls._log_dir(values.get("log_dir")),
            "console_logs": cls._bool(values.get("console_logs", False), "console_logs"),
        }

    @staticmethod
    def _required_text(value: Any, name: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ConfigurationError(
                f"openjiuwen harness requires {name} (config key or OPENJIUWEN_{name.upper()})"
            )
        return value.strip()

    @staticmethod
    def _optional_text(value: Any, name: str) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ConfigurationError(f"{name} must be a non-empty string when provided")
        return value.strip()

    @staticmethod
    def _bool(value: Any, name: str) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"true", "1", "yes", "on"}:
                return True
            if lowered in {"false", "0", "no", "off"}:
                return False
        raise ConfigurationError(f"{name} must be a boolean")

    @staticmethod
    def _int(value: Any, name: str, minimum: int, maximum: int) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigurationError(f"{name} must be an integer")
        if not minimum <= value <= maximum:
            raise ConfigurationError(f"{name} must be between {minimum} and {maximum}")
        return value

    @staticmethod
    def _optional_int(value: Any, name: str, minimum: int, maximum: int) -> int | None:
        if value is None:
            return None
        return OpenJiuwenConfigParser._int(value, name, minimum, maximum)

    @staticmethod
    def _float(
        value: Any, name: str, minimum: float, maximum: float, *, exclusive_min: bool = False
    ) -> float | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigurationError(f"{name} must be a number when provided")
        numeric = float(value)
        if exclusive_min and not (minimum < numeric <= maximum):
            raise ConfigurationError(f"{name} must be > {minimum} and <= {maximum}")
        if not exclusive_min and not (minimum <= numeric <= maximum):
            raise ConfigurationError(f"{name} must be between {minimum} and {maximum}")
        return numeric

    @staticmethod
    def _string_map(value: Any, name: str) -> Mapping[str, str] | None:
        if value is None:
            return None
        if not isinstance(value, Mapping) or any(
            not isinstance(key, str) or not isinstance(item, str) for key, item in value.items()
        ):
            raise ConfigurationError(f"{name} must map strings to strings")
        return MappingProxyType(dict(value))

    @staticmethod
    def _tools(value: Any) -> tuple[Any, ...]:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ConfigurationError("tools must be a sequence of openJiuwen tool objects")
        tools = tuple(value)
        names: set[str] = set()
        for tool in tools:
            card = getattr(tool, "card", None)
            if card is None:
                raise ConfigurationError("each openjiuwen tool must expose a .card attribute")
            name = getattr(card, "name", None)
            if not isinstance(name, str) or not name.strip():
                raise ConfigurationError("each openjiuwen tool card must have a non-empty name")
            description = getattr(card, "description", None)
            if description is not None and not isinstance(description, str):
                raise ConfigurationError("openjiuwen tool card description must be a string")
            input_params = getattr(card, "input_params", None)
            if (
                input_params is not None
                and not isinstance(input_params, Mapping)
                and not hasattr(input_params, "model_json_schema")
            ):
                raise ConfigurationError(
                    f"openjiuwen tool {name!r} input_params must be a JSON schema mapping"
                )
            if not callable(getattr(tool, "invoke", None)):
                raise ConfigurationError(f"openjiuwen tool {name!r} must expose a callable invoke method")
            normalized = name.strip().lower()
            if normalized in names:
                raise ConfigurationError(f"duplicate openjiuwen tool name: {name!r}")
            names.add(normalized)
        return tools

    @staticmethod
    def _mcp_servers(value: Any) -> tuple[Any, ...]:
        if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Sequence):
            raise ConfigurationError("mcp_servers must be a sequence of server declarations")
        servers = tuple(parse_mcp_server(entry) for entry in value)
        names: set[str] = set()
        for server in servers:
            name = getattr(server, "name", None) or getattr(server, "server_name", None)
            if not isinstance(name, str) or not name.strip():
                raise ConfigurationError("each MCP server must declare a non-empty name")
            normalized = name.strip().lower()
            if normalized in names:
                raise ConfigurationError(f"duplicate MCP server name: {name!r}")
            names.add(normalized)
        return servers

    @staticmethod
    def _rails(value: Any) -> tuple[Any, ...]:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ConfigurationError("rails must be a sequence of openJiuwen rail objects")
        rails = tuple(value)
        for rail in rails:
            if not callable(getattr(rail, "get_callbacks", None)):
                raise ConfigurationError("each openjiuwen rail must be an AgentRail-like object")
        return rails

    @staticmethod
    def _skills(value: Any) -> tuple[str, ...]:
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ConfigurationError(
                "skills must be a sequence of skill directory or SKILL.md paths"
            )
        paths: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ConfigurationError("skills entries must be non-empty path strings")
            path = item.strip()
            if path not in paths:
                paths.append(path)
        return tuple(paths)

    @staticmethod
    def _allowed_tools(value: Any) -> tuple[str, ...] | None:
        if value is None:
            return None
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ConfigurationError("allowed_tools must be a sequence of tool names")
        names: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ConfigurationError("allowed_tools entries must be non-empty strings")
            name = item.strip()
            if name not in names:
                names.append(name)
        return tuple(names)

    @staticmethod
    def _models(value: Any, current_model: str) -> tuple[ModelOption, ...]:
        if value is None:
            return (ModelOption(id=current_model, display_name=current_model),)
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or not value:
            raise ConfigurationError("models must be a non-empty sequence of model ids or mappings")
        options: list[ModelOption] = []
        seen: set[str] = set()
        for entry in value:
            if isinstance(entry, str) and entry.strip():
                model_id = entry.strip()
                display_name = model_id
            elif isinstance(entry, Mapping):
                unknown = sorted(set(entry) - {"id", "display_name"})
                if unknown:
                    raise ConfigurationError(
                        f"unknown model option keys: {', '.join(str(key) for key in unknown)}"
                    )
                raw_id = entry.get("id")
                if not isinstance(raw_id, str) or not raw_id.strip():
                    raise ConfigurationError("model option id must be a non-empty string")
                model_id = raw_id.strip()
                raw_display = entry.get("display_name")
                if raw_display is not None and not isinstance(raw_display, str):
                    raise ConfigurationError("model option display_name must be a string")
                display_name = (
                    raw_display.strip()
                    if isinstance(raw_display, str) and raw_display.strip()
                    else model_id
                )
            else:
                raise ConfigurationError(
                    "each model option must be a model id or mapping with id/display_name"
                )
            if model_id in seen:
                raise ConfigurationError(f"duplicate model option: {model_id!r}")
            seen.add(model_id)
            options.append(ModelOption(id=model_id, display_name=display_name))
        if current_model not in seen:
            raise ConfigurationError(f"models must include the configured model_name {current_model!r}")
        return tuple(options)

    @staticmethod
    def _ssl_cert(value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ConfigurationError("ssl_cert must be a non-empty string when provided")
        if not hasattr(os, "O_NOFOLLOW"):
            raise ConfigurationError(
                "ssl_cert is not supported by openjiuwen on this platform; "
                "set SSL_CERT_FILE in the environment instead"
            )
        return value.strip()

    @staticmethod
    def _checkpoint_db(value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ConfigurationError("checkpoint_db_path must be a non-empty string when provided")
        return normalize_checkpoint_db_path(value)

    @staticmethod
    def _log_dir(value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ConfigurationError("log_dir must be a non-empty string when provided")
        from pathlib import Path

        return str(Path(value).expanduser().resolve())


__all__ = ["KNOWN_CONFIG_KEYS", "OpenJiuwenConfigParser"]
