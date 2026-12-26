"""Unit tests for the DeepSeek adapter-owned example profile."""

from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck.harnesses.deepseek import example_profile


def test_quickstart_requires_explicit_dsh_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DSH_HOME", raising=False)
    with pytest.raises(SystemExit) as exc_info:
        example_profile.scenario("quickstart")
    assert exc_info.value.code == 2
    _ = tmp_path


def test_quickstart_reads_environment_overrides(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / "example-home"
    monkeypatch.setenv("DSH_HOME", str(home))
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    monkeypatch.setenv("DEEPSEEK_PROVIDER", "deepseek-official")
    monkeypatch.setenv("DEEPSEEK_REASONING_EFFORT", "high")
    monkeypatch.setenv("DSH_BIN", "dsh-custom")
    scenario = example_profile.scenario("quickstart")
    open_kwargs = scenario["open_kwargs"]
    assert open_kwargs["config"] == {
        "dsh_home": str(home.resolve()),
        "provider": "deepseek-official",
        "model": "deepseek-v4-pro",
        "reasoning_effort": "high",
        "dsh_bin": "dsh-custom",
    }
    assert "Hello from HarnessDeck" in open_kwargs["instructions"]
    assert scenario["prompts"] == ("Say hello.",)
    assert home.is_dir()


def test_checkpoint_scenario_uses_temporary_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DSH_HOME", raising=False)
    scenario = example_profile.scenario("checkpoint", temp_dir=tmp_path)
    config = scenario["open_kwargs"]["config"]
    home = tmp_path / "dsh-home"
    assert config["dsh_home"] == str(home)
    assert home.is_dir()
    assert len(scenario["prompts"]) == 2


def test_turn_control_scenario_returns_four_prompts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "home"))
    scenario = example_profile.scenario("turn_control")
    assert len(scenario["prompts"]) == 4
    assert "instructions" in scenario["open_kwargs"]


def test_mcp_scenario_builds_portable_stdio_server(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "home"))
    server_script = tmp_path / "mcp_add_server.py"
    server_script.write_text("# placeholder\n", encoding="utf-8")
    scenario = example_profile.scenario("mcp", server_script=server_script)
    open_kwargs = scenario["open_kwargs"]
    servers = open_kwargs["mcp_servers"]
    assert len(servers) == 1
    assert servers[0].name == "example-add"
    assert servers[0].command[1] == str(server_script)
    assert "MCP add tool" in open_kwargs["instructions"]
    assert scenario["prompts"]


@pytest.mark.parametrize("name", ["tools", "approvals", "user_input", "models"])
def test_unsupported_generic_scenarios_fail_clearly(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "home"))
    options: dict[str, object] = {}
    if name in {"tools", "approvals", "user_input"}:
        options["tool"] = object()
    if name == "approvals":
        options["approvals"] = object()
    if name == "user_input":
        options["user_inputs"] = object()
    with pytest.raises(ValueError, match="deepseek"):
        example_profile.scenario(name, **options)


def test_unknown_scenario_raises_key_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DSH_HOME", str(tmp_path / "home"))
    with pytest.raises(KeyError, match="unknown example scenario"):
        example_profile.scenario("missing")
