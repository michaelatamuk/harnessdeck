"""Build the ACP agent argv and process environment."""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ....core.errors.system.configuration_error import ConfigurationError
from ..config import AcpConfig


@dataclass(frozen=True, slots=True)
class AcpLaunchSpec:
    """Command, working directory, and environment for one ACP agent process."""

    command: tuple[str, ...]
    cwd: str
    env: Mapping[str, str]


def resolve_acp_bin(acp_bin: str) -> str:
    """Resolve an executable path or PATH lookup, including Windows shims."""

    expanded = Path(acp_bin).expanduser()
    has_separator = any(separator in acp_bin for separator in ("/", "\\"))
    if expanded.is_absolute() or has_separator or expanded.parent != Path("."):
        if not expanded.exists():
            raise ConfigurationError(f"acp executable not found: {acp_bin!r}")
        return str(expanded)
    found = shutil.which(acp_bin)
    if found is None:
        raise ConfigurationError(f"acp executable not found on PATH: {acp_bin!r}")
    return found


def build_command(config: AcpConfig) -> tuple[str, ...]:
    """Return the argv used to start one ACP agent process."""

    if config.acp_command:
        return config.acp_command
    if config.acp_bin is None:
        raise ConfigurationError("acp adapter requires acp_bin or acp_command")
    return (resolve_acp_bin(config.acp_bin), *config.acp_args)


def build_env(
    config: AcpConfig, context_env: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Inherit parent env, then config env, then context env (context wins)."""

    env = dict(os.environ)
    if config.env:
        env.update(config.env)
    if context_env:
        env.update(context_env)
    return env


def build_launch(
    config: AcpConfig,
    *,
    cwd: str,
    context_env: Mapping[str, str] | None = None,
) -> AcpLaunchSpec:
    """Build everything needed to spawn one ACP agent process."""

    return AcpLaunchSpec(
        command=build_command(config),
        cwd=cwd,
        env=build_env(config, context_env),
    )


__all__ = ["AcpLaunchSpec", "build_command", "build_env", "build_launch", "resolve_acp_bin"]
