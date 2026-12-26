"""Claude model/effort discovery, selection, and checkpoint metadata helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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
    """Discover models from Claude and apply model/effort changes."""

    def __init__(self, connection: ClaudeConnection) -> None:
        self._connection = connection
        self._discovered: tuple[ModelOption, ...] | None = None
        self._default_model: str | None = None

    def reset_discovery(self) -> None:
        self._discovered = None
        self._default_model = None

    async def list_models(self) -> tuple[ModelOption, ...]:
        connection = self._connection
        if self._discovered is not None:
            return self._discovered
        info: Any = None
        client = connection.client
        if client is not None:
            getter = getattr(client, "get_server_info", None)
            if callable(getter):
                with suppress(Exception):
                    info = await getter()
        discovered, default_id = _options_from_server_info(info)
        if not discovered:
            self._discovered = connection._config.models
            self._default_model = (
                self._discovered[0].id if self._discovered else None
            )
            return self._discovered
        self._discovered = discovered
        self._default_model = default_id
        return discovered

    async def apply_model(self, selection: ModelSelection) -> None:
        connection = self._connection
        models = await self.list_models()
        options = {option.id: option for option in models}
        target = selection.model or connection.model or self._default_model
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


def _options_from_server_info(
    info: Any,
) -> tuple[tuple[ModelOption, ...], str | None]:
    if not isinstance(info, Mapping):
        return (), None
    entries = info.get("models")
    if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)):
        return (), None
    mappings = [entry for entry in entries if isinstance(entry, Mapping)]
    options: list[ModelOption] = []
    seen: set[str] = set()
    default_id: str | None = None
    for entry in mappings:
        if entry.get("value") == "default":
            resolved = entry.get("resolvedModel")
            if isinstance(resolved, str) and any(
                other.get("value") != "default"
                and other.get("resolvedModel") == resolved
                for other in mappings
            ):
                if default_id is None:
                    default_id = resolved
                continue
        model_id = entry.get("resolvedModel") or entry.get("value")
        if not isinstance(model_id, str) or not model_id.strip():
            continue
        model_id = model_id.strip()
        if entry.get("value") == "default" and default_id is None:
            default_id = model_id
        if model_id in seen:
            continue
        seen.add(model_id)
        display = entry.get("displayName")
        display_name = display.strip() if isinstance(display, str) and display.strip() else model_id
        efforts: list[str] = []
        raw_efforts = entry.get("supportedEffortLevels")
        if isinstance(raw_efforts, Sequence) and not isinstance(raw_efforts, (str, bytes)):
            for effort in raw_efforts:
                if isinstance(effort, str) and effort.strip() and effort.strip() not in efforts:
                    efforts.append(effort.strip())
        options.append(
            ModelOption(id=model_id, display_name=display_name, efforts=tuple(efforts))
        )
    if default_id is None and options:
        default_id = options[0].id
    return tuple(options), default_id


__all__ = ["ClaudeModelController"]
