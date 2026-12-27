"""Lazy loader for the optional ``claude-agent-sdk`` package."""

from __future__ import annotations

from typing import Any

from ....core.errors.harness.harness_turn_error import HarnessTurnError

_SDK: dict[str, Any] | None = None


def load_claude_sdk() -> dict[str, Any]:
    """Import the Claude Agent SDK lazily and cache the public names the adapter uses."""

    global _SDK
    if _SDK is not None:
        return _SDK
    try:
        import claude_agent_sdk as sdk
    except ImportError:  # pragma: no cover - optional dependency
        raise HarnessTurnError(
            "claude-agent-sdk is required for the claude harness adapter; install it with "
            "`pip install 'harnessdeck[claude]'`",
            code="dependency_missing",
            category="configuration",
        ) from None
    _SDK = {
        "module": sdk,
        "ClaudeAgentOptions": sdk.ClaudeAgentOptions,
        "ClaudeSDKClient": sdk.ClaudeSDKClient,
        "AssistantMessage": sdk.AssistantMessage,
        "SystemMessage": sdk.SystemMessage,
        "UserMessage": sdk.UserMessage,
        "ResultMessage": sdk.ResultMessage,
        "StreamEvent": sdk.StreamEvent,
        "TextBlock": sdk.TextBlock,
        "ThinkingBlock": sdk.ThinkingBlock,
        "ToolUseBlock": sdk.ToolUseBlock,
        "ToolResultBlock": sdk.ToolResultBlock,
        "PermissionResultAllow": sdk.PermissionResultAllow,
        "PermissionResultDeny": sdk.PermissionResultDeny,
        "ToolPermissionContext": sdk.ToolPermissionContext,
        "AgentDefinition": sdk.AgentDefinition,
        "HookMatcher": sdk.HookMatcher,
        "SdkMcpTool": sdk.SdkMcpTool,
        "create_sdk_mcp_server": sdk.create_sdk_mcp_server,
        "delete_session": sdk.delete_session,
        "get_session_info": sdk.get_session_info,
        "delete_session_via_store": sdk.delete_session_via_store,
        "get_session_info_from_store": sdk.get_session_info_from_store,
        "CLIConnectionError": sdk.CLIConnectionError,
        "CLINotFoundError": sdk.CLINotFoundError,
        "CLIJSONDecodeError": sdk.CLIJSONDecodeError,
        "ProcessError": sdk.ProcessError,
        "ClaudeSDKError": sdk.ClaudeSDKError,
    }
    return _SDK


__all__ = ["load_claude_sdk"]
