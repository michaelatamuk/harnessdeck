"""Model, thinking, budget, and skills field parsers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from .....core.errors.system.configuration_error import ConfigurationError
from .....core.models.model.model_option import ModelOption
from .collections import string_sequence


def models(value: Any, current_model: str | None) -> tuple[ModelOption, ...]:
    if value is None:
        return (ModelOption(id=current_model, display_name=current_model),) if current_model else ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence) or not value:
        raise ConfigurationError("models must be a non-empty sequence of model ids or mappings")
    options: list[ModelOption] = []
    seen: set[str] = set()
    for entry in value:
        if isinstance(entry, str) and entry.strip():
            model_id = entry.strip()
            display_name = model_id
        elif isinstance(entry, Mapping):
            unknown = sorted(set(entry) - {"id", "display_name", "efforts"})
            if unknown:
                raise ConfigurationError(
                    f"unknown model option keys: {', '.join(str(key) for key in unknown)}"
                )
            raw_id = entry.get("id")
            if not isinstance(raw_id, str) or not raw_id.strip():
                raise ConfigurationError("model option id must be a non-empty string")
            model_id = raw_id.strip()
            raw_display = entry.get("display_name")
            if raw_display is not None and not isinstance(raw_display, str):
                raise ConfigurationError("model option display_name must be a string")
            display_name = (
                raw_display.strip()
                if isinstance(raw_display, str) and raw_display.strip()
                else model_id
            )
            efforts = _model_efforts(entry.get("efforts"))
        else:
            raise ConfigurationError(
                "each model option must be a model id or mapping with id/display_name/efforts"
            )
        if isinstance(entry, str):
            efforts = ()
        if model_id in seen:
            raise ConfigurationError(f"duplicate model option: {model_id!r}")
        seen.add(model_id)
        options.append(ModelOption(id=model_id, display_name=display_name, efforts=efforts))
    if current_model is not None and current_model not in seen:
        raise ConfigurationError(f"models must include the configured model {current_model!r}")
    return tuple(options)


def _model_efforts(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ConfigurationError("model efforts must be a sequence of effort names")
    efforts: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ConfigurationError("model efforts entries must be non-empty strings")
        effort = item.strip()
        if effort not in efforts:
            efforts.append(effort)
    return tuple(efforts)


def thinking(value: Any) -> Mapping[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ConfigurationError("thinking must be a mapping")
    kind = value.get("type")
    if kind not in {"adaptive", "enabled", "disabled"}:
        raise ConfigurationError("thinking.type must be adaptive, enabled, or disabled")
    unknown = sorted(set(value) - {"type", "budget_tokens", "display"})
    if unknown:
        raise ConfigurationError(f"unknown thinking keys: {', '.join(str(key) for key in unknown)}")
    result: dict[str, Any] = {"type": kind}
    if kind == "enabled":
        budget = value.get("budget_tokens")
        if isinstance(budget, bool) or not isinstance(budget, int) or budget <= 0:
            raise ConfigurationError("thinking.budget_tokens must be a positive integer")
        result["budget_tokens"] = budget
    elif value.get("budget_tokens") is not None:
        raise ConfigurationError("thinking.budget_tokens is only valid for thinking.type=enabled")
    display = value.get("display")
    if display is not None:
        if display not in {"summarized", "omitted"}:
            raise ConfigurationError("thinking.display must be summarized or omitted")
        result["display"] = display
    return MappingProxyType(result)


def task_budget(value: Any) -> Mapping[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ConfigurationError("task_budget must be a mapping with total")
    unknown = sorted(set(value) - {"total"})
    if unknown:
        raise ConfigurationError(f"unknown task_budget keys: {', '.join(str(key) for key in unknown)}")
    total = value.get("total")
    if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
        raise ConfigurationError("task_budget.total must be a positive integer")
    return MappingProxyType({"total": total})


def skills(value: Any) -> tuple[str, ...] | str | None:
    if value is None:
        return None
    if isinstance(value, str):
        if value.strip() == "all":
            return "all"
        raise ConfigurationError("skills must be 'all' or a sequence of skill names")
    return string_sequence(value, "skills")


__all__ = ["models", "skills", "task_budget", "thinking"]
