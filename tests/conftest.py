from __future__ import annotations

import pytest

from harnessdeck.drivers.mock import MockProvider


@pytest.fixture
def provider() -> MockProvider:
    return MockProvider()


@pytest.fixture
def harness(provider: MockProvider):
    return provider.create()
