"""DeepSeek checkpoint identity validation and safe metadata."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.checkpoint import Checkpoint


def validate_checkpoint_identity(
    checkpoint: Checkpoint,
    *,
    dsh_home: str,
    profile: str,
) -> None:
    """Reject resuming a checkpoint against a different DSH home/profile."""

    data = checkpoint.data
    saved_home = data.get("dsh_home")
    if isinstance(saved_home, str) and saved_home and saved_home != dsh_home:
        raise ConfigurationError(
            "deepseek checkpoint belongs to a different dsh_home; "
            "use the saved home or start a new cycle"
        )
    saved_profile = data.get("profile")
    if isinstance(saved_profile, str) and saved_profile and saved_profile != profile:
        raise ConfigurationError(
            "deepseek checkpoint belongs to a different profile; "
            "use the saved profile or start a new cycle"
        )


def checkpoint_data(
    *,
    dsh_home: str,
    profile: str,
    provider: str,
    model: str,
    reasoning_effort: str | None,
    max_tokens: int | None,
    cwd: str,
) -> dict[str, Any]:
    """Return JSON-safe checkpoint metadata (never env or credentials)."""

    data: dict[str, Any] = {
        "dsh_home": dsh_home,
        "profile": profile,
        "provider": provider,
        "model": model,
        "cwd": cwd,
    }
    if reasoning_effort is not None:
        data["reasoning_effort"] = reasoning_effort
    if max_tokens is not None:
        data["max_tokens"] = max_tokens
    return data


def checkpoint_values(checkpoint: Checkpoint | None) -> Mapping[str, Any]:
    return checkpoint.data if checkpoint is not None else {}


__all__ = ["checkpoint_data", "checkpoint_values", "validate_checkpoint_identity"]
