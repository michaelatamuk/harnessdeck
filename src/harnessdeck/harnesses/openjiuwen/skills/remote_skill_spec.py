"""Validated specification for downloading one remote GitHub skill tree."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class RemoteSkillSpec:
    """One openJiuwen ``register_remote_skills`` request."""

    repo_owner: str
    repo_name: str
    skills_dir: str
    tree_ref: str = "HEAD"
    directory: str = ""
    token: str | None = field(default=None, repr=False)


__all__ = ["RemoteSkillSpec"]
