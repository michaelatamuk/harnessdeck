"""Lazy loader for the optional openJiuwen SDK."""

from __future__ import annotations

from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError

_SDK: dict[str, Any] | None = None


def load_openjiuwen_sdk() -> dict[str, Any]:
    """Import openJiuwen lazily and cache the public names the adapter uses."""

    global _SDK
    if _SDK is not None:
        return _SDK
    try:
        from openjiuwen.core.foundation.llm import (
            Model,
            ModelRequestConfig,
            ToolMessage,
        )
        from openjiuwen.core.foundation.tool import LocalFunction, McpServerConfig, ToolCard
        from openjiuwen.core.runner import Runner
        from openjiuwen.core.runner.callback import AbortError
        from openjiuwen.core.session import InteractiveInput
        from openjiuwen.core.session.agent import create_agent_session
        from openjiuwen.core.session.checkpointer.checkpointer import (
            CheckpointerConfig,
            CheckpointerFactory,
        )
        from openjiuwen.core.single_agent import AgentCard, ReActAgent, ReActAgentConfig
        from openjiuwen.core.single_agent.interrupt import (
            InterruptKind,
            InterruptRequest,
            ToolInterruptException,
            interrupt_answer,
            is_approval_kind,
        )
        from openjiuwen.core.single_agent.interrupt.state import INTERRUPTION_KEY
        from openjiuwen.core.single_agent.rail.base import AgentRail, ToolCallInputs
        from openjiuwen.core.single_agent.skills import GitHubTree
        from openjiuwen.core.sys_operation import (
            LocalWorkConfig,
            OperationMode,
            SysOperationCard,
        )
    except ImportError:  # pragma: no cover - depends on optional package
        raise HarnessTurnError(
            "openjiuwen is required for the openjiuwen harness adapter; install it with "
            "`pip install 'harnessdeck[openjiuwen]'`",
            code="dependency_missing",
            category="configuration",
        ) from None
    try:
        from openjiuwen.core.session.stream.base import OutputSchema
    except ImportError:  # pragma: no cover - version-specific import path
        from openjiuwen.core.session.stream import OutputSchema

    _SDK = {
        "Runner": Runner,
        "AgentCard": AgentCard,
        "ReActAgent": ReActAgent,
        "ReActAgentConfig": ReActAgentConfig,
        "AgentRail": AgentRail,
        "ToolCallInputs": ToolCallInputs,
        "OutputSchema": OutputSchema,
        "McpServerConfig": McpServerConfig,
        "LocalFunction": LocalFunction,
        "ToolCard": ToolCard,
        "create_agent_session": create_agent_session,
        "CheckpointerConfig": CheckpointerConfig,
        "CheckpointerFactory": CheckpointerFactory,
        "Model": Model,
        "ModelRequestConfig": ModelRequestConfig,
        "ToolMessage": ToolMessage,
        "AbortError": AbortError,
        "InteractiveInput": InteractiveInput,
        "InterruptKind": InterruptKind,
        "InterruptRequest": InterruptRequest,
        "ToolInterruptException": ToolInterruptException,
        "interrupt_answer": interrupt_answer,
        "is_approval_kind": is_approval_kind,
        "INTERRUPTION_KEY": INTERRUPTION_KEY,
        "SysOperationCard": SysOperationCard,
        "OperationMode": OperationMode,
        "LocalWorkConfig": LocalWorkConfig,
        "GitHubTree": GitHubTree,
    }
    return _SDK


_DEEP_SDK: dict[str, Any] | None = None


def load_openjiuwen_deep_sdk() -> dict[str, Any]:
    """Load DeepAgent extensions on top of the base openJiuwen SDK."""

    global _DEEP_SDK
    if _DEEP_SDK is not None:
        return _DEEP_SDK
    sdk = dict(load_openjiuwen_sdk())
    try:
        from openjiuwen.harness.deep_agent import DeepAgent
        from openjiuwen.harness.factory import create_deep_agent
    except ImportError:
        raise HarnessTurnError(
            "this openjiuwen version does not expose DeepAgent; upgrade the "
            "openjiuwen package for the openjiuwen-deep harness",
            code="openjiuwen_deep_unavailable",
            category="configuration",
        ) from None
    sdk["DeepAgent"] = DeepAgent
    sdk["create_deep_agent"] = create_deep_agent
    _DEEP_SDK = sdk
    return sdk


__all__ = ["load_openjiuwen_deep_sdk", "load_openjiuwen_sdk"]
