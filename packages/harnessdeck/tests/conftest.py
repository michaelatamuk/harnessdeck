from __future__ import annotations

import pytest

from harnessdeck.harnesses.mock import MockAdapter


@pytest.fixture
def adapter() -> MockAdapter:
    return MockAdapter()


@pytest.fixture
def harness(adapter: MockAdapter):
    return adapter.create()
