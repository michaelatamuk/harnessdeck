from __future__ import annotations

from pathlib import Path

import pytest

from tests.integration.fixtures.fake_openai import FakeOpenAIServer


@pytest.fixture
def fake_openai(tmp_path: Path):
    with FakeOpenAIServer() as server:
        server.checkpoint_db = str(tmp_path / "checkpoints.db")
        yield server
