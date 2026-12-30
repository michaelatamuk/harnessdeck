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
from .skills.remote_skill_spec import RemoteSkillSpec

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
        "reasoning",
        "output_schema",
        "custom_headers",
        "tools",
        "mcp_servers",
        "rails",
        "skills",
        "remote_skills",
        "allowed_tools",
        "require_tool_approval",
        "models",
        "checkpoint_db_path",
        "persistent_db_path",
        "persistent_window_management",
        "persistent_workspace_read",
        "persistent_workspace_write",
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
            "reasoning": cls._reasoning(values.get("reasoning")),
            "output_schema": cls._output_schema(values.get("output_schema")),
            "custom_headers": cls._string_map(values.get("custom_headers"), "custom_headers"),
            "tools": cls._tools(values.get("tools", ())),
            "mcp_servers": cls._mcp_servers(values.get("mcp_servers", ())),
            "rails": cls._rails(values.get("rails", ())),
            "skills": cls._skills(values.get("skills", ())),
            "remote_skills": cls._remote_skills(values.get("remote_skills", ())),
            "allowed_tools": cls._allowed_tools(values.get("allowed_tools")),
            "require_tool_approval": cls._bool(
                values.get("require_tool_approval", False), "require_tool_approval"
            ),
            "models": models,
            "checkpoint_db_path": cls._checkpoint_db(pick("checkpoint_db_path", "OPENJIUWEN_CHECKPOINT_DB")),
            "persistent_db_path": cls._persistent_db(
                pick("persistent_db_path", "OPENJIUWEN_PERSISTENT_DB")
            ),
            "persistent_window_management": cls._bool(
                values.get("persistent_window_management", False), "persistent_window_management"
            ),
            "persistent_workspace_read": cls._bool(
                values.get("persistent_workspace_read", False), "persistent_workspace_read"
            ),
            "persistent_workspace_write": cls._bool(
                values.get("persistent_workspace_write", False), "persistent_workspace_write"
            ),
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
    def _reasoning(value: Any) -> Mapping[str, Any] | None:
        if value is None:
            return None
        if not isinstance(value, Mapping):
            raise ConfigurationError("reasoning must be a mapping with mode/effort/budget_tokens")
        unknown = sorted(set(value) - {"mode", "effort", "budget_tokens"})
        if unknown:
            raise ConfigurationError(f"unknown reasoning keys: {', '.join(str(key) for key in unknown)}")
        result: dict[str, Any] = {}
        mode = value.get("mode")
        if mode is not None:
            if mode not in {"auto", "enabled", "disabled"}:
                raise ConfigurationError("reasoning.mode must be auto, enabled, or disabled")
            result["mode"] = mode
        effort = value.get("effort")
        if effort is not None:
            if not isinstance(effort, str) or not effort.strip():
                raise ConfigurationError("reasoning.effort must be a non-empty string when provided")
            result["effort"] = effort.strip()
        budget_tokens = value.get("budget_tokens")
        if budget_tokens is not None:
            result["budget_tokens"] = OpenJiuwenConfigParser._int(
                budget_tokens, "reasoning.budget_tokens", 0, 10_000_000
            )
        return MappingProxyType(result)

    @staticmethod
    def _output_schema(value: Any) -> Mapping[str, Any] | None:
        if value is None:
            return None
        if not isinstance(value, Mapping):
            raise ConfigurationError("output_schema must be a JSON Schema mapping")
        schema_type = value.get("type")
        if schema_type is not None and schema_type != "object":
            raise ConfigurationError("output_schema must describe a JSON object (type: 'object')")
        return MappingProxyType(dict(value))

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
    def _remote_skills(value: Any) -> tuple[RemoteSkillSpec, ...]:
        if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Sequence):
            raise ConfigurationError("remote_skills must be a sequence of remote skill mappings")
        specs: list[RemoteSkillSpec] = []
        for entry in value:
            if not isinstance(entry, Mapping):
                raise ConfigurationError("each remote_skills entry must be a mapping")
            unknown = sorted(
                set(entry)
                - {"repo_owner", "repo_name", "tree_ref", "directory", "skills_dir", "token"}
            )
            if unknown:
                raise ConfigurationError(
                    f"unknown remote_skills keys: {', '.join(str(key) for key in unknown)}"
                )

            token = entry.get("token")
            if token is not None and (not isinstance(token, str) or not token):
                raise ConfigurationError("remote_skills.token must be a non-empty string")
            specs.append(
                RemoteSkillSpec(
                    repo_owner=OpenJiuwenConfigParser._remote_required(entry, "repo_owner"),
                    repo_name=OpenJiuwenConfigParser._remote_required(entry, "repo_name"),
                    skills_dir=OpenJiuwenConfigParser._remote_required(entry, "skills_dir"),
                    tree_ref=OpenJiuwenConfigParser._remote_optional(entry, "tree_ref", "HEAD")
                    or "HEAD",
                    directory=OpenJiuwenConfigParser._remote_optional(entry, "directory"),
                    token=token,
                )
            )
        return tuple(specs)

    @staticmethod
    def _remote_required(entry: Mapping[str, Any], name: str) -> str:
        raw = entry.get(name)
        if not isinstance(raw, str) or not raw.strip():
            raise ConfigurationError(f"remote_skills.{name} must be a non-empty string")
        return raw.strip()

    @staticmethod
    def _remote_optional(entry: Mapping[str, Any], name: str, default: str = "") -> str:
        raw = entry.get(name)
        if raw is None:
            return default
        if not isinstance(raw, str):
            raise ConfigurationError(f"remote_skills.{name} must be a string")
        return raw.strip()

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
                unknown = sorted(set(entry) - {"id", "display_name", "efforts"})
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
                efforts = OpenJiuwenConfigParser._model_efforts(entry.get("efforts"))
            else:
                raise ConfigurationError(
                    "each model option must be a model id or mapping with id/display_name/efforts"
                )
            if isinstance(entry, str):
                efforts = ()
            if model_id in seen:
                raise ConfigurationError(f"duplicate model option: {model_id!r}")
            seen.add(model_id)
            options.append(ModelOption(id=model_id, display_name=display_name, efforts=efforts))
        if current_model not in seen:
            raise ConfigurationError(f"models must include the configured model_name {current_model!r}")
        return tuple(options)

    @staticmethod
    def _model_efforts(value: Any) -> tuple[str, ...]:
        if value is None:
            return ()
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise ConfigurationError("model efforts must be a sequence of effort names")
        efforts: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ConfigurationError("model efforts entries must be non-empty strings")
            effort = item.strip()
            if effort not in efforts:
                efforts.append(effort)
        return tuple(efforts)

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
    def _persistent_db(value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ConfigurationError("persistent_db_path must be a non-empty string when provided")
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
