"""Lazy SDK loader and compatibility shim for deepseek-harness-sdk."""

from __future__ import annotations

from importlib import import_module, metadata
from typing import Any

from ....core.errors.system.configuration_error import ConfigurationError
from .constants import SUPPORTED_SDK_VERSION

_REQUIRED_ATTRIBUTES = (
    "DeepSeekHarness",
    "DeepSeekHarnessConfig",
    "HarnessClient",
    "HarnessConfig",
    "ApprovalRequestParams",
    "UserQuestionRequest",
    "UserQuestionAnswer",
    "UserQuestionAnswerItem",
)
_REQUIRED_ERROR_ATTRIBUTES = (
    "HarnessError",
    "TransportClosedError",
    "SdkProtocolError",
    "JsonRpcError",
)

_sdk_cache: dict[str, Any] | None = None


def load_deepseek_sdk() -> dict[str, Any]:
    """Import the pinned SDK lazily and expose its public symbols in one mapping."""

    global _sdk_cache
    if _sdk_cache is not None:
        return _sdk_cache
    try:
        version = metadata.version("deepseek-harness-sdk")
    except metadata.PackageNotFoundError:
        raise ConfigurationError(
            "deepseek-harness-sdk is not installed; install the optional extra "
            "with: python -m pip install -e '.[deepseek]'"
        ) from None
    if version != SUPPORTED_SDK_VERSION:
        raise ConfigurationError(
            f"deepseek-harness-sdk {SUPPORTED_SDK_VERSION} is required; found {version}. "
            "The DSH preview protocol is pinned; update the adapter compatibility shim first."
        )
    try:
        module = import_module("deepseek_harness")
        errors = import_module("deepseek_harness.errors")
    except ImportError as exc:
        raise ConfigurationError(f"could not import deepseek_harness: {exc}") from None
    missing = [name for name in _REQUIRED_ATTRIBUTES if not hasattr(module, name)]
    missing.extend(f"errors.{name}" for name in _REQUIRED_ERROR_ATTRIBUTES if not hasattr(errors, name))
    if missing:
        raise ConfigurationError(
            "deepseek-harness-sdk is missing expected public symbols: " + ", ".join(missing)
        )
    sdk: dict[str, Any] = {name: getattr(module, name) for name in _REQUIRED_ATTRIBUTES}
    sdk["version"] = version
    sdk["module"] = module
    for name in _REQUIRED_ERROR_ATTRIBUTES:
        sdk[name] = getattr(errors, name)
    _sdk_cache = sdk
    return sdk


def reset_sdk_cache() -> None:
    """Clear the cached SDK mapping (tests only)."""

    global _sdk_cache
    _sdk_cache = None


__all__ = ["load_deepseek_sdk", "reset_sdk_cache"]
