"""Build ACP initialize, client capability, and session setup parameters."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ..support.constants import ADAPTER_VERSION, CLIENT_NAME, CLIENT_TITLE, PROTOCOL_VERSION


def build_client_capabilities(*, user_inputs: bool) -> dict[str, Any]:
    """Return client capabilities advertised during initialize."""

    capabilities: dict[str, Any] = {
        "fs": {"readTextFile": True, "writeTextFile": True},
    }
    if user_inputs:
        capabilities["elicitation"] = {"form": {}}
    return capabilities


def build_initialize_params(*, user_inputs: bool) -> dict[str, Any]:
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "clientCapabilities": build_client_capabilities(user_inputs=user_inputs),
        "clientInfo": {
            "name": CLIENT_NAME,
            "title": CLIENT_TITLE,
            "version": ADAPTER_VERSION,
        },
    }


def resolve_system_prompt(
    instructions: str,
    *,
    configured_mode: str | None,
    agent_capabilities: Mapping[str, Any],
) -> tuple[dict[str, Any] | None, str]:
    """Return (systemPrompt param or None, instructions to prepend to prompts)."""

    text = instructions.strip()
    if not text:
        return None, ""
    session_caps = agent_capabilities.get("sessionCapabilities")
    caps = session_caps if isinstance(session_caps, Mapping) else {}
    system_caps = caps.get("systemPrompt")
    supports_system_prompt = isinstance(system_caps, Mapping)
    mode = configured_mode or "append"
    if supports_system_prompt:
        if mode == "override":
            mode_caps = system_caps.get("mode") if isinstance(system_caps, Mapping) else None
            override_ok = isinstance(mode_caps, Mapping) and "override" in mode_caps
            if not override_ok:
                raise ConfigurationError(
                    "ACP agent does not advertise sessionCapabilities.systemPrompt override mode"
                )
        return {"mode": mode, "content": [{"type": "text", "text": text}]}, ""
    if configured_mode is not None:
        raise ConfigurationError(
            "ACP agent does not advertise sessionCapabilities.systemPrompt; "
            "remove system_prompt_mode or let the adapter prepend instructions to prompts"
        )
    return None, text


def build_session_setup_params(
    *,
    cwd: str,
    mcp_servers: Sequence[Mapping[str, Any]],
    additional_directories: Sequence[str] = (),
    system_prompt: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "cwd": cwd,
        "mcpServers": [dict(server) for server in mcp_servers],
    }
    if additional_directories:
        params["additionalDirectories"] = list(additional_directories)
    if system_prompt is not None:
        params["systemPrompt"] = dict(system_prompt)
    return params


def validate_additional_directories(
    directories: Sequence[str], *, agent_capabilities: Mapping[str, Any]
) -> tuple[str, ...]:
    if not directories:
        return ()
    session_caps = agent_capabilities.get("sessionCapabilities")
    caps = session_caps if isinstance(session_caps, Mapping) else {}
    if not isinstance(caps.get("additionalDirectories"), Mapping):
        raise ConfigurationError(
            "ACP agent does not advertise sessionCapabilities.additionalDirectories"
        )
    return tuple(directories)


__all__ = [
    "build_client_capabilities",
    "build_initialize_params",
    "build_session_setup_params",
    "resolve_system_prompt",
    "validate_additional_directories",
]
