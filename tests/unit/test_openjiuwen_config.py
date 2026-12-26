from __future__ import annotations

from typing import Any

import pytest

from harnessdeck.core import Capability, ConfigurationError
from harnessdeck.drivers.openjiuwen import OpenJiuwenConfig, OpenJiuwenProvider

_ENV_KEYS = (
    "OPENJIUWEN_MODEL_NAME",
    "MODEL_NAME",
    "OPENJIUWEN_MODEL_PROVIDER",
    "MODEL_PROVIDER",
    "OPENJIUWEN_API_KEY",
    "OPENAI_API_KEY",
    "API_KEY",
    "OPENJIUWEN_API_BASE",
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


def test_provider_metadata_works_without_importing_openjiuwen() -> None:
    provider = OpenJiuwenProvider()
    assert provider.info.name == "openjiuwen"
    assert provider.info.capabilities == frozenset({Capability.GRACEFUL_ABORT, Capability.HOST_TOOLS})
    assert provider.info.required_host_capabilities == frozenset()


def test_config_reads_environment_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("OPENJIUWEN_MODEL_NAME", "env-model")
    monkeypatch.setenv("OPENJIUWEN_MODEL_PROVIDER", "OpenAI")
    monkeypatch.setenv("OPENJIUWEN_API_KEY", "env-key")
    monkeypatch.setenv("OPENJIUWEN_API_BASE", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("LLM_SSL_VERIFY", "false")

    config = OpenJiuwenConfig.from_mapping({})
    assert config.model_name == "env-model"
    assert config.model_provider == "OpenAI"
    assert config.api_key == "env-key"
    assert config.api_base == "http://127.0.0.1:9/v1"
    assert config.verify_ssl is False
    assert config.max_iterations == 5
    assert config.tools == ()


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
        OpenJiuwenProvider().create(values)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"unknown": 1}, "unknown openjiuwen driver config keys"),
        ({"max_iterations": 0}, "max_iterations"),
        ({"max_iterations": True}, "max_iterations"),
        ({"event_buffer_capacity": 0}, "event_buffer_capacity"),
        ({"verify_ssl": "maybe"}, "verify_ssl"),
        ({"tools": [object()]}, "card"),
        ({"tools": "not-a-sequence"}, "tools"),
        ({"session_id": "  "}, "session_id"),
        ({"system_prompt": 42}, "system_prompt"),
    ],
)
def test_invalid_config_is_rejected(
    monkeypatch: pytest.MonkeyPatch, overrides: dict[str, Any], message: str
) -> None:
    _clear_env(monkeypatch)
    values = {**_base(), **overrides}
    with pytest.raises(ConfigurationError, match=message):
        OpenJiuwenProvider().create(values)


def test_config_accepts_tool_objects(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)

    class _Tool:
        card = object()

    tool = _Tool()
    config = OpenJiuwenConfig.from_mapping({**_base(), "tools": [tool]})
    assert config.tools == (tool,)
