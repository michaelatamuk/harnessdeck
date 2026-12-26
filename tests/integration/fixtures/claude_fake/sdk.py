"""Build an SDK-like mapping backed by fake Claude state."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from .client import FakeClaudeClient
from .state import FakeClaudeState


def build_fake_claude_sdk(state: FakeClaudeState) -> dict[str, Any]:
    import claude_agent_sdk as real

    sdk: dict[str, Any] = {}

    def make_client(options: Any = None, transport: Any = None) -> FakeClaudeClient:
        _ = transport
        return FakeClaudeClient(state, sdk, options)

    def create_server(
        name: str, version: str = "1.0.0", tools: list[Any] | None = None
    ) -> dict[str, Any]:
        return {"type": "sdk", "name": name, "version": version, "tools": list(tools or [])}

    def delete_session(session_id: str, directory: str | None = None) -> None:
        _ = directory
        if session_id not in state.sessions:
            raise FileNotFoundError(f"session {session_id} not found")
        state.sessions.pop(session_id, None)
        state.deleted_sessions.append(session_id)

    def get_session_info(session_id: str, directory: str | None = None) -> dict[str, Any] | None:
        _ = directory
        try:
            uuid.UUID(session_id)
        except ValueError:
            return None
        if session_id in state.sessions:
            return {"session_id": session_id}
        return None

    async def get_session_info_from_store(
        session_store: Any, session_id: str, directory: str | None = None
    ) -> dict[str, Any] | None:
        _ = directory
        sessions = getattr(session_store, "sessions", {})
        return {"session_id": session_id} if session_id in sessions else None

    async def delete_session_via_store(
        session_store: Any, session_id: str, directory: str | None = None
    ) -> None:
        _ = directory
        sessions = getattr(session_store, "sessions", {})
        sessions.pop(session_id, None)

    def tool(
        name: str, description: str, input_schema: Any, annotations: Any = None
    ) -> Callable[[Callable[[Any], Any]], Any]:
        def decorator(handler: Callable[[Any], Any]) -> Any:
            return real.SdkMcpTool(
                name=name,
                description=description,
                input_schema=input_schema,
                handler=handler,
                annotations=annotations,
            )

        return decorator

    sdk.update(
        {
            "module": real,
            "ClaudeAgentOptions": real.ClaudeAgentOptions,
            "ClaudeSDKClient": make_client,
            "AssistantMessage": real.AssistantMessage,
            "SystemMessage": real.SystemMessage,
            "UserMessage": real.UserMessage,
            "ResultMessage": real.ResultMessage,
            "StreamEvent": real.StreamEvent,
            "TextBlock": real.TextBlock,
            "ThinkingBlock": real.ThinkingBlock,
            "ToolUseBlock": real.ToolUseBlock,
            "ToolResultBlock": real.ToolResultBlock,
            "PermissionResultAllow": real.PermissionResultAllow,
            "PermissionResultDeny": real.PermissionResultDeny,
            "ToolPermissionContext": real.ToolPermissionContext,
            "AgentDefinition": real.AgentDefinition,
            "HookMatcher": real.HookMatcher,
            "SdkMcpTool": real.SdkMcpTool,
            "create_sdk_mcp_server": create_server,
            "delete_session": delete_session,
            "get_session_info": get_session_info,
            "get_session_info_from_store": get_session_info_from_store,
            "delete_session_via_store": delete_session_via_store,
            "CLIConnectionError": real.CLIConnectionError,
            "CLINotFoundError": real.CLINotFoundError,
            "CLIJSONDecodeError": real.CLIJSONDecodeError,
            "ProcessError": real.ProcessError,
            "ClaudeSDKError": real.ClaudeSDKError,
        }
    )
    return sdk


__all__ = ["build_fake_claude_sdk"]
