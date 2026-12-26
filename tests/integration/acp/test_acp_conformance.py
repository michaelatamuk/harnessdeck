"""Packaged conformance suite executed against the ACP adapter profile."""

from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck.testing import ALL_CHECKS
from tests.integration.acp.conformance_profile import AcpConformanceProfile


@pytest.fixture
def acp_profile(tmp_path: Path) -> AcpConformanceProfile:
    return AcpConformanceProfile(tmp_path / "acp_fake_state.json")


@pytest.mark.parametrize(("name", "check"), ALL_CHECKS, ids=[name for name, _ in ALL_CHECKS])
async def test_acp_conformance(acp_profile: AcpConformanceProfile, name: str, check) -> None:
    _ = name
    await check(acp_profile)
