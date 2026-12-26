"""Packaged conformance suite executed against the DeepSeek adapter profile."""

from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck.testing import ALL_CHECKS
from tests.integration.deepseek.conformance_profile import DeepSeekConformanceProfile


@pytest.fixture
def deepseek_profile(
    deepseek_fake_launcher: None, deepseek_state_file: Path
) -> DeepSeekConformanceProfile:
    return DeepSeekConformanceProfile(deepseek_state_file)


@pytest.mark.parametrize(("name", "check"), ALL_CHECKS, ids=[name for name, _ in ALL_CHECKS])
async def test_deepseek_conformance(
    deepseek_profile: DeepSeekConformanceProfile, name: str, check
) -> None:
    await check(deepseek_profile)
