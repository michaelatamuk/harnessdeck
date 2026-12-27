"""ACP checkpoint identity validation and safe metadata."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.checkpoint import Checkpoint
from ..support.constants import PROTOCOL_VERSION


def validate_checkpoint_identity(
    checkpoint: Checkpoint,
    *,
    cwd: str,
    agent_info: Mapping[str, Any] | None = None,
) -> None:
    """Reject resuming a checkpoint against an incompatible cwd or agent."""

    data = checkpoint.data
    saved_cwd = data.get("cwd")
    if isinstance(saved_cwd, str) and saved_cwd and saved_cwd != cwd:
        raise ConfigurationError(
            "ACP checkpoint belongs to a different cwd; "
            "resume from the saved workspace or start a new session"
        )
    saved_protocol = data.get("protocol_version")
    if saved_protocol is not None and saved_protocol != PROTOCOL_VERSION:
        raise ConfigurationError(
            "ACP checkpoint was created with an unsupported protocol_version"
        )
    saved_agent = data.get("agent_name")
    current_agent = agent_info.get("name") if isinstance(agent_info, Mapping) else None
    if (
        isinstance(saved_agent, str)
        and saved_agent
        and isinstance(current_agent, str)
        and current_agent
        and saved_agent != current_agent
    ):
        raise ConfigurationError(
            "ACP checkpoint belongs to a different agent; "
            "start a new session or use the saved agent command"
        )


def checkpoint_data(
    *,
    cwd: str,
    agent_info: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return JSON-safe checkpoint metadata (never env, MCP secrets, or tokens)."""

    data: dict[str, Any] = {
        "protocol_version": PROTOCOL_VERSION,
        "cwd": cwd,
    }
    if isinstance(agent_info, Mapping):
        for key, target in (("name", "agent_name"), ("title", "agent_title"), ("version", "agent_version")):
            value = agent_info.get(key)
            if isinstance(value, str) and value.strip():
                data[target] = value.strip()
    return data


__all__ = ["checkpoint_data", "validate_checkpoint_identity"]
