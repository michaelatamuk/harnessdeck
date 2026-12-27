"""Normalization and JSON helpers for per-task portable skills and MCP servers."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from harnessdeck import (
    ConfigurationError,
    McpServerSpec,
    McpTransport,
    Skill,
)

_SKILL_KEYS = frozenset({"name", "description", "instructions"})


def normalize_skills(value: Any) -> tuple[Skill, ...]:
    """Accept Skill objects, SKILL.md paths, or inline skill mappings."""

    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError("skills must be a list of paths, mappings, or Skill objects")
    skills: list[Skill] = []
    seen: set[str] = set()
    for entry in value:
        if isinstance(entry, Skill):
            skill = entry
        elif isinstance(entry, (str, Path)):
            try:
                skill = Skill.from_path(entry)
            except ConfigurationError as exc:
                raise ValueError(str(exc)) from None
        elif isinstance(entry, Mapping):
            unknown = sorted(set(entry) - _SKILL_KEYS)
            if unknown:
                raise ValueError(f"unknown skill fields: {', '.join(str(key) for key in unknown)}")
            name = entry.get("name", "")
            description = entry.get("description", "")
            instructions = entry.get("instructions", "")
            try:
                skill = Skill(
                    name=name if isinstance(name, str) else "",
                    description=description if isinstance(description, str) else "",
                    instructions=instructions if isinstance(instructions, str) else "",
                )
            except ValueError as exc:
                raise ValueError(f"invalid skill: {exc}") from None
        else:
            raise ValueError("each skill must be a path, mapping, or Skill")
        key = skill.name.casefold()
        if key in seen:
            raise ValueError(f"duplicate skill name: {skill.name!r}")
        seen.add(key)
        skills.append(skill)
    return tuple(skills)


def normalize_mcp_servers(value: Any) -> tuple[McpServerSpec, ...]:
    """Accept McpServerSpec objects or portable MCP server mappings."""

    if value is None:
        return ()
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Sequence):
        raise ValueError("mcp_servers must be a list of portable MCP server declarations")
    servers: list[McpServerSpec] = []
    seen: set[str] = set()
    for entry in value:
        try:
            spec = entry if isinstance(entry, McpServerSpec) else McpServerSpec.from_value(entry)
        except ConfigurationError as exc:
            raise ValueError(str(exc)) from None
        key = spec.name.casefold()
        if key in seen:
            raise ValueError(f"duplicate MCP server name: {spec.name!r}")
        seen.add(key)
        servers.append(spec)
    return tuple(servers)


def skill_to_dict(skill: Skill) -> dict[str, str]:
    return {
        "name": skill.name,
        "description": skill.description,
        "instructions": skill.instructions,
    }


def mcp_server_to_dict(spec: McpServerSpec) -> dict[str, Any]:
    data: dict[str, Any] = {"name": spec.name, "transport": spec.transport.value}
    if spec.transport is McpTransport.STDIO:
        data["command"] = list(spec.command)
    else:
        if spec.url is not None:
            data["url"] = spec.url
    if spec.env:
        data["env"] = dict(spec.env)
    if spec.cwd is not None:
        data["cwd"] = spec.cwd
    if spec.headers:
        data["headers"] = dict(spec.headers)
    if spec.timeout_s is not None:
        data["timeout_s"] = spec.timeout_s
    return data


def skills_to_dicts(skills: Sequence[Skill]) -> list[dict[str, str]]:
    return [skill_to_dict(skill) for skill in skills]


def mcp_servers_to_dicts(servers: Sequence[McpServerSpec]) -> list[dict[str, Any]]:
    return [mcp_server_to_dict(server) for server in servers]


def skills_to_json(skills: Sequence[Skill]) -> str:
    return json.dumps(skills_to_dicts(skills), sort_keys=True)


def mcp_servers_to_json(servers: Sequence[McpServerSpec]) -> str:
    return json.dumps(mcp_servers_to_dicts(servers), sort_keys=True)


def skills_from_json(raw: str) -> tuple[Skill, ...]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return ()
    return normalize_skills(value)


def mcp_servers_from_json(raw: str) -> tuple[McpServerSpec, ...]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return ()
    return normalize_mcp_servers(value)


__all__ = [
    "mcp_server_to_dict",
    "mcp_servers_from_json",
    "mcp_servers_to_dicts",
    "mcp_servers_to_json",
    "normalize_mcp_servers",
    "normalize_skills",
    "skill_to_dict",
    "skills_from_json",
    "skills_to_dicts",
    "skills_to_json",
]
