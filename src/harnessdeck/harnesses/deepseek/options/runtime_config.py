"""Build DeepSeek SDK config values and resolve isolated environment state."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.harness.harness_context import HarnessContext
from ..config import DeepSeekConfig
from ..support.constants import DEFAULT_MODEL, DEFAULT_PROVIDER


def merged_env(config: DeepSeekConfig, context: HarnessContext) -> dict[str, str]:
    env = dict(config.env or {})
    env.update(context.env or {})
    return env


def resolve_dsh_home(config: DeepSeekConfig, context: HarnessContext) -> str:
    """Resolve the required explicit DSH home (config, context/config env, parent)."""

    raw = config.dsh_home
    if raw is None:
        env = merged_env(config, context)
        raw = env.get("DSH_HOME") or os.environ.get("DSH_HOME")
    if raw is None or not raw.strip():
        raise ConfigurationError(
            "deepseek adapter requires an explicit dsh_home or non-empty DSH_HOME; "
            "the SDK never uses ~/.dsh implicitly"
        )
    path = Path(raw).expanduser().resolve()
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ConfigurationError(
            f"invalid deepseek dsh_home {raw!r}: {type(exc).__name__}"
        ) from None
    return str(path)


def runtime_kwargs(
    config: DeepSeekConfig,
    context: HarnessContext,
    *,
    cwd: str,
    dsh_home: str,
    provider: str,
    model: str,
    reasoning_effort: str | None,
    max_tokens: int | None,
    patches: Sequence[str],
) -> dict[str, Any]:
    runtime_cwd = config.runtime_cwd or cwd
    kwargs: dict[str, Any] = {
        "dsh_home": dsh_home,
        "cwd": cwd,
        "runtime_cwd": runtime_cwd,
        "profile": config.profile,
        "patches": tuple(patches),
        "env": merged_env(config, context),
        "provider": provider,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "max_tokens": max_tokens,
        "initialize_timeout_seconds": config.initialize_timeout_s,
        "request_timeout_seconds": config.request_timeout_s,
        "shutdown_timeout_seconds": config.shutdown_timeout_s,
        "approval_requests": config.approval_requests,
    }
    if config.dsh_bin is not None:
        kwargs["dsh_bin"] = config.dsh_bin
    if config.base_url is not None:
        kwargs["base_url"] = config.base_url
    if config.api_key is not None:
        kwargs["api_key"] = config.api_key
    return kwargs


def effective_route(
    config: DeepSeekConfig,
    *,
    checkpoint_data: Mapping[str, Any] | None = None,
) -> tuple[str, str, str | None, int | None]:
    """Resolve provider/model/effort/max_tokens with config precedence."""

    data = checkpoint_data or {}

    def pick(value: Any, key: str, default: Any = None) -> Any:
        if value is not None:
            return value
        saved = data.get(key)
        return saved if saved is not None else default

    provider = str(pick(config.provider, "provider", DEFAULT_PROVIDER))
    model = str(pick(config.model, "model", DEFAULT_MODEL))
    effort_raw = pick(config.reasoning_effort, "reasoning_effort")
    effort = str(effort_raw) if effort_raw is not None else None
    tokens_raw = pick(config.max_tokens, "max_tokens")
    max_tokens = int(tokens_raw) if isinstance(tokens_raw, int) else None
    return provider, model, effort, max_tokens


__all__ = [
    "effective_route",
    "merged_env",
    "resolve_dsh_home",
    "runtime_kwargs",
]
