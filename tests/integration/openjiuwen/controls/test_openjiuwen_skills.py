"""Integration tests for openJiuwen Agent Skills registration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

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
    registrar = getattr(harness, "_skills", None)
    op_id = registrar.sys_operation_id if registrar is not None else None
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


class _FakeResponse:
    def __init__(
        self,
        *,
        payload: dict[str, Any] | None = None,
        content: bytes = b"",
        status_code: int = 200,
    ) -> None:
        self._payload = payload or {}
        self.content = content
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> dict[str, Any]:
        return self._payload


async def test_remote_skill_from_github_downloads_and_registers(
    fake_openai: FakeOpenAIServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openjiuwen.core.runner import Runner
    from openjiuwen.core.single_agent.skills import remote_skill_util

    skill_md = (
        "---\n"
        "name: remote-guide\n"
        "description: Remote release guide from GitHub.\n"
        "---\n"
        "\n"
        "# Remote guide\n"
    )
    tree_payload = {
        "tree": [
            {"path": "skills/remote-guide/SKILL.md", "type": "blob", "sha": "1"},
            {"path": "skills/remote-guide/EXTRA.md", "type": "blob", "sha": "2"},
        ],
        "truncated": False,
    }
    calls: list[dict[str, Any]] = []

    def fake_get(
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> _FakeResponse:
        _ = timeout
        calls.append({"url": url, "headers": dict(headers or {}), "params": dict(params or {})})
        normalized = url.replace("\\", "/")
        if "/git/trees/HEAD" in normalized:
            return _FakeResponse(payload=tree_payload)
        if "/contents/skills/remote-guide/SKILL.md" in normalized:
            return _FakeResponse(content=skill_md.encode("utf-8"))
        if "/contents/skills/remote-guide/EXTRA.md" in normalized:
            return _FakeResponse(content=b"extra content")
        return _FakeResponse(status_code=404)

    monkeypatch.setattr(remote_skill_util.requests, "get", fake_get)
    skills_dir = tmp_path / "remote-skills"
    config = config_for(
        fake_openai,
        remote_skills=[
            {
                "repo_owner": "acme",
                "repo_name": "skill-repo",
                "skills_dir": str(skills_dir),
                "token": "ghp_secret_token",
            }
        ],
    )
    harness = OpenJiuwenAdapter().create(config)
    await harness.start(context_for())
    registrar = getattr(harness, "_skills", None)
    op_id = registrar.sys_operation_id if registrar is not None else None
    try:
        assert op_id is not None
        assert (skills_dir / "remote-guide" / "SKILL.md").read_text(encoding="utf-8") == skill_md
        assert (skills_dir / "remote-guide" / "EXTRA.md").read_bytes() == b"extra content"
        assert calls and any(
            call["headers"].get("Authorization") == "Bearer ghp_secret_token" for call in calls
        )

        receipt = await harness.send(HarnessInput("hello remote skill"))
        terminal = terminal_of(await collect_turn(harness, receipt.turn_id, timeout=20))
        assert terminal.phase is TurnPhase.FINISHED
        system_text = str(fake_openai.state.requests[-1]["messages"][0].get("content", ""))
        assert "remote-guide" in system_text
        assert "Remote release guide from GitHub." in system_text
    finally:
        await harness.stop()

    assert op_id is not None
    assert Runner.resource_mgr.get_sys_operation(op_id) is None


async def test_remote_skill_download_failure_is_safe(
    fake_openai: FakeOpenAIServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from openjiuwen.core.single_agent.skills import remote_skill_util

    def failing_get(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("github unavailable")

    monkeypatch.setattr(remote_skill_util.requests, "get", failing_get)
    harness = OpenJiuwenAdapter().create(
        config_for(
            fake_openai,
            remote_skills=[
                {
                    "repo_owner": "acme",
                    "repo_name": "skill-repo",
                    "skills_dir": str(tmp_path / "failed-skills"),
                    "token": "ghp_secret_token",
                }
            ],
        )
    )
    with pytest.raises(ConfigurationError, match="failed to download openjiuwen remote skill") as caught:
        await harness.start(context_for())
    assert "ghp_secret_token" not in str(caught.value)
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
