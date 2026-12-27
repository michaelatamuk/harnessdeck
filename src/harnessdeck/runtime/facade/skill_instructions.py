"""Coerce portable skills and compose them into session instructions."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ...core.errors.system.configuration_error import ConfigurationError
from ...core.models.skills import Skill


def normalize_skills(skills: Sequence[Skill | str | Path] | None) -> tuple[Skill, ...]:
    """Return validated portable skills, loading path entries from SKILL.md."""

    if not skills:
        return ()
    normalized: list[Skill] = []
    seen: set[str] = set()
    for entry in skills:
        if isinstance(entry, Skill):
            skill = entry
        elif isinstance(entry, (str, Path)):
            skill = Skill.from_path(entry)
        else:
            raise ConfigurationError(
                "skills must contain Skill instances or paths to SKILL.md / skill directories"
            )
        key = skill.name.casefold()
        if key in seen:
            raise ConfigurationError(f"duplicate skill name: {skill.name!r}")
        seen.add(key)
        normalized.append(skill)
    return tuple(normalized)


def compose_instructions(instructions: str, skills: Sequence[Skill]) -> str:
    """Append portable skill instructions to the host instructions, if any."""

    if not skills:
        return instructions
    blocks: list[str] = []
    for skill in skills:
        block = f"### Skill: {skill.name}"
        if skill.description:
            block += f"\n{skill.description}"
        block += f"\n\n{skill.instructions}"
        blocks.append(block)
    header = (
        "## Skills\n\n"
        "The following skills are available for this session. "
        "When a task matches a skill's description, follow that skill's instructions."
    )
    skill_text = header + "\n\n" + "\n\n".join(blocks)
    base = instructions.strip()
    return f"{base}\n\n{skill_text}" if base else skill_text


__all__ = ["compose_instructions", "normalize_skills"]
