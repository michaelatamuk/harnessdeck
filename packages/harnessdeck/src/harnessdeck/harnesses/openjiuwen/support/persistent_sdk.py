"""Lazy loader for openJiuwen PersistentAgent APIs (optional dependency)."""

from __future__ import annotations

from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError
from .sdk import load_openjiuwen_sdk

_PERSISTENT_SDK: dict[str, Any] | None = None


def load_openjiuwen_persistent_sdk() -> dict[str, Any]:
    """Load PersistentAgent names on top of the base openJiuwen SDK."""

    global _PERSISTENT_SDK
    if _PERSISTENT_SDK is not None:
        return _PERSISTENT_SDK
    sdk = dict(load_openjiuwen_sdk())
    try:
        from openjiuwen.core.session.checkpointer import NoopCheckpointer
        from openjiuwen.harness.persistent_agent import (
            ExecutionContext,
            PersistentAgentSpec,
            PersistentBuildContext,
            PersistentPorts,
            abort_persistent_request,
            execute_persistent_request,
            resume_persistent_request,
        )
        from openjiuwen.harness.schema.deep_agent_spec import (
            BuiltinToolSpec,
            ModelClientConfig,
            ModelSpec,
            RailSpec,
            WorkspaceSpec,
            register_tool_provider,
        )
        from openjiuwen.harness.schema.deep_agent_spec import (
            ModelRequestConfig as DeepModelRequestConfig,
        )
    except ImportError:
        raise HarnessTurnError(
            "this openjiuwen version does not expose PersistentAgent; upgrade the "
            "openjiuwen package for the openjiuwen-persistent harness",
            code="openjiuwen_persistent_unavailable",
            category="configuration",
        ) from None
    sdk.update(
        {
            "NoopCheckpointer": NoopCheckpointer,
            "ExecutionContext": ExecutionContext,
            "PersistentAgentSpec": PersistentAgentSpec,
            "PersistentBuildContext": PersistentBuildContext,
            "PersistentPorts": PersistentPorts,
            "abort_persistent_request": abort_persistent_request,
            "execute_persistent_request": execute_persistent_request,
            "resume_persistent_request": resume_persistent_request,
            "ModelClientConfig": ModelClientConfig,
            "DeepModelRequestConfig": DeepModelRequestConfig,
            "ModelSpec": ModelSpec,
            "BuiltinToolSpec": BuiltinToolSpec,
            "RailSpec": RailSpec,
            "WorkspaceSpec": WorkspaceSpec,
            "register_tool_provider": register_tool_provider,
        }
    )
    _PERSISTENT_SDK = sdk
    return sdk


def unregister_openjiuwen_tool_provider(name: str) -> None:
    """Remove a PersistentAgent tool provider registered by this adapter."""
    try:
        from openjiuwen.harness.schema.deep_agent_spec import _TOOL_PROVIDER_REGISTRY
    except ImportError:
        return
    _TOOL_PROVIDER_REGISTRY.pop(name, None)


__all__ = ["load_openjiuwen_persistent_sdk", "unregister_openjiuwen_tool_provider"]
