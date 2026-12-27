"""Unit tests for loading DeepSeek provider credentials from OpenCode JSONC."""

from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck_control.credentials import (
    apply_provider_env,
    load_opencode_provider,
)
from harnessdeck_control.domain import ValidationError

_SAMPLE_CONFIG = """
{
  // local OpenCode config
  "provider": {
    "other": {
      "options": {"baseURL": "https://example.invalid/v1", "apiKey": "other-key"}
    },
    "deepseek-site-toga": {
      "options": {
        "baseURL": "https://api.deepseek.com",
        "apiKey": "test-key-secret-123",
      },
      "models": {
        "deepseek-v4-pro": {"id": "deepseek-v4-pro"},
        "deepseek-v4-flash": {"id": "deepseek-v4-flash"},
      },
    },
  },
}
"""


def _write(tmp_path: Path) -> Path:
    path = tmp_path / "opencode.jsonc"
    path.write_text(_SAMPLE_CONFIG, encoding="utf-8")
    return path


def test_load_opencode_provider_selects_first_deepseek_provider(tmp_path: Path) -> None:
    provider = load_opencode_provider(_write(tmp_path))
    assert provider.provider == "deepseek-site-toga"
    assert provider.model == "deepseek-v4-flash"
    assert provider.base_url == "https://api.deepseek.com"
    assert "test-key-secret-123" not in repr(provider)


def test_load_opencode_provider_supports_explicit_provider_and_errors(tmp_path: Path) -> None:
    path = _write(tmp_path)
    provider = load_opencode_provider(path, "deepseek-site-toga")
    assert provider.provider == "deepseek-site-toga"
    with pytest.raises(ValidationError, match="provider not found"):
        load_opencode_provider(path, "missing")
    with pytest.raises(ValidationError, match="could not read"):
        load_opencode_provider(tmp_path / "missing.jsonc")

    no_deepseek = tmp_path / "other.jsonc"
    no_deepseek.write_text('{"provider": {"x": {"options": {}}}}', encoding="utf-8")
    with pytest.raises(ValidationError, match="no DeepSeek provider"):
        load_opencode_provider(no_deepseek)


def test_apply_provider_env_sets_adapter_env_without_printing_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "OPENJIUWEN_MODEL_NAME",
        "OPENJIUWEN_API_KEY",
        "OPENJIUWEN_API_BASE",
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_BASE_URL",
        "DSH_HOME",
    ):
        monkeypatch.delenv(name, raising=False)
    dsh_home = tmp_path / "dsh"
    monkeypatch.setenv("DSH_HOME", str(dsh_home))
    provider = load_opencode_provider(_write(tmp_path))

    apply_provider_env(provider)

    import os

    assert os.environ["OPENJIUWEN_MODEL_NAME"] == "deepseek-v4-flash"
    assert os.environ["OPENJIUWEN_API_KEY"] == "test-key-secret-123"
    assert os.environ["OPENJIUWEN_API_BASE"] == "https://api.deepseek.com"
    assert os.environ["DEEPSEEK_API_KEY"] == "test-key-secret-123"
    assert os.environ["DEEPSEEK_BASE_URL"] == "https://api.deepseek.com/anthropic"
    assert os.environ["DSH_HOME"] == str(dsh_home)
