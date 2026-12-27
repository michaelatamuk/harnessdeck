"""Packaged conformance suite executed against the openJiuwen adapter profile."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.testing import ALL_CHECKS
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.conformance_profile import OpenJiuwenConformanceProfile


@pytest.fixture
def openjiuwen_profile(tmp_path: Path):
    with FakeOpenAIServer() as server:
        server.checkpoint_db = str(tmp_path / "checkpoints.db")
        profile = OpenJiuwenConformanceProfile(server)
        yield profile
        profile.release_slow()


@pytest.mark.parametrize(("name", "check"), ALL_CHECKS, ids=[name for name, _ in ALL_CHECKS])
async def test_openjiuwen_conformance(
    openjiuwen_profile: OpenJiuwenConformanceProfile, name: str, check
) -> None:
    await check(openjiuwen_profile)
