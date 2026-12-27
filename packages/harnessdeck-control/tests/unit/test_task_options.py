"""Unit tests for per-task portable skills and MCP server normalization."""

from __future__ import annotations

from pathlib import Path

import pytest
from harnessdeck import McpServerSpec, Skill

from harnessdeck_control import TaskRequest
from harnessdeck_control.domain import (
    mcp_servers_from_json,
    mcp_servers_to_json,
    skills_from_json,
    skills_to_json,
)


def test_task_request_normalizes_skills_and_mcp_servers() -> None:
    request = TaskRequest(
        prompt="hello",
        skills=[
            Skill(name="inline", description="Inline skill.", instructions="Do it."),
            {"name": "mapped", "description": "Mapped skill.", "instructions": "Do mapped."},
        ],
        mcp_servers=[
            {"name": "local-add", "command": "python", "args": ["-m", "server"]},
            McpServerSpec.from_mapping(
                {"name": "remote", "transport": "http", "url": "https://example.invalid/mcp"}
            ),
        ],
    )
    assert [skill.name for skill in request.skills] == ["inline", "mapped"]
    assert [server.name for server in request.mcp_servers] == ["local-add", "remote"]
    assert request.mcp_servers[0].command == ("python", "-m", "server")

    skills_json = skills_to_json(request.skills)
    assert [skill.name for skill in skills_from_json(skills_json)] == ["inline", "mapped"]
    mcp_json = mcp_servers_to_json(request.mcp_servers)
    restored = mcp_servers_from_json(mcp_json)
    assert [server.name for server in restored] == ["local-add", "remote"]


def test_task_request_normalizes_skill_path(tmp_path: Path) -> None:
    skill_dir = tmp_path / "triage"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\nname: triage\ndescription: Triage.\n---\n\nRead logs first.\n",
        encoding="utf-8",
    )
    request = TaskRequest(prompt="hello", skills=[str(skill_dir)])
    assert request.skills[0].name == "triage"
    assert request.skills[0].instructions == "Read logs first."


@pytest.mark.parametrize(
    "kwargs",
    [
        {"skills": "not-a-list"},
        {"skills": [{"name": "x"}]},
        {"skills": [{"name": "x", "instructions": "a", "extra": 1}]},
        {"skills": ["missing-path"]},
        {"skills": [Skill(name="same", instructions="a"), Skill(name="SAME", instructions="b")]},
        {"mcp_servers": "not-a-list"},
        {"mcp_servers": [{"name": "missing-command"}]},
        {
            "mcp_servers": [
                {"name": "same", "command": "python"},
                {"name": "SAME", "command": "python"},
            ]
        },
    ],
)
def test_task_request_rejects_bad_skills_and_mcp_servers(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        TaskRequest(prompt="hello", **kwargs)  # type: ignore[arg-type]
