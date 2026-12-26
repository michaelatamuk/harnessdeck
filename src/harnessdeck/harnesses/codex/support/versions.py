"""Codex CLI version parsing and compatibility checks."""

from __future__ import annotations

import re

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from .constants import MIN_CODEX_VERSION

_VERSION_PATTERN = re.compile(r"^\S+/(\d+)\.(\d+)\.(\d+)")


def parse_version(text: str) -> tuple[int, int, int] | None:
    """Parse ``name/major.minor.patch`` from the app-server user agent."""

    match = _VERSION_PATTERN.match(text.strip())
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def format_version(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


def check_minimum_version(user_agent: str, minimum: str = MIN_CODEX_VERSION) -> str | None:
    """Return the advertised Codex version or raise when it is too old.

    An unrecognized ``userAgent`` is accepted without a version claim because the
    handshake shape is still validated by the server itself.
    """

    version = parse_version(user_agent)
    if version is None:
        return None
    required = parse_version(f"codex/{minimum}")
    if required is not None and version < required:
        raise HarnessTurnError(
            f"codex CLI {format_version(version)} is older than the supported minimum {minimum}",
            code="codex_version_unsupported",
            category="startup",
        )
    return format_version(version)


__all__ = ["check_minimum_version", "format_version", "parse_version"]
