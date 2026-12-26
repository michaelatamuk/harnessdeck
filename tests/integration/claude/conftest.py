"""Shared fixtures for Claude adapter integration tests."""

from __future__ import annotations

import pytest

pytest.importorskip("claude_agent_sdk")

import harnessdeck.harnesses.claude.connection as claude_connection_module
from tests.integration.fixtures.claude_fake import FakeClaudeState, build_fake_claude_sdk


@pytest.fixture
def fake_claude(monkeypatch: pytest.MonkeyPatch):
    state = FakeClaudeState()
    sdk = build_fake_claude_sdk(state)
    monkeypatch.setattr(claude_connection_module, "load_claude_sdk", lambda: sdk)
    yield state
    state.release_slow.set()
