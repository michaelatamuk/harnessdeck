"""Packaged conformance suite executed against the Claude adapter profile."""

from __future__ import annotations

import pytest

pytest.importorskip("claude_agent_sdk")

import harnessdeck.harnesses.claude.connection as claude_connection_module
from harnessdeck.testing import ALL_CHECKS
from tests.integration.claude.conformance_profile import ClaudeConformanceProfile
from tests.integration.fixtures.claude_fake import FakeClaudeState, build_fake_claude_sdk


@pytest.fixture
def claude_profile(monkeypatch: pytest.MonkeyPatch):
    state = FakeClaudeState()
    sdk = build_fake_claude_sdk(state)
    monkeypatch.setattr(claude_connection_module, "load_claude_sdk", lambda: sdk)
    profile = ClaudeConformanceProfile(state)
    yield profile
    state.release_slow.set()


@pytest.mark.parametrize(("name", "check"), ALL_CHECKS, ids=[name for name, _ in ALL_CHECKS])
async def test_claude_conformance(
    claude_profile: ClaudeConformanceProfile, name: str, check
) -> None:
    await check(claude_profile)
