"""Claude model/effort selection and checkpoint metadata helpers."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from ...core.errors.system.configuration_error import ConfigurationError
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from .config.fields.scalars import EFFORT_LEVELS
from .streaming.error_classifier import classify_claude_exception

if TYPE_CHECKING:
    from .connection import ClaudeConnection


class ClaudeModelController:
    """Apply model/effort changes to a ClaudeConnection."""

    def __init__(self, connection: ClaudeConnection) -> None:
        self._connection = connection

    def list_models(self) -> tuple[ModelOption, ...]:
        return self._connection._config.models

    async def apply_model(self, selection: ModelSelection) -> None:
        connection = self._connection
        options = {option.id: option for option in connection._config.models}
        target = selection.model or connection.model
        if target is None or target not in options:
            raise ConfigurationError(f"unknown claude model {target!r}")
        option = options[target]
        new_effort = connection.effort
        if selection.effort is not None:
            if selection.effort not in EFFORT_LEVELS or selection.effort not in option.efforts:
                raise ConfigurationError(
                    f"unknown effort {selection.effort!r} for claude model {target!r}; "
                    f"configured efforts: {', '.join(option.efforts) or 'none'}"
                )
            new_effort = selection.effort
        model_changed = target != connection.model
        effort_changed = new_effort != connection.effort
        if not model_changed and not effort_changed:
            return
        if effort_changed:
            connection.model = target
            connection.effort = new_effort
            client = connection.client
            connection.client = None
            if client is not None:
                with suppress(Exception):
                    await client.disconnect()
            connection._pending_resume = connection.session_id
            return
        client = connection.client
        if client is not None:
            try:
                await client.set_model(target)
            except Exception as exc:
                raise classify_claude_exception(exc, connection.sdk or {}) from None
        connection.model = target

    def checkpoint_data(self) -> Mapping[str, Any]:
        connection = self._connection
        data: dict[str, Any] = {}
        if connection.model:
            data["model"] = connection.model
        if connection.effort is not None:
            data["effort"] = connection.effort
        return data


__all__ = ["ClaudeModelController"]
