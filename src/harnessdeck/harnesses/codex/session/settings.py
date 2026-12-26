"""Restore model/effort selections carried by a Codex checkpoint."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..config import CodexConfig


def restore_checkpoint_settings(
    config: CodexConfig,
    checkpoint_data: Mapping[str, Any] | None,
    *,
    model: str | None,
    effort: str | None,
) -> tuple[str | None, str | None]:
    """Return model/effort with checkpoint values applied where config is silent."""

    if not checkpoint_data:
        return model, effort
    resolved_model = model
    if resolved_model is None:
        saved_model = checkpoint_data.get("model")
        if isinstance(saved_model, str) and saved_model.strip():
            resolved_model = saved_model.strip()
    resolved_effort = effort
    if resolved_effort is None:
        saved_effort = checkpoint_data.get("effort")
        if isinstance(saved_effort, str) and saved_effort.strip():
            resolved_effort = saved_effort.strip()
    return resolved_model, resolved_effort


__all__ = ["restore_checkpoint_settings"]
