"""Shared fixtures and builders for openJiuwen integration tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harnessdeck import HarnessContext
from tests.integration.fixtures.fake_openai import FakeOpenAIServer


def config_for(server: FakeOpenAIServer, **overrides: Any) -> dict[str, Any]:
    config: dict[str, Any] = {
        "model_name": "fake-model",
        "model_provider": "OpenAI",
        "api_key": "test-key",
        "api_base": server.base_url,
        "verify_ssl": False,
        "max_iterations": 4,
        "checkpoint_db_path": server.checkpoint_db,
    }
    config.update(overrides)
    return config


def context_for(**overrides: Any) -> HarnessContext:
    values: dict[str, Any] = {
        "agent_name": "openjiuwen-test",
        "workspace": ".",
        "instructions": "You are a test agent for HarnessDeck.",
    }
    values.update(overrides)
    return HarnessContext(**values)


def card_for(name: str, description: str = "Test tool") -> Any:
    from openjiuwen.core.foundation.tool import ToolCard

    return ToolCard(
        name=name,
        description=description,
        input_params={
            "type": "object",
            "properties": {
                "a": {"type": "number"},
                "b": {"type": "number"},
            },
        },
    )


def make_add_tool(name: str = "add") -> Any:
    from openjiuwen.core.foundation.tool import LocalFunction

    return LocalFunction(card=card_for(name, "Add two numbers."), func=lambda a, b: a + b)


def make_async_add_tool(name: str = "add") -> Any:
    from openjiuwen.core.foundation.tool import LocalFunction

    async def _add(a: float, b: float) -> float:
        return a + b

    return LocalFunction(card=card_for(name, "Add two numbers asynchronously."), func=_add)


def make_exploding_tool(name: str = "explode") -> Any:
    from openjiuwen.core.foundation.tool import LocalFunction

    def _explode(**kwargs: Any) -> Any:
        raise ValueError("tool exploded intentionally")

    return LocalFunction(card=card_for(name, "Always fails."), func=_explode)


def make_large_output_tool(name: str = "blowup", size: int = 20_000) -> Any:
    from openjiuwen.core.foundation.tool import LocalFunction

    def _blowup(**kwargs: Any) -> str:
        return "x" * size

    return LocalFunction(card=card_for(name, "Returns a large string."), func=_blowup)


def checkpoint_db_for(tmp_path: Path, name: str = "checkpoints.db") -> str:
    return str(tmp_path / name)
