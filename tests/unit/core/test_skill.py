"""Unit tests for the portable Skill contract and SKILL.md loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from harnessdeck import ConfigurationError, Skill


def test_skill_normalizes_fields_and_rejects_invalid_values() -> None:
    skill = Skill(
        name="  release-guide  ",
        description="  How to cut a release.  ",
        instructions="\n  Run the tests first.\n",
    )
    assert skill.name == "release-guide"
    assert skill.description == "How to cut a release."
    assert skill.instructions == "Run the tests first."

    with pytest.raises(ValueError, match="skill name"):
        Skill(name="  ", instructions="Do work.")
    with pytest.raises(ValueError, match="skill description"):
        Skill(name="x", description=5, instructions="Do work.")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="skill instructions"):
        Skill(name="x", instructions="  ")


def test_skill_from_path_loads_directory_and_frontmatter(tmp_path: Path) -> None:
    skill_dir = tmp_path / "release-guide"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: 'release-guide'\n"
        "description: \"Cut a release safely.\"\n"
        "license: MIT\n"
        "---\n\n"
        "# Release guide\n\n"
        "Run the tests before tagging.\n",
        encoding="utf-8",
    )

    skill = Skill.from_path(skill_dir)

    assert skill.name == "release-guide"
    assert skill.description == "Cut a release safely."
    assert skill.instructions.startswith("# Release guide")
    assert "Run the tests before tagging." in skill.instructions
    assert "license" not in skill.instructions


def test_skill_from_path_accepts_direct_file_and_uses_folder_name(tmp_path: Path) -> None:
    skill_dir = tmp_path / "triage"
    skill_dir.mkdir()
    skill_file = skill_dir / "skill.md"
    skill_file.write_text("Read the logs, then report the cause.\n", encoding="utf-8")

    skill = Skill.from_path(skill_file)

    assert skill.name == "triage"
    assert skill.description == ""
    assert skill.instructions == "Read the logs, then report the cause."


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ("missing", "skill path does not exist"),
        ("no_file", "has no SKILL.md"),
        ("wrong_file", "must be named SKILL.md"),
        ("empty_body", "skill has no instructions"),
    ],
)
def test_skill_from_path_rejects_bad_sources(
    tmp_path: Path, setup: str, message: str
) -> None:
    target = tmp_path / "bad-skill"
    if setup != "missing":
        target.mkdir()
    if setup == "wrong_file":
        target = target / "README.md"
        target.write_text("not a skill", encoding="utf-8")
    elif setup == "empty_body":
        (target / "SKILL.md").write_text("---\nname: empty\ndescription: Empty\n---\n", encoding="utf-8")

    with pytest.raises(ConfigurationError, match=message):
        Skill.from_path(target)
