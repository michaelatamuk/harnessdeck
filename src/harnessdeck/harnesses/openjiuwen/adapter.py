"""openJiuwen harness adapter backed by the public Python SDK.

The adapter wraps an openJiuwen ``ReActAgent``. Each turn creates an
openJiuwen agent session with an injected SQLite persistence checkpointer and
consumes ``agent.stream(...)``. The global openJiuwen ``Runner`` is leased for
tool registration and MCP resources. openJiuwen is an optional dependency and
is imported lazily, only when a harness is opened.

Config keys (all optional unless noted; values fall back to environment
variables so the common case can be configured without code):

=====================  =====================================================
model_name             required; model id (env: OPENJIUWEN_MODEL_NAME, MODEL_NAME)
model_provider         default ``OpenAI`` (env: OPENJIUWEN_MODEL_PROVIDER)
api_key                (env: OPENJIUWEN_API_KEY, OPENAI_API_KEY, API_KEY)
api_base               (env: OPENJIUWEN_API_BASE, OPENAI_BASE_URL, API_BASE)
verify_ssl             default true (env: LLM_SSL_VERIFY)
max_iterations         default 5
system_prompt          default instruction when the host supplies none
tools                  sequence of openJiuwen tool objects (for example LocalFunction)
mcp_servers            portable stdio/streamable-http mappings or native McpServerConfig objects
checkpoint_db_path     SQLite checkpoint store (env: OPENJIUWEN_CHECKPOINT_DB;
                       default ~/.harnessdeck/openjiuwen/checkpoints.db)
session_id             optional explicit native session id (advanced)
event_buffer_capacity  default 1024
=====================  =====================================================
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import uuid
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from ...core.enums import (
    AbortMode,
    Capability,
    ResumePolicy,
    TurnStatus,
)
from ...core.errors import (
    CheckpointError,
    ConfigurationError,
    HarnessTurnError,
    TurnAborted,
)
from ...core.events import (
    LifecyclePhase,
    OutputChannel,
    OutputEvent,
    OutputKind,
    OutputOperation,
    RawEvent,
    ToolEvent,
    UsageEvent,
)
from ...core.models import (
    HarnessContext,
    HarnessInfo,
    HarnessInput,
    TurnResult,
    Usage,
)
from ...runtime.base import ActiveTurn, BaseHarness, Emit

_ADAPTER_VERSION = "0.1.0"
_TOOL_CALL_TYPE = "harnessdeck.tool_call"
_TOOL_RESULT_TYPE = "harnessdeck.tool_result"
_TOOL_ERROR_TYPE = "harnessdeck.tool_error"
_IGNORED_RAW_TYPES = frozenset({"context.usage", "tracer_agent", "tracer_workflow", "tracer_llm"})
_DEFAULT_SYSTEM_PROMPT = "You are a helpful assistant."
DEFAULT_CHECKPOINT_DB = Path.home() / ".harnessdeck" / "openjiuwen" / "checkpoints.db"

_KNOWN_CONFIG_KEYS = frozenset(
    {
        "model_name",
        "model_provider",
        "api_key",
        "api_base",
        "verify_ssl",
        "max_iterations",
        "system_prompt",
        "tools",
        "mcp_servers",
        "checkpoint_db_path",
        "session_id",
        "event_buffer_capacity",
    }
)
_MCP_KEYS = frozenset(
    {"name", "transport", "command", "args", "env", "cwd", "url", "headers", "timeout_s"}
)


@dataclass(frozen=True, slots=True)
class OpenJiuwenMcpServer:
    """Portable MCP server declaration normalized by the openJiuwen config."""

    name: str
    transport: str = "stdio"  # "stdio" or "streamable-http"
    command: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict, repr=False)
    cwd: str | None = None
    url: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    timeout_s: float | None = None


def _parse_mcp_server(entry: Any) -> OpenJiuwenMcpServer | Any:
    """Normalize a portable MCP mapping, or pass through a native config object."""

    if not isinstance(entry, Mapping):
        if hasattr(entry, "server_name") and hasattr(entry, "client_type"):
            return entry
        raise ConfigurationError(
            "each mcp_servers entry must be a mapping or an openJiuwen McpServerConfig-like object"
        )
    values = dict(entry)
    unknown = sorted(set(values) - _MCP_KEYS)
    if unknown:
        raise ConfigurationError(f"unknown MCP server config keys: {', '.join(unknown)}")
    name = values.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ConfigurationError("MCP server name must be a non-empty string")
    name = name.strip()
    transport = values.get("transport", "stdio")
    if not isinstance(transport, str):
        raise ConfigurationError("MCP server transport must be a string")
    transport = {"http": "streamable-http"}.get(transport.lower(), transport.lower())
    if transport not in {"stdio", "streamable-http"}:
        raise ConfigurationError("MCP server transport must be 'stdio' or 'streamable-http'")

    timeout_s = values.get("timeout_s")
    if timeout_s is not None:
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or timeout_s <= 0:
            raise ConfigurationError("MCP server timeout_s must be a positive number when provided")
        timeout_s = float(timeout_s)

    def string_map(key: str) -> dict[str, str]:
        raw = values.get(key)
        if raw is None:
            return {}
        if not isinstance(raw, Mapping) or any(
            not isinstance(k, str) or not isinstance(v, str) for k, v in raw.items()
        ):
            raise ConfigurationError(f"MCP server {key} must map strings to strings")
        return dict(raw)

    if transport == "stdio":
        if values.get("url") is not None or values.get("headers") is not None:
            raise ConfigurationError("stdio MCP server does not accept url or headers")
        raw_command = values.get("command")
        if isinstance(raw_command, str):
            parts: list[str] = [raw_command] if raw_command else []
        elif isinstance(raw_command, Sequence) and not isinstance(raw_command, (bytes, bytearray)):
            parts = list(raw_command)
            if any(not isinstance(part, str) or not part for part in parts):
                raise ConfigurationError("MCP server command entries must be non-empty strings")
        else:
            parts = []
        raw_args = values.get("args", ())
        if isinstance(raw_args, (str, bytes)) or not isinstance(raw_args, Sequence):
            raise ConfigurationError("MCP server args must be a sequence of strings")
        if any(not isinstance(arg, str) for arg in raw_args):
            raise ConfigurationError("MCP server args must be a sequence of strings")
        parts.extend(raw_args)
        if not parts:
            raise ConfigurationError("stdio MCP server requires a non-empty command")
        cwd = values.get("cwd")
        if cwd is not None and (not isinstance(cwd, str) or not cwd.strip()):
            raise ConfigurationError("MCP server cwd must be a non-empty string when provided")
        return OpenJiuwenMcpServer(
            name=name,
            transport="stdio",
            command=tuple(parts),
            env=string_map("env"),
            cwd=cwd,
            timeout_s=timeout_s,
        )

    if values.get("command") is not None or values.get("args") is not None or values.get("cwd") is not None:
        raise ConfigurationError("streamable-http MCP server does not accept command, args, or cwd")
    url = values.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ConfigurationError("streamable-http MCP server requires a non-empty url")
    return OpenJiuwenMcpServer(
        name=name,
        transport="streamable-http",
        url=url.strip(),
        headers=string_map("headers"),
        timeout_s=timeout_s,
    )


@dataclass(frozen=True, slots=True)
class OpenJiuwenConfig:
    """Validated, adapter-owned configuration for one openJiuwen harness."""

    model_name: str
    model_provider: str = "OpenAI"
    api_key: str | None = field(default=None, repr=False)
    api_base: str | None = None
    verify_ssl: bool = True
    max_iterations: int = 5
    system_prompt: str | None = None
    tools: tuple[Any, ...] = ()
    mcp_servers: tuple[Any, ...] = field(default_factory=tuple, repr=False)
    checkpoint_db_path: str | None = None
    session_id: str | None = None
    event_buffer_capacity: int = 1024

    @classmethod
    def from_mapping(
        cls,
        config: Mapping[str, Any] | None,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> OpenJiuwenConfig:
        """Validate config and apply environment fallbacks for model credentials."""

        values = dict(config or {})
        unknown = sorted(set(values) - _KNOWN_CONFIG_KEYS)
        if unknown:
            raise ConfigurationError(f"unknown openjiuwen harness config keys: {', '.join(unknown)}")
        env = os.environ if environ is None else environ

        def pick(key: str, *env_names: str, default: Any = None) -> Any:
            value = values.get(key)
            if value is not None:
                return value
            for name in env_names:
                env_value = env.get(name)
                if env_value is not None and env_value != "":
                    return env_value
            return default

        model_name = pick("model_name", "OPENJIUWEN_MODEL_NAME", "MODEL_NAME")
        if not isinstance(model_name, str) or not model_name.strip():
            raise ConfigurationError(
                "openjiuwen harness requires model_name (config key or OPENJIUWEN_MODEL_NAME)"
            )

        model_provider = pick(
            "model_provider", "OPENJIUWEN_MODEL_PROVIDER", "MODEL_PROVIDER", default="OpenAI"
        )
        if not isinstance(model_provider, str) or not model_provider.strip():
            raise ConfigurationError("model_provider must be a non-empty string")

        api_key = pick("api_key", "OPENJIUWEN_API_KEY", "OPENAI_API_KEY", "API_KEY")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ConfigurationError(
                "openjiuwen harness requires api_key (config key or OPENJIUWEN_API_KEY / OPENAI_API_KEY)"
            )

        api_base = pick("api_base", "OPENJIUWEN_API_BASE", "OPENAI_BASE_URL", "API_BASE")
        if not isinstance(api_base, str) or not api_base.strip():
            raise ConfigurationError(
                "openjiuwen harness requires api_base (config key or OPENJIUWEN_API_BASE / OPENAI_BASE_URL)"
            )

        verify_ssl_raw = pick("verify_ssl", "LLM_SSL_VERIFY", default=True)
        verify_ssl = _coerce_bool(verify_ssl_raw, field_name="verify_ssl")

        max_iterations = values.get("max_iterations", 5)
        if isinstance(max_iterations, bool) or not isinstance(max_iterations, int):
            raise ConfigurationError("max_iterations must be an integer")
        if not 1 <= max_iterations <= 100:
            raise ConfigurationError("max_iterations must be between 1 and 100")

        system_prompt = values.get("system_prompt")
        if system_prompt is not None and not isinstance(system_prompt, str):
            raise ConfigurationError("system_prompt must be a string when provided")

        tools_value = values.get("tools", ())
        if isinstance(tools_value, (str, bytes)) or not isinstance(tools_value, Sequence):
            raise ConfigurationError("tools must be a sequence of openJiuwen tool objects")
        tools = tuple(tools_value)
        for tool in tools:
            if not hasattr(tool, "card"):
                raise ConfigurationError("each openjiuwen tool must expose a .card attribute")

        mcp_value = values.get("mcp_servers", ())
        if isinstance(mcp_value, (str, bytes, Mapping)) or not isinstance(mcp_value, Sequence):
            raise ConfigurationError("mcp_servers must be a sequence of server declarations")
        mcp_servers = tuple(_parse_mcp_server(entry) for entry in mcp_value)

        raw_db = pick("checkpoint_db_path", "OPENJIUWEN_CHECKPOINT_DB")
        if raw_db is None:
            checkpoint_db_path: str | None = None
        elif not isinstance(raw_db, str) or not raw_db.strip():
            raise ConfigurationError("checkpoint_db_path must be a non-empty string when provided")
        else:
            checkpoint_db_path = _normalize_checkpoint_db_path(raw_db)

        session_id = values.get("session_id")
        if session_id is not None and (not isinstance(session_id, str) or not session_id.strip()):
            raise ConfigurationError("session_id must be a non-empty string when provided")

        capacity = values.get("event_buffer_capacity", 1024)
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ConfigurationError("event_buffer_capacity must be a positive integer")

        return cls(
            model_name=model_name.strip(),
            model_provider=model_provider.strip(),
            api_key=api_key,
            api_base=api_base,
            verify_ssl=verify_ssl,
            max_iterations=max_iterations,
            system_prompt=system_prompt,
            tools=tools,
            mcp_servers=mcp_servers,
            checkpoint_db_path=checkpoint_db_path,
            session_id=session_id,
            event_buffer_capacity=capacity,
        )


def _normalize_checkpoint_db_path(value: str) -> str:
    raw = value.strip()
    if raw == ":memory:":
        return raw
    return str(Path(raw).expanduser().resolve())


def _coerce_bool(value: Any, *, field_name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
    raise ConfigurationError(f"{field_name} must be a boolean")


class OpenJiuwenAdapter:
    """Factory for openJiuwen ReActAgent harnesses."""

    info = HarnessInfo(
        name="openjiuwen",
        version=_ADAPTER_VERSION,
        description="openJiuwen ReActAgent via the openJiuwen Python SDK (optional dependency).",
        capabilities=frozenset(
            {
                Capability.STEER,
                Capability.GRACEFUL_ABORT,
                Capability.CHECKPOINT,
                Capability.PERSISTENT_SESSION,
                Capability.HOST_TOOLS,
                Capability.MCP_TOOLS,
            }
        ),
    )

    def create(self, config: Mapping[str, Any] | None = None) -> OpenJiuwenHarness:
        return OpenJiuwenHarness(OpenJiuwenConfig.from_mapping(config))


_SDK: dict[str, Any] | None = None


def _load_openjiuwen_sdk() -> dict[str, Any]:
    """Import openJiuwen lazily and cache the public names the adapter uses."""

    global _SDK
    if _SDK is not None:
        return _SDK
    try:
        from openjiuwen.core.foundation.tool import McpServerConfig
        from openjiuwen.core.runner import Runner
        from openjiuwen.core.session.agent import create_agent_session
        from openjiuwen.core.session.checkpointer.checkpointer import (
            CheckpointerConfig,
            CheckpointerFactory,
        )
        from openjiuwen.core.single_agent import AgentCard, ReActAgent, ReActAgentConfig
        from openjiuwen.core.single_agent.rail.base import AgentRail, ToolCallInputs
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
        "create_agent_session": create_agent_session,
        "CheckpointerConfig": CheckpointerConfig,
        "CheckpointerFactory": CheckpointerFactory,
    }
    return _SDK


class _RunnerLease:
    """Reference-counted, event-loop-aware lease for openJiuwen's global Runner.

    ``Runner.start`` and ``Runner.stop`` manage process-global state. Several
    HarnessDeck harnesses may be open at once, so the Runner is started before
    the first harness and stopped after the last one closes on that event loop.
    """

    _loop: asyncio.AbstractEventLoop | None = None
    _lock: asyncio.Lock | None = None
    _count = 0

    @classmethod
    def _for_current_loop(cls) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        if cls._loop is not loop:
            # A new event loop means the old Runner state cannot be reused. The
            # previous loop's tests/harnesses are gone, so start a fresh count.
            cls._loop = loop
            cls._lock = asyncio.Lock()
            cls._count = 0
        assert cls._lock is not None
        return cls._lock

    @classmethod
    async def acquire(cls) -> None:
        lock = cls._for_current_loop()
        async with lock:
            if cls._count == 0:
                sdk = _load_openjiuwen_sdk()
                await sdk["Runner"].start()
            cls._count += 1

    @classmethod
    async def release(cls) -> None:
        if cls._loop is not asyncio.get_running_loop() or cls._lock is None:
            return
        async with cls._lock:
            if cls._count == 0:
                return
            cls._count -= 1
            if cls._count == 0:
                sdk = _load_openjiuwen_sdk()
                await sdk["Runner"].stop()


@dataclass(slots=True)
class _TurnState:
    answer_parts: list[str] = field(default_factory=list)
    reasoning_parts: list[str] = field(default_factory=list)
    answer_output: str | None = None
    result_type: str | None = None
    termination_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def usage(self) -> Usage:
        return Usage(input_tokens=self.input_tokens, output_tokens=self.output_tokens)

    @property
    def streamed_answer(self) -> str:
        return "".join(self.answer_parts)


class OpenJiuwenHarness(BaseHarness):
    """HarnessDeck adapter over one openJiuwen ReActAgent session."""

    info = OpenJiuwenAdapter.info

    def __init__(self, config: OpenJiuwenConfig) -> None:
        super().__init__(event_buffer_capacity=config.event_buffer_capacity)
        self._config = config
        self._sdk: dict[str, Any] | None = None
        self._agent: Any = None
        self._session_id: str | None = None
        self._lease_held = False
        self._steering_queue: asyncio.Queue[str] | None = None
        self._mcp_server_ids: list[str] = []
        self._checkpointer: Any = None
        self._resolved_checkpoint_db: str | None = None

    @property
    def agent(self) -> Any:
        """The live openJiuwen agent while the cycle is open, else ``None``."""

        return self._agent

    # ------------------------------------------------------------------
    # Lifecycle hooks
    # ------------------------------------------------------------------

    async def _open(self, context: HarnessContext) -> str:
        resume_checkpoint = self.validate_checkpoint(context, self.info)
        db_path = self._resolve_checkpoint_db(resume_checkpoint)
        if (
            resume_checkpoint is not None
            and context.resume_policy is ResumePolicy.REQUIRE
            and db_path != ":memory:"
            and not Path(db_path).is_file()
        ):
            raise CheckpointError("openjiuwen checkpoint store does not exist")
        sdk = _load_openjiuwen_sdk()
        self._sdk = sdk
        await _RunnerLease.acquire()
        self._lease_held = True
        try:
            self._agent = self._build_agent(context, sdk)
            self._steering_queue = asyncio.Queue()
            for tool in self._config.tools:
                ability_manager = self._agent.ability_manager
                if hasattr(ability_manager, "add_ability"):
                    ability_manager.add_ability(tool.card, tool)
                else:  # pragma: no cover - compatibility with older SDK snapshots
                    ability_manager.add(tool.card)
            await self._agent.register_rail(_make_tool_rail(sdk))
            self._checkpointer = await self._create_checkpointer(sdk, db_path)
            self._resolved_checkpoint_db = db_path
            session_id = None
            if resume_checkpoint is not None and resume_checkpoint.native_session_id:
                session_id = resume_checkpoint.native_session_id
            if not session_id:
                session_id = self._config.session_id or f"harnessdeck-{uuid.uuid4().hex[:16]}"
            self._session_id = session_id
            await self._mount_mcp_servers(sdk)
            return session_id
        except Exception:
            await self._cleanup_open_failure()
            raise

    def _resolve_checkpoint_db(self, resume: Any) -> str:
        configured = self._config.checkpoint_db_path
        saved: Any = None
        if resume is not None:
            raw_saved = resume.data.get("checkpoint_db_path")
            if isinstance(raw_saved, str) and raw_saved:
                saved = _normalize_checkpoint_db_path(raw_saved)
        if configured is not None:
            if saved is not None and saved != configured:
                raise CheckpointError(
                    "checkpoint was created with a different checkpoint_db_path"
                )
            return configured
        if saved is not None:
            return str(saved)
        return _normalize_checkpoint_db_path(str(DEFAULT_CHECKPOINT_DB))

    async def _create_checkpointer(self, sdk: dict[str, Any], db_path: str) -> Any:
        try:
            if db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            return await sdk["CheckpointerFactory"].create(
                sdk["CheckpointerConfig"](
                    type="persistence",
                    conf={"db_type": "sqlite", "db_path": db_path},
                )
            )
        except ModuleNotFoundError:  # pragma: no cover - optional harness extra installs aiosqlite
            raise HarnessTurnError(
                "the openjiuwen checkpoint store requires aiosqlite; install "
                "`pip install 'harnessdeck[openjiuwen]'`",
                code="dependency_missing",
                category="configuration",
            ) from None
        except Exception as exc:
            raise HarnessTurnError(
                f"failed to initialize openjiuwen checkpoint store: {_safe_error_message(exc)}",
                code="openjiuwen_checkpoint_init_failed",
                category="configuration",
            ) from None

    def _checkpoint_data(self) -> Mapping[str, Any]:
        if self._resolved_checkpoint_db is None:
            return {}
        return {
            "checkpoint_db_path": self._resolved_checkpoint_db,
            "checkpoint_store": "openjiuwen.persistence.sqlite",
        }

    def _build_agent(self, context: HarnessContext, sdk: dict[str, Any]) -> Any:
        config = self._config
        card = sdk["AgentCard"](
            id=context.agent_id,
            name=context.agent_name or "harnessdeck-agent",
            description="Agent run by HarnessDeck through openJiuwen",
        )
        agent = sdk["ReActAgent"](card=card)
        system_prompt = (
            context.instructions.strip()
            or (config.system_prompt or "").strip()
            or _DEFAULT_SYSTEM_PROMPT
        )
        react_config = sdk["ReActAgentConfig"]()
        react_config.configure_model_client(
            provider=config.model_provider,
            api_key=config.api_key or "",
            api_base=config.api_base or "",
            model_name=config.model_name,
            verify_ssl=config.verify_ssl,
        )
        react_config.configure_prompt_template([{"role": "system", "content": system_prompt}])
        react_config.configure_max_iterations(config.max_iterations)
        agent.configure(react_config)
        return agent

    async def _mount_mcp_servers(self, sdk: dict[str, Any]) -> None:
        if not self._config.mcp_servers:
            return
        if self._agent is None or self._session_id is None:  # pragma: no cover - guarded by _open
            raise HarnessTurnError("openjiuwen harness is not ready for MCP servers", code="not_started")
        for entry in self._config.mcp_servers:
            timeout_s: float | None = None
            if isinstance(entry, OpenJiuwenMcpServer):
                server_config = self._to_mcp_server_config(entry, sdk)
                timeout_s = entry.timeout_s
            else:
                server_config = entry
            server_name = str(getattr(server_config, "server_name", "mcp"))
            server_id = getattr(server_config, "server_id", None)
            if not isinstance(server_id, str) or not server_id:
                raise HarnessTurnError(
                    f"MCP server {server_name!r} is missing server_id",
                    code="openjiuwen_mcp_config_invalid",
                    category="configuration",
                )
            result = await sdk["Runner"].resource_mgr.add_mcp_server(
                server_config,
                tag=["harnessdeck"],
                timeout=timeout_s,
            )
            if result is not None and hasattr(result, "is_err") and result.is_err():
                message = ""
                if hasattr(result, "msg"):
                    with suppress(Exception):
                        message = _shorten(str(result.msg()))
                raise HarnessTurnError(
                    f"failed to mount MCP server {server_name!r}: {message or 'connection failed'}",
                    code="openjiuwen_mcp_mount_failed",
                    category="configuration",
                )
            self._mcp_server_ids.append(server_id)
            ability_result = self._agent.ability_manager.add(server_config)
            failed = getattr(ability_result, "added", True) is False
            reason = str(getattr(ability_result, "reason", "") or "")
            if failed and reason not in {"duplicate_tool", "already_exists"}:
                raise HarnessTurnError(
                    f"failed to register MCP server {server_name!r} with the agent: {reason or 'rejected'}",
                    code="openjiuwen_mcp_register_failed",
                    category="configuration",
                )

    def _to_mcp_server_config(
        self, entry: OpenJiuwenMcpServer, sdk: dict[str, Any]
    ) -> Any:
        server_id = f"hd-{uuid.uuid4().hex[:10]}-{entry.name}"
        if entry.transport == "stdio":
            params: dict[str, Any] = {
                "command": entry.command[0],
                "args": list(entry.command[1:]),
                "encoding_error_handler": "strict",
            }
            if entry.env:
                params["env"] = dict(entry.env)
            if entry.cwd is not None:
                params["cwd"] = entry.cwd
            if entry.timeout_s is not None:
                params["timeout_s"] = entry.timeout_s
            return sdk["McpServerConfig"](
                server_id=server_id,
                server_name=entry.name,
                server_path="",
                client_type="stdio",
                params=params,
            )
        params = {}
        if entry.timeout_s is not None:
            params["timeout_s"] = entry.timeout_s
        return sdk["McpServerConfig"](
            server_id=server_id,
            server_name=entry.name,
            server_path=entry.url or "",
            client_type="streamable-http",
            params=params,
            auth_headers=dict(entry.headers),
        )

    async def _unmount_mcp_servers(self) -> None:
        server_ids = list(self._mcp_server_ids)
        self._mcp_server_ids.clear()
        if not server_ids or self._sdk is None or not self._lease_held:
            return
        runner = self._sdk.get("Runner")
        if runner is None:
            return
        for server_id in server_ids:
            with suppress(Exception):
                await runner.resource_mgr.remove_mcp_server(
                    server_id=server_id, ignore_exception=True
                )

    async def _cleanup_open_failure(self) -> None:
        with suppress(Exception):
            await self._unmount_mcp_servers()
        self._agent = None
        self._session_id = None
        self._steering_queue = None
        self._checkpointer = None
        self._resolved_checkpoint_db = None
        if self._lease_held:
            self._lease_held = False
            with suppress(Exception):
                await _RunnerLease.release()

    async def _close(self) -> None:
        try:
            with suppress(Exception):
                await self._unmount_mcp_servers()
        finally:
            # Do not clear the openJiuwen session: its persistent checkpointer
            # is the resume source for a future harness cycle.
            self._agent = None
            self._session_id = None
            self._steering_queue = None
            self._checkpointer = None
            self._resolved_checkpoint_db = None
        if self._lease_held:
            self._lease_held = False
            with suppress(Exception):
                await _RunnerLease.release()

    # ------------------------------------------------------------------
    # Turn hooks
    # ------------------------------------------------------------------

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        agent = self._agent
        sdk = self._sdk
        session_id = self._session_id
        if agent is None or sdk is None or session_id is None:  # pragma: no cover - guarded by base
            raise HarnessTurnError("openjiuwen harness is not open", code="not_started")
        steering_queue = self._steering_queue
        if steering_queue is None:  # pragma: no cover - guarded by _open
            raise HarnessTurnError("openjiuwen steering queue is not initialized", code="not_started")

        state = _TurnState()
        inputs: dict[str, Any] = {
            "query": turn.content.text(),
            "conversation_id": session_id,
            # openJiuwen's ReActAgent drains this queue before its next model call.
            "_steering_queue": steering_queue,
        }

        checkpointer = self._checkpointer

        async def _consume() -> None:
            # Runner.run_agent_streaming creates a default-checkpointer session.
            # Creating the session here keeps the openJiuwen agent loop intact
            # while injecting the durable SQLite checkpointer for this session.
            session = sdk["create_agent_session"](
                session_id=session_id,
                card=agent.card,
                checkpointer=checkpointer,
            )
            await session.pre_run(inputs=inputs)
            stream = agent.stream(inputs, session=session)
            try:
                async for chunk in stream:
                    await self._handle_chunk(chunk, state, emit)
            finally:
                with suppress(Exception):
                    await stream.aclose()
                with suppress(Exception):
                    await session.post_run()

        task: asyncio.Task[None] = asyncio.create_task(_consume())
        abort_waiter: asyncio.Task[bool] = asyncio.create_task(turn.abort_event.wait())
        try:
            done, _ = await asyncio.wait(
                {task, abort_waiter}, return_when=asyncio.FIRST_COMPLETED
            )
            if task in done:
                task.result()
            else:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                self._clear_steering()
                raise TurnAborted("aborted")
        except (TurnAborted, HarnessTurnError, asyncio.CancelledError):
            self._clear_steering()
            raise
        except Exception as exc:
            self._clear_steering()
            # Harness SDK exceptions can be long and may echo request details;
            # expose a bounded, single-line message as a structured turn error.
            raise HarnessTurnError(
                _safe_error_message(exc),
                code="openjiuwen_runtime_error",
                category="harness",
                details={"exception_type": type(exc).__name__},
            ) from None
        finally:
            if not abort_waiter.done():
                abort_waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await abort_waiter

        return await self._finalize_turn(turn, state, emit)

    async def _finalize_turn(self, turn: ActiveTurn, state: _TurnState, emit: Emit) -> TurnResult:
        # Anything still queued here arrived after openJiuwen's last steering
        # drain and must not leak into the next turn.
        self._clear_steering()
        result_type = (state.result_type or "answer").strip().lower()
        final_text = state.answer_output if state.answer_output is not None else state.streamed_answer

        if result_type in {"cancelled", "canceled"}:
            raise TurnAborted(state.termination_reason or "cancelled")

        if result_type in {"interrupt", "interaction", "external_tool_call_required"}:
            raise HarnessTurnError(
                "openjiuwen requested a host interaction that this adapter does not handle yet",
                code="openjiuwen_interaction_required",
                category="interaction",
                retryable=False,
            )

        if result_type == "error":
            raise HarnessTurnError(
                _shorten(final_text) or "openjiuwen reported an error",
                code="openjiuwen_turn_error",
                category="harness",
            )

        if result_type not in {"answer", ""}:
            raise HarnessTurnError(
                f"openjiuwen returned an unsupported result_type: {result_type[:64]}",
                code="openjiuwen_unexpected_result_type",
                category="harness",
            )

        if final_text:
            await emit(
                OutputEvent(
                    output_id="answer",
                    kind=OutputKind.TEXT,
                    channel=OutputChannel.ANSWER,
                    operation=OutputOperation.FINAL,
                    content=final_text,
                )
            )
        metadata: dict[str, Any] = {
            "harness": "openjiuwen",
            "model": self._config.model_name,
            "result_type": result_type,
        }
        if state.termination_reason:
            metadata["termination_reason"] = state.termination_reason
        return TurnResult(
            status=TurnStatus.COMPLETED,
            final_text=final_text,
            usage=state.usage,
            finish_reason=state.termination_reason or "end_turn",
            messages=({"role": "assistant", "content": final_text},) if final_text else (),
            metadata=metadata,
        )

    async def _handle_chunk(self, chunk: Any, state: _TurnState, emit: Emit) -> None:
        chunk_type = getattr(chunk, "type", None)
        if not isinstance(chunk_type, str):
            mapping = _as_mapping(chunk)
            chunk_type = str(mapping.get("type", "")) if mapping is not None else ""
        payload_raw = getattr(chunk, "payload", None)
        payload = _as_mapping(payload_raw) or {}

        if chunk_type == "llm_output":
            content = payload.get("content")
            if isinstance(content, str) and content:
                state.answer_parts.append(content)
                await emit(
                    OutputEvent(
                        output_id="answer",
                        kind=OutputKind.TEXT,
                        channel=OutputChannel.ANSWER,
                        operation=OutputOperation.DELTA,
                        content=content,
                    )
                )
            return

        if chunk_type == "llm_reasoning":
            content = payload.get("content")
            if isinstance(content, str) and content:
                state.reasoning_parts.append(content)
                await emit(
                    OutputEvent(
                        output_id="reasoning",
                        kind=OutputKind.TEXT,
                        channel=OutputChannel.REASONING,
                        operation=OutputOperation.DELTA,
                        content=content,
                    )
                )
            return

        if chunk_type == "llm_usage":
            input_tokens, output_tokens = _usage_tokens(payload)
            state.input_tokens += input_tokens
            state.output_tokens += output_tokens
            await emit(UsageEvent(state.usage))
            return

        if chunk_type == "answer":
            output = payload.get("output")
            state.answer_output = output if isinstance(output, str) else None
            raw_result_type = payload.get("result_type")
            state.result_type = raw_result_type if isinstance(raw_result_type, str) else None
            raw_reason = payload.get("termination_reason")
            state.termination_reason = raw_reason if isinstance(raw_reason, str) else None
            return

        if chunk_type == _TOOL_CALL_TYPE:
            arguments = _parse_tool_args(payload.get("tool_args"))
            await emit(
                ToolEvent(
                    tool_call_id=str(payload.get("tool_call_id") or "openjiuwen-tool"),
                    name=str(payload.get("tool_name") or "tool"),
                    phase=LifecyclePhase.STARTED,
                    arguments=arguments if isinstance(arguments, Mapping) else {"value": arguments},
                )
            )
            return

        if chunk_type == _TOOL_RESULT_TYPE:
            error = payload.get("error")
            if error:
                await emit(
                    ToolEvent(
                        tool_call_id=str(payload.get("tool_call_id") or "openjiuwen-tool"),
                        name=str(payload.get("tool_name") or "tool"),
                        phase=LifecyclePhase.FAILED,
                        error=_shorten(str(error)) or "tool execution failed",
                    )
                )
            else:
                await emit(
                    ToolEvent(
                        tool_call_id=str(payload.get("tool_call_id") or "openjiuwen-tool"),
                        name=str(payload.get("tool_name") or "tool"),
                        phase=LifecyclePhase.COMPLETED,
                        result=_json_safe(payload.get("tool_result")),
                    )
                )
            return

        if chunk_type == _TOOL_ERROR_TYPE:
            await emit(
                ToolEvent(
                    tool_call_id=str(payload.get("tool_call_id") or "openjiuwen-tool"),
                    name=str(payload.get("tool_name") or "tool"),
                    phase=LifecyclePhase.FAILED,
                    error=_shorten(str(payload.get("error") or "tool execution failed")),
                )
            )
            return

        if chunk_type in _IGNORED_RAW_TYPES or not chunk_type:
            return

        await emit(
            RawEvent(
                harness="openjiuwen",
                name=chunk_type,
                data=_json_safe(payload_raw if payload_raw is not None else payload),
            )
        )

    async def _steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        queue = self._steering_queue
        if queue is None:
            raise HarnessTurnError("openjiuwen steering queue is not initialized", code="not_started")
        # openJiuwen injects queued steering as a [STEERING] user message before
        # its next model call in the same ReAct loop (and continues the loop if
        # the model had otherwise finished while steering was pending).
        queue.put_nowait(content.text())

    def _clear_steering(self) -> None:
        queue = self._steering_queue
        if queue is None:
            return
        while True:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                return

    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None:
        # The turn runner races the agent stream against this event, cancels
        # the stream task, and lets openJiuwen's cancellation hooks save context.
        turn.abort_mode = mode
        turn.abort_event.set()


def _make_tool_rail(sdk: dict[str, Any]) -> Any:
    """Create a rail that mirrors tool lifecycle onto the session stream."""

    AgentRail: Any = sdk["AgentRail"]
    ToolCallInputs = sdk["ToolCallInputs"]
    OutputSchema = sdk["OutputSchema"]

    class _ToolObservationRail(AgentRail):  # type: ignore[misc]
        priority = 5

        def __init__(self) -> None:
            self._fallback_ids: dict[tuple[str, int], str] = {}

        def _call_id(self, inputs: Any, *, create: bool) -> str:
            tool_call = getattr(inputs, "tool_call", None)
            call_id = getattr(tool_call, "id", None)
            if isinstance(call_id, str) and call_id:
                return call_id
            key = (str(getattr(inputs, "tool_name", "tool")), int(getattr(inputs, "react_iteration", 0) or 0))
            if create or key not in self._fallback_ids:
                self._fallback_ids[key] = f"call-{uuid.uuid4().hex[:8]}"
            return self._fallback_ids[key]

        async def before_tool_call(self, ctx: Any) -> None:
            session = ctx.session
            inputs = ctx.inputs
            if session is None or not isinstance(inputs, ToolCallInputs):
                return
            await session.write_stream(
                OutputSchema(
                    type=_TOOL_CALL_TYPE,
                    index=0,
                    payload={
                        "tool_call_id": self._call_id(inputs, create=True),
                        "tool_name": getattr(inputs, "tool_name", "tool"),
                        "tool_args": _json_safe(getattr(inputs, "tool_args", None)),
                    },
                )
            )

        async def after_tool_call(self, ctx: Any) -> None:
            session = ctx.session
            inputs = ctx.inputs
            if session is None or not isinstance(inputs, ToolCallInputs):
                return
            await session.write_stream(
                OutputSchema(
                    type=_TOOL_RESULT_TYPE,
                    index=0,
                    payload={
                        "tool_call_id": self._call_id(inputs, create=False),
                        "tool_name": getattr(inputs, "tool_name", "tool"),
                        "tool_result": _json_safe(getattr(inputs, "tool_result", None)),
                    },
                )
            )

        async def on_tool_exception(self, ctx: Any) -> None:
            session = ctx.session
            inputs = ctx.inputs
            if session is None or not isinstance(inputs, ToolCallInputs):
                return
            exception = getattr(ctx, "exception", None)
            error = (
                _safe_error_message(exception)
                if exception is not None
                else "tool execution failed"
            )
            await session.write_stream(
                OutputSchema(
                    type=_TOOL_ERROR_TYPE,
                    index=0,
                    payload={
                        "tool_call_id": self._call_id(inputs, create=False),
                        "tool_name": getattr(inputs, "tool_name", "tool"),
                        "error": error,
                    },
                )
            )

    return _ToolObservationRail()


# ----------------------------------------------------------------------
# JSON-safe conversion helpers
# ----------------------------------------------------------------------


def _as_mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, Mapping):
        return value
    if value is None:
        return None
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            dumped = model_dump()
        except Exception:  # pragma: no cover - defensive
            return None
        if isinstance(dumped, Mapping):
            return dumped
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    return None


def _json_safe(value: Any, *, depth: int = 0) -> Any:
    """Convert harness SDK objects into bounded JSON-safe values for events."""

    if depth > 6:
        return _shorten(str(value))
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item, depth=depth + 1)
            for key, item in list(value.items())[:64]
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        return [_json_safe(item, depth=depth + 1) for item in items[:64]]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        try:
            return _json_safe(dataclasses.asdict(value), depth=depth + 1)
        except Exception:  # pragma: no cover - defensive
            return _shorten(str(value))
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            return _json_safe(model_dump(), depth=depth + 1)
        except Exception:  # pragma: no cover - defensive
            return _shorten(str(value))
    return _shorten(str(value))


def _parse_tool_args(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return value
    return _json_safe(value)


def _usage_tokens(payload: Mapping[str, Any]) -> tuple[int, int]:
    usage = _as_mapping(payload.get("usage_metadata")) or _as_mapping(payload.get("usage")) or payload
    input_tokens = _safe_int(usage.get("input_tokens", usage.get("prompt_tokens", 0)))
    output_tokens = _safe_int(usage.get("output_tokens", usage.get("completion_tokens", 0)))
    return max(0, input_tokens), max(0, output_tokens)


def _safe_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    return 0


def _shorten(value: str, limit: int = 500) -> str:
    compact = " ".join(value.split())
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def _safe_error_message(exc: BaseException) -> str:
    return _shorten(str(exc)) or type(exc).__name__


__all__ = [
    "OpenJiuwenAdapter",
    "OpenJiuwenConfig",
    "OpenJiuwenHarness",
    "OpenJiuwenMcpServer",
]
