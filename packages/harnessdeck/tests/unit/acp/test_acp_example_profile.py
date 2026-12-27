"""Unit tests for the ACP adapter-owned example profile."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from harnessdeck.harnesses.acp import example_profile


def test_quickstart_requires_acp_bin_or_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACP_BIN", raising=False)
    monkeypatch.delenv("ACP_COMMAND", raising=False)
    with pytest.raises(SystemExit) as exc_info:
        example_profile.scenario("quickstart")
    assert exc_info.value.code == 2


def test_quickstart_uses_acp_bin_and_args(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACP_BIN", "gemini")
    monkeypatch.setenv("ACP_ARGS", '["--acp"]')
    monkeypatch.delenv("ACP_COMMAND", raising=False)
    scenario = example_profile.scenario("quickstart")
    config = scenario["open_kwargs"]["config"]
    assert config == {"acp_bin": "gemini", "acp_args": ("--acp",)}
    assert "Hello from HarnessDeck" in scenario["open_kwargs"]["instructions"]
    assert scenario["prompts"] == ("Say hello.",)


def test_invalid_acp_args_exits_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACP_BIN", "gemini")
    monkeypatch.setenv("ACP_ARGS", "not-json")
    monkeypatch.delenv("ACP_COMMAND", raising=False)
    with pytest.raises(SystemExit) as exc_info:
        example_profile.scenario("quickstart")
    assert exc_info.value.code == 2
    monkeypatch.setenv("ACP_ARGS", '{"not": "a list"}')
    with pytest.raises(SystemExit) as exc_info:
        example_profile.scenario("quickstart")
    assert exc_info.value.code == 2


def test_quickstart_uses_acp_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACP_BIN", raising=False)
    monkeypatch.setenv("ACP_COMMAND", '["python", "-m", "my_agent", "--acp"]')
    scenario = example_profile.scenario("checkpoint")
    config = scenario["open_kwargs"]["config"]
    assert config == {"acp_command": ("python", "-m", "my_agent", "--acp")}
    assert len(scenario["prompts"]) == 2


def test_turn_control_and_mcp_scenarios(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ACP_BIN", "gemini")
    monkeypatch.delenv("ACP_COMMAND", raising=False)
    turn_control = example_profile.scenario("turn_control")
    assert len(turn_control["prompts"]) == 4

    server_script = tmp_path / "mcp_add_server.py"
    server_script.write_text("# placeholder\n", encoding="utf-8")
    mcp = example_profile.scenario("mcp", server_script=server_script)
    open_kwargs = mcp["open_kwargs"]
    servers = open_kwargs["mcp_servers"]
    assert len(servers) == 1
    assert servers[0].name == "example-add"
    assert servers[0].command == (sys.executable, str(server_script))
    assert "MCP add tool" in open_kwargs["instructions"]
    assert mcp["prompts"]


@pytest.mark.parametrize("name", ["tools", "approvals", "user_input", "models"])
def test_unsupported_generic_scenarios_fail_clearly(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv("ACP_BIN", "gemini")
    monkeypatch.delenv("ACP_COMMAND", raising=False)
    options: dict[str, object] = {}
    if name in {"tools", "approvals", "user_input"}:
        options["tool"] = object()
    if name == "approvals":
        options["approvals"] = object()
    if name == "user_input":
        options["user_inputs"] = object()
    with pytest.raises(ValueError, match="acp"):
        example_profile.scenario(name, **options)


def test_unknown_scenario_raises_key_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACP_BIN", "gemini")
    monkeypatch.delenv("ACP_COMMAND", raising=False)
    with pytest.raises(KeyError, match="unknown example scenario"):
        example_profile.scenario("missing")
