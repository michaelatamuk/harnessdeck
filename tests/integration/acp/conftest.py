"""Shared fixtures for ACP adapter integration tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def acp_state_file(tmp_path: Path) -> Path:
    return tmp_path / "acp_fake_state.json"
