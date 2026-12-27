"""Load local DeepSeek provider credentials from an OpenCode JSONC config.

Secrets are read at runtime from the user's existing config and placed into
process environment variables for the openJiuwen and DeepSeek harness adapters.
Values are never logged or included in reprs.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .domain import ValidationError


@dataclass(frozen=True, slots=True)
class OpenCodeProvider:
    """One provider entry selected from an OpenCode config file."""

    provider: str
    model: str
    base_url: str
    api_key: str = field(repr=False)


def _strip_jsonc(text: str) -> str:
    out: list[str] = []
    in_string = False
    escaped = False
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if in_string:
            out.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
            continue
        if char == '"':
            in_string = True
            out.append(char)
            index += 1
            continue
        if char == "/" and index + 1 < length and text[index + 1] == "/":
            index += 2
            while index < length and text[index] not in "\r\n":
                index += 1
            continue
        if char == "/" and index + 1 < length and text[index + 1] == "*":
            index += 2
            while index + 1 < length and not (text[index] == "*" and text[index + 1] == "/"):
                index += 1
            index += 2
            continue
        out.append(char)
        index += 1
    cleaned = "".join(out)
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)


def _provider_models(provider: Mapping[str, Any]) -> list[str]:
    models = provider.get("models")
    if not isinstance(models, Mapping):
        return []
    names: list[str] = []
    for key, value in models.items():
        if isinstance(value, Mapping):
            model_id = value.get("id")
            if isinstance(model_id, str) and model_id.strip():
                names.append(model_id.strip())
                continue
        if isinstance(key, str) and key.strip():
            names.append(key.strip())
    return names


def _pick_model(models: list[str]) -> str | None:
    for model in models:
        if "flash" in model.lower():
            return model
    return models[0] if models else None


def load_opencode_provider(
    path: str | Path,
    provider_name: str | None = None,
) -> OpenCodeProvider:
    """Select a DeepSeek provider from an OpenCode JSONC file."""

    raw_path = Path(path).expanduser()
    try:
        text = raw_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValidationError(
            f"could not read OpenCode config {str(raw_path)!r}: {type(exc).__name__}"
        ) from None
    try:
        data = json.loads(_strip_jsonc(text))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid OpenCode JSONC config: {exc.msg}") from None
    if not isinstance(data, Mapping):
        raise ValidationError("OpenCode config must be a JSON object")
    providers = data.get("provider")
    if not isinstance(providers, Mapping) or not providers:
        raise ValidationError("OpenCode config has no provider entries")

    selected_name: str | None = None
    selected: Mapping[str, Any] | None = None
    if provider_name is not None:
        candidate = providers.get(provider_name)
        if not isinstance(candidate, Mapping):
            raise ValidationError(f"OpenCode provider not found: {provider_name!r}")
        selected_name = provider_name
        selected = candidate
    else:
        for name, candidate in providers.items():
            if not isinstance(candidate, Mapping):
                continue
            options = candidate.get("options")
            base_url = options.get("baseURL") if isinstance(options, Mapping) else ""
            models = _provider_models(candidate)
            marker = " ".join(
                [str(name), str(base_url or ""), " ".join(models)]
            ).lower()
            if "deepseek" in marker:
                selected_name = str(name)
                selected = candidate
                break
    if selected is None or selected_name is None:
        raise ValidationError(
            "no DeepSeek provider found in OpenCode config; pass --opencode-provider"
        )
    options = selected.get("options")
    if not isinstance(options, Mapping):
        raise ValidationError(f"OpenCode provider {selected_name!r} has no options")
    api_key = options.get("apiKey")
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValidationError(f"OpenCode provider {selected_name!r} has no apiKey")
    base_url = options.get("baseURL")
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValidationError(f"OpenCode provider {selected_name!r} has no baseURL")
    model = _pick_model(_provider_models(selected))
    if model is None:
        raise ValidationError(f"OpenCode provider {selected_name!r} has no models")
    return OpenCodeProvider(
        provider=selected_name,
        model=model,
        base_url=base_url.strip(),
        api_key=api_key.strip(),
    )


def apply_provider_env(provider: OpenCodeProvider) -> None:
    """Populate openJiuwen and DeepSeek adapter env vars from a provider."""

    os.environ.setdefault("OPENJIUWEN_MODEL_NAME", provider.model)
    os.environ.setdefault("OPENJIUWEN_API_KEY", provider.api_key)
    os.environ.setdefault("OPENJIUWEN_API_BASE", provider.base_url)

    os.environ.setdefault("DEEPSEEK_API_KEY", provider.api_key)
    deepseek_base = provider.base_url.rstrip("/")
    if "api.deepseek.com" in deepseek_base and not deepseek_base.endswith("/anthropic"):
        deepseek_base = f"{deepseek_base}/anthropic"
    os.environ.setdefault("DEEPSEEK_BASE_URL", deepseek_base)

    if not os.getenv("DSH_HOME", "").strip():
        dsh_home = Path.home() / ".harnessdeck" / "dsh-home"
        dsh_home.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("DSH_HOME", str(dsh_home))


__all__ = ["OpenCodeProvider", "apply_provider_env", "load_opencode_provider"]
