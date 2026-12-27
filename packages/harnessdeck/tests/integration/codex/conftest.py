"""Shared fixtures for Codex adapter integration tests."""

from __future__ import annotations

from pathlib import Path

import pytest

import harnessdeck.harnesses.codex.app_server.launcher as codex_launcher
from tests.integration.codex.conformance_profile import fake_command


@pytest.fixture
def codex_fake_launcher(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patch the Codex launcher to spawn the fake app-server module."""

    monkeypatch.setattr(codex_launcher, "build_command", fake_command)


@pytest.fixture
def codex_state_file(tmp_path: Path) -> Path:
    return tmp_path / "codex_fake_state.json"
