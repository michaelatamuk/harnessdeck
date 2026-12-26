"""Integration tests for openJiuwen Agent Skills registration."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("openjiuwen")

from harnessdeck.core import ConfigurationError, HarnessInput, TurnPhase
from harnessdeck.harnesses.openjiuwen import OpenJiuwenAdapter
from harnessdeck.testing import collect_turn, terminal_of
from tests.integration.fixtures.fake_openai import FakeOpenAIServer
from tests.integration.openjiuwen.helpers import config_for, context_for


def _write_skill(root: Path, name: str = "domain-guide") -> Path:
    skill_dir = root / "skills" / name
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: domain-guide\n"
        "description: Use this skill for the release checklist.\n"
        "---\n"
        "\n"
        "# Domain guide\n"
        "\n"
        "Follow the release checklist and answer with COBALT-SKILL.\n",
        encoding="utf-8",
    )
    return skill_dir


async def test_skill_directory_is_registered_and_prompted(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    from openjiuwen.core.runner import Runner

    skill_dir = _write_skill(tmp_path)
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, skills=[str(skill_dir)]))
    await harness.start(context_for())
    op_id = getattr(harness, "_sys_operation_id", None)
    try:
        assert op_id is not None
        receipt = await harness.send(HarnessInput("hello skill"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        terminal = terminal_of(events)
        assert terminal.phase is TurnPhase.FINISHED
        assert terminal.result is not None

        request = fake_openai.state.requests[-1]
        system_text = " ".join(
            str(message.get("content", ""))
            for message in request["messages"]
            if message.get("role") == "system"
        )
        assert "domain-guide" in system_text
        assert "release checklist" in system_text
        tool_names = [
            str((tool.get("function") or {}).get("name", ""))
            for tool in request.get("tools") or []
            if isinstance(tool, dict)
        ]
        assert any("read_file" in name for name in tool_names)
    finally:
        await harness.stop()

    runner = Runner.resource_mgr
    assert op_id is not None
    assert runner.get_sys_operation(op_id) is None


async def test_skill_parent_directory_registers_nested_skills(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    _write_skill(tmp_path)
    skills_root = tmp_path / "skills"
    harness = OpenJiuwenAdapter().create(config_for(fake_openai, skills=[str(skills_root)]))
    await harness.start(context_for())
    try:
        receipt = await harness.send(HarnessInput("hello nested skill"))
        events = await collect_turn(harness, receipt.turn_id, timeout=20)
        assert terminal_of(events).phase is TurnPhase.FINISHED
        system_text = str(fake_openai.state.requests[-1]["messages"][0].get("content", ""))
        assert "domain-guide" in system_text
    finally:
        await harness.stop()


async def test_missing_skill_path_fails_before_start(
    fake_openai: FakeOpenAIServer, tmp_path: Path
) -> None:
    harness = OpenJiuwenAdapter().create(
        config_for(fake_openai, skills=[str(tmp_path / "does-not-exist")])
    )
    with pytest.raises(ConfigurationError, match="does not exist"):
        await harness.start(context_for())
    await harness.stop()


async def test_invalid_skill_config_is_rejected() -> None:
    with pytest.raises(ConfigurationError, match="skills must be a sequence"):
        OpenJiuwenAdapter().create(
            {
                "model_name": "fake-model",
                "api_key": "test-key",
                "api_base": "http://127.0.0.1:1/v1",
                "skills": "not-a-list",
            }
        )
