"""Generate per-cycle DeepSeek Cordis patches for portable MCP servers."""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.mcp.mcp_server_spec import McpServerSpec
from ..support.constants import MCP_MANAGER_ROW_ID

_SERVER_NAME = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def merge_mcp_specs(
    config_specs: Sequence[McpServerSpec], context_specs: Sequence[McpServerSpec]
) -> tuple[McpServerSpec, ...]:
    """Combine config and context MCP specs, rejecting duplicate names."""

    merged: list[McpServerSpec] = []
    seen: set[str] = set()
    for spec in [*config_specs, *context_specs]:
        key = spec.name.strip().lower()
        if key in seen:
            raise ConfigurationError(f"duplicate MCP server name: {spec.name!r}")
        seen.add(key)
        merged.append(spec)
    return tuple(merged)


def mcp_server_entry(spec: McpServerSpec) -> dict[str, Any]:
    name = spec.name.strip()
    if _SERVER_NAME.match(name) is None:
        raise ConfigurationError(
            f"deepseek MCP server name {name!r} must match [A-Za-z0-9_-] and be at most 32 chars"
        )
    if spec.transport.value == "stdio":
        entry: dict[str, Any] = {
            "transport": "stdio",
            "command": spec.command[0],
            "args": list(spec.command[1:]),
        }
        if spec.env:
            entry["env"] = dict(spec.env)
        if spec.cwd:
            entry["cwd"] = spec.cwd
    else:
        if not spec.url:
            raise ConfigurationError(f"MCP server {spec.name!r} requires a url")
        entry = {"transport": "streamable-http", "url": spec.url}
        if spec.headers:
            entry["headers"] = dict(spec.headers)
    if spec.timeout_s is not None:
        timeout_ms = max(1, int(spec.timeout_s * 1000))
        entry["startupTimeoutMs"] = timeout_ms
        entry["toolCallTimeoutMs"] = timeout_ms
    return entry


def build_mcp_patch_text(specs: Sequence[McpServerSpec]) -> str:
    servers = {spec.name.strip(): mcp_server_entry(spec) for spec in specs}
    patch = [
        {
            "id": MCP_MANAGER_ROW_ID,
            "config": {"servers": servers},
        }
    ]
    return json.dumps(patch, ensure_ascii=False, indent=2) + "\n"


class McpPatchWorkspace:
    """Own one temporary patch directory per harness cycle."""

    def __init__(self) -> None:
        self._tempdir: tempfile.TemporaryDirectory[str] | None = None
        self.path: Path | None = None

    def prepare(self, specs: Sequence[McpServerSpec]) -> Path | None:
        if not specs:
            return None
        self._tempdir = tempfile.TemporaryDirectory(prefix="harnessdeck-dsh-")
        directory = Path(self._tempdir.name)
        path = directory / "harnessdeck-mcp.patch.yml"
        path.write_text(build_mcp_patch_text(specs), encoding="utf-8")
        self.path = path
        return path

    def cleanup(self) -> None:
        if self._tempdir is not None:
            self._tempdir.cleanup()
        self._tempdir = None
        self.path = None


def resolve_patches(
    workspace: McpPatchWorkspace,
    *,
    profile: str,
    user_patches: Sequence[str],
    specs: Sequence[McpServerSpec],
) -> tuple[str, ...]:
    """Return user patch paths plus a generated MCP patch when needed."""

    patches = [str(Path(path).expanduser().resolve()) for path in user_patches]
    if specs:
        if profile == "sdk-minimal":
            raise ConfigurationError(
                "deepseek profile 'sdk-minimal' has no mcp-manager row; use profile='sdk' "
                "or configure MCP servers through a profile patch"
            )
        generated = workspace.prepare(specs)
        if generated is not None:
            patches.append(str(generated))
    return tuple(patches)


def patch_summary(specs: Sequence[McpServerSpec]) -> Mapping[str, Any]:
    return {spec.name.strip(): mcp_server_entry(spec) for spec in specs}


__all__ = [
    "McpPatchWorkspace",
    "build_mcp_patch_text",
    "mcp_server_entry",
    "merge_mcp_specs",
    "patch_summary",
    "resolve_patches",
]
