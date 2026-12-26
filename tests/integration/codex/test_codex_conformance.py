"""Packaged conformance suite executed against the Codex adapter profile."""

from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck.testing import ALL_CHECKS
from tests.integration.codex.conformance_profile import CodexConformanceProfile


@pytest.fixture
def codex_profile(
    codex_fake_launcher: None, codex_state_file: Path
) -> CodexConformanceProfile:
    return CodexConformanceProfile(codex_state_file)


@pytest.mark.parametrize(("name", "check"), ALL_CHECKS, ids=[name for name, _ in ALL_CHECKS])
async def test_codex_conformance(
    codex_profile: CodexConformanceProfile, name: str, check
) -> None:
    await check(codex_profile)
