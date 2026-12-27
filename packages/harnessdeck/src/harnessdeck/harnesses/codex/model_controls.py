"""Codex model/effort discovery, selection, and checkpoint metadata."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ...core.errors.system.configuration_error import ConfigurationError
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from .app_server.rpc import CodexRpcError
from .streaming.error_classifier import classify_codex_error
from .support.constants import DEFAULT_MODEL_LIST_PAGE_SIZE
from .support.serialization import json_safe

if TYPE_CHECKING:
    from .connection import CodexConnection


class CodexModelController:
    """Discover models through ``model/list`` and apply per-turn selection."""

    def __init__(self, connection: CodexConnection) -> None:
        self._connection = connection

    async def list_models(self) -> tuple[ModelOption, ...]:
        connection = self._connection
        if connection.cached_models is not None:
            return connection.cached_models
        await connection.ensure_ready(connection.current_context)
        rpc = connection.require_rpc()
        params: dict[str, Any] = {
            "limit": DEFAULT_MODEL_LIST_PAGE_SIZE,
            "includeHidden": False,
        }
        if connection.config.model_provider:
            params["modelProvider"] = connection.config.model_provider
        entries: list[Mapping[str, Any]] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()
        while True:
            request_params = dict(params)
            if cursor is not None:
                request_params["cursor"] = cursor
            try:
                result = await rpc.request("model/list", request_params)
            except CodexRpcError as exc:
                if _is_provider_not_configured(exc):
                    raise ConfigurationError(
                        f"codex model provider is not configured: {connection.config.model_provider!r}"
                    ) from None
                raise classify_codex_error(exc) from None
            if not isinstance(result, Mapping):
                break
            data = result.get("data")
            if isinstance(data, list):
                entries.extend(item for item in data if isinstance(item, Mapping))
            next_cursor = result.get("nextCursor")
            if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        options: list[ModelOption] = []
        default_model: str | None = None
        seen_ids: set[str] = set()
        for entry in entries:
            option = _option_from_entry(entry)
            if option is None or option.id in seen_ids:
                continue
            seen_ids.add(option.id)
            options.append(option)
            if entry.get("isDefault") is True and default_model is None:
                default_model = option.id
        connection.cached_models = tuple(options)
        connection.default_model = default_model
        return connection.cached_models

    async def apply_model(self, selection: ModelSelection) -> None:
        connection = self._connection
        options = await self.list_models()
        by_id = {option.id: option for option in options}
        current = connection.model or connection.thread_model or connection.default_model
        target = selection.model or current
        if target is None or target not in by_id:
            if selection.model is not None:
                raise ConfigurationError(f"unknown codex model {selection.model!r}")
            raise ConfigurationError(
                "cannot select a codex effort without a known model; set a model first"
            )
        option = by_id[target]
        effective_effort = (
            selection.effort if selection.effort is not None else connection.effort
        )
        if effective_effort is not None and effective_effort not in option.efforts:
            raise ConfigurationError(
                f"unknown effort {effective_effort!r} for codex model {target!r}; "
                f"supported efforts: {', '.join(option.efforts) or 'none'}"
            )
        connection.model = target
        connection.effort = effective_effort

    def checkpoint_data(self) -> Mapping[str, Any]:
        connection = self._connection
        config = connection.config
        data: dict[str, Any] = {
            "sandbox": config.sandbox,
            "approval_policy": json_safe(config.approval_policy),
        }
        if connection.model:
            data["model"] = connection.model
        if connection.effort is not None:
            data["effort"] = connection.effort
        if config.model_provider:
            data["model_provider"] = config.model_provider
        if connection.cwd:
            data["cwd"] = connection.cwd
        if connection.forked_from:
            data["forked_from"] = connection.forked_from
        return data


def _option_from_entry(entry: Mapping[str, Any]) -> ModelOption | None:
    model_id = entry.get("id") or entry.get("model")
    if not isinstance(model_id, str) or not model_id.strip():
        return None
    display_name = entry.get("displayName")
    efforts: list[str] = []
    raw_efforts = entry.get("supportedReasoningEfforts")
    if isinstance(raw_efforts, list):
        for item in raw_efforts:
            if not isinstance(item, Mapping):
                continue
            effort = item.get("reasoningEffort")
            if isinstance(effort, str) and effort and effort not in efforts:
                efforts.append(effort)
    return ModelOption(
        id=model_id,
        display_name=display_name if isinstance(display_name, str) else None,
        efforts=tuple(efforts),
    )


def _is_provider_not_configured(exc: CodexRpcError) -> bool:
    data = exc.data if isinstance(exc.data, Mapping) else {}
    marker = str(data.get("type") or "").lower().replace("_", "")
    return marker == "modelprovidernotconfigured"


__all__ = ["CodexModelController"]
