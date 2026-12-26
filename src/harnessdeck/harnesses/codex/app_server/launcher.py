"""Build the ``codex app-server`` command line and isolated process environment."""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ....core.errors.system.configuration_error import ConfigurationError
from ..config import CodexConfig
from ..support.constants import CODEX_LISTEN_TARGET


@dataclass(frozen=True, slots=True)
class CodexLaunchSpec:
    """Command, working directory, and environment for one app-server process."""

    command: tuple[str, ...]
    cwd: str
    env: Mapping[str, str]


def resolve_codex_bin(codex_bin: str) -> str:
    """Resolve a configured executable path or PATH lookup, including Windows shims."""

    expanded = Path(codex_bin).expanduser()
    has_separator = any(separator in codex_bin for separator in ("/", "\\"))
    if expanded.is_absolute() or has_separator or expanded.parent != Path("."):
        if not expanded.exists():
            raise ConfigurationError(f"codex executable not found: {codex_bin!r}")
        return str(expanded)
    found = shutil.which(codex_bin)
    if found is None:
        raise ConfigurationError(f"codex executable not found on PATH: {codex_bin!r}")
    return found


def build_command(config: CodexConfig) -> list[str]:
    """Return the argv used to start the Codex app-server over stdio."""

    return [resolve_codex_bin(config.codex_bin), "app-server", "--listen", CODEX_LISTEN_TARGET]


def build_env(
    config: CodexConfig, context_env: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Inherit parent env, then config env, context env, and explicit CODEX_HOME."""

    env = dict(os.environ)
    if config.env:
        env.update(config.env)
    if context_env:
        env.update(context_env)
    if config.codex_home is not None:
        env["CODEX_HOME"] = config.codex_home
    return env


def build_launch(
    config: CodexConfig,
    *,
    cwd: str,
    context_env: Mapping[str, str] | None = None,
) -> CodexLaunchSpec:
    """Build everything needed to spawn one app-server process."""

    return CodexLaunchSpec(
        command=tuple(build_command(config)),
        cwd=cwd,
        env=build_env(config, context_env),
    )


__all__ = ["CodexLaunchSpec", "build_command", "build_env", "build_launch", "resolve_codex_bin"]
