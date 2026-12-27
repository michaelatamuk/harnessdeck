"""Packaged conformance suite executed against the mock adapter profile."""

from __future__ import annotations

import pytest

from harnessdeck.testing import ALL_CHECKS
from tests.contract.mock_conformance_profile import MockConformanceProfile


@pytest.mark.parametrize(("name", "check"), ALL_CHECKS, ids=[name for name, _ in ALL_CHECKS])
async def test_mock_conformance(name: str, check) -> None:
    profile = MockConformanceProfile()
    await check(profile)
    profile.release_slow()
