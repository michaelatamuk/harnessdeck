"""Build one ClaudeAgentOptions object from validated ClaudeConfig values."""

from __future__ import annotations

from typing import Any

from ....core.models.harness.harness_context import HarnessContext
from ..config import ClaudeConfig
from ..support.constants import MCP_TOOL_PREFIX
from .hook_bridge import ClaudeHookBridge
from .mcp_config import build_mcp_servers
from .permission_bridge import ClaudePermissionBridge


class ClaudeOptionBuilder:
    """Translate HarnessDeck context + ClaudeConfig into ClaudeAgentOptions."""

    def __init__(
        self,
        config: ClaudeConfig,
        sdk: dict[str, Any],
        *,
        hooks: ClaudeHookBridge,
        permissions: ClaudePermissionBridge,
    ) -> None:
        self._config = config
        self._sdk = sdk
        self._hooks = hooks
        self._permissions = permissions

    def build(
        self,
        context: HarnessContext,
        cwd: str,
        *,
        model_name: str | None,
        effort: str | None,
        session_id: str | None,
        resume: str | None,
        fork: bool,
    ) -> Any:
        config = self._config
        specs = [*config.mcp_servers, *context.mcp_servers]
        mcp_servers = build_mcp_servers(self._sdk, specs, context.tools)
        allowed_tools = list(config.allowed_tools)
        if context.tools and not config.require_tool_approval:
            for tool in context.tools:
                full_name = f"{MCP_TOOL_PREFIX}{tool.name}"
                if full_name not in allowed_tools:
                    allowed_tools.append(full_name)
        options = {
            "cwd": cwd,
            "cli_path": config.cli_path,
            "settings": config.settings,
            "setting_sources": list(config.setting_sources),
            "add_dirs": list(config.add_dirs),
            "env": self._env(config, context),
            "system_prompt": self._system_prompt(context),
            "model": model_name,
            "fallback_model": config.fallback_model,
            "effort": effort,
            "thinking": dict(config.thinking) if config.thinking is not None else None,
            "max_turns": config.max_turns,
            "max_budget_usd": config.max_budget_usd,
            "task_budget": dict(config.task_budget) if config.task_budget is not None else None,
            "include_partial_messages": config.include_partial_messages,
            "permission_mode": config.permission_mode,
            "allowed_tools": allowed_tools,
            "disallowed_tools": list(config.disallowed_tools),
            "mcp_servers": mcp_servers,
            "can_use_tool": self._permissions.can_use_tool,
            "skills": list(config.skills) if isinstance(config.skills, tuple) else config.skills,
            "agents": self._agents(config),
            "hooks": self._hooks.build(),
            "sandbox": dict(config.sandbox) if config.sandbox is not None else None,
            "output_format": dict(config.output_format) if config.output_format is not None else None,
            "fork_session": fork,
            "continue_conversation": config.continue_conversation and resume is None,
            "session_id": session_id,
            "resume": resume,
            "session_store": config.session_store,
            "session_store_flush": config.session_store_flush,
        }
        return self._sdk["ClaudeAgentOptions"](**options)

    @staticmethod
    def _env(config: ClaudeConfig, context: Any) -> dict[str, str]:
        env = dict(config.env or {})
        env.update(getattr(context, "env", None) or {})
        if config.claude_config_dir is not None:
            env["CLAUDE_CONFIG_DIR"] = config.claude_config_dir
        return env

    def _system_prompt(self, context: HarnessContext) -> Any:
        instructions = context.instructions.strip() or (self._config.system_prompt or "").strip()
        if not instructions:
            return None
        if self._config.system_prompt_mode == "replace":
            return {"type": "custom", "prompt": instructions}
        return {"type": "preset", "preset": "claude_code", "append": instructions}

    def _agents(self, config: ClaudeConfig) -> dict[str, Any] | None:
        if not config.agents:
            return None
        return {
            name: self._sdk["AgentDefinition"](**dict(definition))
            for name, definition in config.agents.items()
        }


__all__ = ["ClaudeOptionBuilder"]
