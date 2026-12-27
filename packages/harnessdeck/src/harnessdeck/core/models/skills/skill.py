"""Portable host-provided skill declaration shared by every harness."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ...errors.system.configuration_error import ConfigurationError


@dataclass(frozen=True, slots=True)
class Skill:
    """A portable skill: named instructions a model should follow when relevant.

    Portable skills carry ``SKILL.md`` text only. Each adapter receives them as
    part of the session instructions; adapter-native skill mechanisms stay
    available through adapter-specific config or turn input.
    """

    name: str
    description: str = ""
    instructions: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("skill name must be a non-empty string")
        if not isinstance(self.description, str):
            raise ValueError("skill description must be a string")
        if not isinstance(self.instructions, str) or not self.instructions.strip():
            raise ValueError("skill instructions must be a non-empty string")
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "instructions", self.instructions.strip())

    @classmethod
    def from_path(cls, path: str | Path) -> Skill:
        """Load one skill from a skill directory or a direct ``SKILL.md`` file.

        A directory must contain ``SKILL.md`` at its root. The file may start
        with frontmatter containing ``name`` and ``description``; other
        frontmatter keys are ignored. Without a frontmatter name, the skill
        directory name is used.
        """

        raw = str(path)
        candidate = Path(path).expanduser()
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            raise ConfigurationError(f"invalid skill path {raw!r}: {exc}") from None
        if not resolved.exists():
            raise ConfigurationError(f"skill path does not exist: {raw!r}")
        if resolved.is_dir():
            entries = list(resolved.iterdir())
            skill_file = next(
                (
                    entry
                    for entry in entries
                    if entry.is_file() and entry.name.lower() == "skill.md"
                ),
                None,
            )
            if skill_file is None:
                raise ConfigurationError(f"skill directory has no SKILL.md: {raw!r}")
        elif resolved.is_file():
            if resolved.name.lower() != "skill.md":
                raise ConfigurationError(f"skill file must be named SKILL.md: {raw!r}")
            skill_file = resolved
        else:
            raise ConfigurationError(f"skill path is not a file or directory: {raw!r}")
        try:
            text = skill_file.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise ConfigurationError(f"could not read skill file {raw!r}: {type(exc).__name__}") from None
        metadata, body = _split_frontmatter(text)
        name = metadata.get("name") or skill_file.parent.name
        description = metadata.get("description", "")
        if not name.strip():
            raise ConfigurationError(
                f"could not determine skill name from {raw!r}; add name frontmatter"
            )
        if not body.strip():
            raise ConfigurationError(f"skill has no instructions: {raw!r}")
        return cls(name=name, description=description, instructions=body)


def _split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        return {}, text
    metadata: dict[str, str] = {}
    for line in lines[1:end]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, value = stripped.partition(":")
        if not separator:
            continue
        normalized = key.strip().lower()
        if normalized in {"name", "description"}:
            metadata[normalized] = _unquote(value.strip())
    return metadata, "\n".join(lines[end + 1 :])


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


__all__ = ["Skill"]
