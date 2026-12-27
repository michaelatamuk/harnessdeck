from __future__ import annotations

import os
from pathlib import Path
from typing import Any, ClassVar

import pytest

from harnessdeck.core import Capability, ConfigurationError, HostCapability
from harnessdeck.harnesses.openjiuwen import (
    OpenJiuwenAdapter,
    OpenJiuwenConfig,
    OpenJiuwenMcpServer,
)

_ENV_KEYS = (
    "OPENJIUWEN_MODEL_NAME",
    "OPENJIUWEN_MODEL_PROVIDER",
    "OPENJIUWEN_API_KEY",
    "OPENJIUWEN_API_BASE",
    "OPENJIUWEN_VERIFY_SSL",
    "OPENJIUWEN_CHECKPOINT_DB",
    "MODEL_NAME",
    "MODEL_PROVIDER",
    "API_KEY",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "API_BASE",
    "LLM_SSL_VERIFY",
)


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ENV_KEYS:
        monkeypatch.delenv(name, raising=False)


def _base() -> dict[str, Any]:
    return {
        "model_name": "fake-model",
        "model_provider": "OpenAI",
        "api_key": "test-key",
        "api_base": "http://127.0.0.1:9/v1",
    }


def _tool(name: str = "lookup") -> Any:
    class _Card:
        description = "Lookup something"
        input_params: ClassVar[dict[str, Any]] = {"type": "object", "properties": {}}

    card = _Card()
    card.name = name

    class _Tool:
        def invoke(self, query: Any, **kwargs: Any) -> Any:
            return query

    tool = _Tool()
    tool.card = card
    return tool


class _Rail:
    def get_callbacks(self) -> dict[Any, Any]:
        return {}


def test_adapter_metadata_works_without_importing_openjiuwen() -> None:
    adapter = OpenJiuwenAdapter()
    assert adapter.info.name == "openjiuwen"
    assert adapter.info.capabilities == frozenset(
        {
            Capability.STEER,
            Capability.GRACEFUL_ABORT,
            Capability.CHECKPOINT,
            Capability.PERSISTENT_SESSION,
            Capability.DELETE_SESSION,
            Capability.HOST_TOOLS,
            Capability.MCP_TOOLS,
            Capability.STRUCTURED_OUTPUT,
            Capability.MODEL_SELECTION,
            Capability.MODEL_DISCOVERY,
        }
    )
    assert adapter.info.required_host_capabilities == frozenset()
    assert adapter.info.optional_host_capabilities == frozenset(
        {HostCapability.TOOL_APPROVAL, HostCapability.USER_INPUT}
    )


def test_config_reads_environment_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("OPENJIUWEN_MODEL_NAME", "env-model")
    monkeypatch.setenv("OPENJIUWEN_MODEL_PROVIDER", "OpenAI")
    monkeypatch.setenv("OPENJIUWEN_API_KEY", "env-key")
    monkeypatch.setenv("OPENJIUWEN_API_BASE", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("OPENJIUWEN_VERIFY_SSL", "false")

    config = OpenJiuwenConfig.from_mapping({})
    assert config.model_name == "env-model"
    assert config.model_provider == "OpenAI"
    assert config.api_key == "env-key"
    assert config.api_base == "http://127.0.0.1:9/v1"
    assert config.verify_ssl is False
    assert config.max_iterations == 5
    assert config.tools == ()
    assert config.models[0].id == "env-model"
    assert config.require_tool_approval is False
    assert config.console_logs is False


def test_generic_environment_variables_are_not_inherited(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("MODEL_NAME", "foreign-model")
    monkeypatch.setenv("MODEL_PROVIDER", "Foreign")
    monkeypatch.setenv("API_KEY", "foreign-key")
    monkeypatch.setenv("OPENAI_API_KEY", "foreign-openai-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://foreign.invalid/v1")
    monkeypatch.setenv("API_BASE", "http://foreign.invalid/v1")
    monkeypatch.setenv("LLM_SSL_VERIFY", "false")
    with pytest.raises(ConfigurationError, match="model_name"):
        OpenJiuwenConfig.from_mapping({})


def test_explicit_config_wins_over_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("OPENJIUWEN_MODEL_NAME", "env-model")
    monkeypatch.setenv("OPENJIUWEN_API_KEY", "env-key")
    monkeypatch.setenv("OPENJIUWEN_API_BASE", "http://env.invalid/v1")
    config = OpenJiuwenConfig.from_mapping(
        {
            "model_name": "explicit-model",
            "api_key": "explicit-key",
            "api_base": "http://127.0.0.1:9/v1",
            "verify_ssl": False,
            "max_iterations": 7,
            "system_prompt": "Be brief.",
        }
    )
    assert config.model_name == "explicit-model"
    assert config.api_key == "explicit-key"
    assert config.api_base == "http://127.0.0.1:9/v1"
    assert config.verify_ssl is False
    assert config.max_iterations == 7
    assert config.system_prompt == "Be brief."


@pytest.mark.parametrize(
    ("values", "missing"),
    [
        ({}, "model_name"),
        ({"model_name": "m"}, "api_key"),
        ({"model_name": "m", "api_key": "k"}, "api_base"),
    ],
)
def test_missing_required_values_raise(
    monkeypatch: pytest.MonkeyPatch, values: dict[str, Any], missing: str
) -> None:
    _clear_env(monkeypatch)
    with pytest.raises(ConfigurationError, match=missing):
        OpenJiuwenAdapter().create(values)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"unknown": 1}, "unknown openjiuwen harness config keys"),
        ({"max_iterations": 0}, "max_iterations"),
        ({"max_iterations": True}, "max_iterations"),
        ({"event_buffer_capacity": 0}, "event_buffer_capacity"),
        ({"event_buffer_capacity": True}, "event_buffer_capacity"),
        ({"verify_ssl": "maybe"}, "verify_ssl"),
        ({"temperature": -0.1}, "temperature"),
        ({"temperature": 2.5}, "temperature"),
        ({"temperature": True}, "temperature"),
        ({"top_p": 0}, "top_p"),
        ({"top_p": 1.5}, "top_p"),
        ({"max_tokens": 0}, "max_tokens"),
        ({"max_tokens": True}, "max_tokens"),
        ({"custom_headers": {"X-Test": 1}}, "custom_headers"),
        ({"ssl_cert": 5}, "ssl_cert"),
        ({"tools": [object()]}, "card"),
        ({"tools": "not-a-sequence"}, "tools"),
        ({"rails": "not-a-sequence"}, "rails"),
        ({"rails": [object()]}, "AgentRail"),
        ({"allowed_tools": "lookup"}, "allowed_tools"),
        ({"allowed_tools": [""]}, "allowed_tools"),
        ({"require_tool_approval": "maybe"}, "require_tool_approval"),
        ({"console_logs": "maybe"}, "console_logs"),
        ({"log_dir": "  "}, "log_dir"),
        ({"models": []}, "models"),
        ({"models": ["other-model"]}, "include"),
        ({"models": ["fake-model", "fake-model"]}, "duplicate"),
        ({"models": [{"id": "fake-model", "bogus": 1}]}, "unknown model option"),
        ({"models": [{"id": "fake-model", "efforts": "high"}]}, "efforts"),
        ({"models": [{"id": "fake-model", "efforts": [""]}]}, "efforts"),
        ({"reasoning": "high"}, "reasoning"),
        ({"reasoning": {"mode": "fast"}}, "reasoning.mode"),
        ({"reasoning": {"effort": ""}}, "reasoning.effort"),
        ({"reasoning": {"budget_tokens": -1}}, "budget_tokens"),
        ({"reasoning": {"unknown": 1}}, "unknown reasoning keys"),
        ({"output_schema": []}, "output_schema"),
        ({"output_schema": {"type": "string"}}, "output_schema"),
        ({"remote_skills": "owner/repo"}, "remote_skills"),
        ({"remote_skills": [{"repo_owner": "o"}]}, "repo_name"),
        ({"remote_skills": [{"repo_owner": "o", "repo_name": "r"}]}, "skills_dir"),
        (
            {"remote_skills": [{"repo_owner": "o", "repo_name": "r", "skills_dir": "x", "bogus": 1}]},
            "unknown remote_skills",
        ),
        ({"remote_skills": [{"repo_owner": "o", "repo_name": "r", "skills_dir": "x", "token": 5}]}, "token"),
        ({"models": [{"display_name": "x"}]}, "id must be"),
        ({"models": "fake-model"}, "models"),
        ({"session_id": "  "}, "session_id"),
        ({"system_prompt": 42}, "system_prompt"),
        ({"checkpoint_db_path": "  "}, "checkpoint_db_path"),
        ({"checkpoint_db_path": ":memory:"}, "in-memory"),
    ],
)
def test_invalid_config_is_rejected(
    monkeypatch: pytest.MonkeyPatch, overrides: dict[str, Any], message: str
) -> None:
    _clear_env(monkeypatch)
    values = {**_base(), **overrides}
    with pytest.raises(ConfigurationError, match=message):
        OpenJiuwenAdapter().create(values)


def test_config_accepts_valid_tool_objects(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    tool = _tool()
    config = OpenJiuwenConfig.from_mapping({**_base(), "tools": [tool]})
    assert config.tools == (tool,)


def test_invalid_tool_definitions_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)

    class _NoInvoke:
        card = _tool().card

    bad_name = _tool()
    bad_name.card.name = ""
    bad_description = _tool()
    bad_description.card.description = 5  # type: ignore[assignment]
    bad_params = _tool()
    bad_params.card.input_params = "nope"  # type: ignore[assignment]

    for tools, message in (
        ([_tool("add"), _tool("ADD")], "duplicate openjiuwen tool name"),
        ([bad_name], "non-empty name"),
        ([bad_description], "description must be a string"),
        ([bad_params], "input_params"),
        ([_NoInvoke()], "callable invoke"),
    ):
        with pytest.raises(ConfigurationError, match=message):
            OpenJiuwenConfig.from_mapping({**_base(), "tools": tools})


def test_request_logging_and_control_options(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _clear_env(monkeypatch)
    rail = _Rail()
    values: dict[str, Any] = {
        **_base(),
        "temperature": 0.2,
        "top_p": 0.9,
        "max_tokens": 128,
        "reasoning": {"mode": "enabled", "effort": "high", "budget_tokens": 2048},
        "output_schema": {
            "type": "object",
            "properties": {"answer": {"type": "integer"}},
            "required": ["answer"],
        },
        "custom_headers": {"X-Tenant": "alpha"},
        "rails": [rail],
        "allowed_tools": ["lookup", "lookup", "search"],
        "require_tool_approval": True,
        "models": [
            "fake-model",
            {"id": "fake-model-2", "display_name": "Fake Two", "efforts": ["low", "high"]},
        ],
        "remote_skills": [
            {
                "repo_owner": "acme",
                "repo_name": "skills",
                "skills_dir": str(tmp_path / "skills"),
                "directory": "skills",
            }
        ],
        "log_dir": str(tmp_path / "logs"),
        "console_logs": True,
    }
    if hasattr(os, "O_NOFOLLOW"):
        values["ssl_cert"] = str(tmp_path / "ca.pem")
    else:
        with pytest.raises(ConfigurationError, match="ssl_cert is not supported"):
            OpenJiuwenConfig.from_mapping({**values, "ssl_cert": str(tmp_path / "ca.pem")})
    config = OpenJiuwenConfig.from_mapping(values)
    assert config.temperature == 0.2
    assert config.top_p == 0.9
    assert config.max_tokens == 128
    assert dict(config.reasoning or {}) == {
        "mode": "enabled",
        "effort": "high",
        "budget_tokens": 2048,
    }
    assert dict(config.output_schema or {})["type"] == "object"
    assert dict(config.custom_headers or {}) == {"X-Tenant": "alpha"}
    if hasattr(os, "O_NOFOLLOW"):
        assert config.ssl_cert == str(tmp_path / "ca.pem")
    else:
        assert config.ssl_cert is None
    assert config.rails == (rail,)
    assert config.allowed_tools == ("lookup", "search")
    assert config.require_tool_approval is True
    assert [option.id for option in config.models] == ["fake-model", "fake-model-2"]
    assert config.models[1].display_name == "Fake Two"
    assert config.models[1].efforts == ("low", "high")
    assert len(config.remote_skills) == 1
    assert config.remote_skills[0].repo_owner == "acme"
    assert config.remote_skills[0].skills_dir == str(tmp_path / "skills")
    assert config.remote_skills[0].tree_ref == "HEAD"
    assert config.log_dir == str((tmp_path / "logs").resolve())
    assert config.console_logs is True


def test_duplicate_mcp_server_names_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    servers = [
        {"name": "fixture", "command": "python"},
        {"name": "FIXTURE", "command": "python"},
    ]
    with pytest.raises(ConfigurationError, match="duplicate MCP server name"):
        OpenJiuwenConfig.from_mapping({**_base(), "mcp_servers": servers})


def test_secrets_are_hidden_from_config_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    config = OpenJiuwenConfig.from_mapping(
        {
            **_base(),
            "api_key": "super-secret-api-key",
            "custom_headers": {"Authorization": "Bearer header-secret"},
            "mcp_servers": [
                {
                    "name": "remote",
                    "transport": "http",
                    "url": "https://x",
                    "headers": {"X-Key": "mcp-secret"},
                }
            ],
            "remote_skills": [
                {
                    "repo_owner": "acme",
                    "repo_name": "skills",
                    "skills_dir": "skills",
                    "token": "remote-skill-secret-token",
                }
            ],
        }
    )
    rendered = f"{config!r} {config!s}"
    assert "super-secret-api-key" not in rendered
    assert "header-secret" not in rendered
    assert "mcp-secret" not in rendered
    assert "remote-skill-secret-token" not in rendered


def test_portable_mcp_servers_are_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    config = OpenJiuwenConfig.from_mapping(
        {
            **_base(),
            "mcp_servers": [
                {
                    "name": "local",
                    "transport": "stdio",
                    "command": ["python", "-m", "server"],
                    "env": {"TOKEN": "x"},
                    "cwd": ".",
                    "timeout_s": 10,
                },
                {
                    "name": "remote",
                    "transport": "http",
                    "url": "https://example.invalid/mcp",
                    "headers": {"Authorization": "Bearer x"},
                },
            ],
        }
    )
    local, remote = config.mcp_servers
    assert local == OpenJiuwenMcpServer(
        name="local",
        transport="stdio",
        command=("python", "-m", "server"),
        env={"TOKEN": "x"},
        cwd=".",
        timeout_s=10.0,
    )
    assert remote == OpenJiuwenMcpServer(
        name="remote",
        transport="streamable-http",
        url="https://example.invalid/mcp",
        headers={"Authorization": "Bearer x"},
    )


def test_checkpoint_path_resolution(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _clear_env(monkeypatch)
    db = tmp_path / "store" / "cp"
    config = OpenJiuwenConfig.from_mapping({**_base(), "checkpoint_db_path": str(db)})
    assert config.checkpoint_db_path == str(tmp_path.joinpath("store", "cp.db").resolve())

    db_with_suffix = tmp_path / "store" / "cp.db"
    monkeypatch.setenv("OPENJIUWEN_CHECKPOINT_DB", str(db_with_suffix))
    env_config = OpenJiuwenConfig.from_mapping(_base())
    assert env_config.checkpoint_db_path == str(db_with_suffix.resolve())

    with pytest.raises(ConfigurationError, match="in-memory"):
        OpenJiuwenConfig.from_mapping({**_base(), "checkpoint_db_path": ":memory:"})


def test_native_mcp_config_object_passes_through(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)

    class _NativeMcp:
        server_name = "native"
        client_type = "sse"

    native = _NativeMcp()
    config = OpenJiuwenConfig.from_mapping({**_base(), "mcp_servers": [native]})
    assert config.mcp_servers == (native,)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"name": "x"}, "requires a non-empty command"),
        ({"name": "x", "transport": "sse"}, "transport must be"),
        ({"name": "x", "transport": "http"}, "requires a non-empty url"),
        ({"name": "x", "command": "run", "url": "https://x"}, "does not accept url"),
        ({"name": "x", "transport": "http", "url": "https://x", "command": "run"}, "does not accept command"),
        ({"transport": "stdio", "command": "run"}, "name must be"),
        ({"name": "x", "command": "run", "extra": 1}, "unknown MCP server config keys"),
        ({"name": "x", "command": "run", "env": {"A": 1}}, "env must map strings"),
        ({"name": "x", "command": "run", "timeout_s": 0}, "timeout_s"),
        (object(), "mapping or an openJiuwen"),
    ],
)
def test_invalid_mcp_servers_are_rejected(
    monkeypatch: pytest.MonkeyPatch, entry: Any, message: str
) -> None:
    _clear_env(monkeypatch)
    with pytest.raises(ConfigurationError, match=message):
        OpenJiuwenConfig.from_mapping({**_base(), "mcp_servers": [entry]})
