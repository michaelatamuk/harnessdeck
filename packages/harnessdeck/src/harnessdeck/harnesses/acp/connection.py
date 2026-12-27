"""ACP runtime process, session, and client-request state manager."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.harness.unsupported_capability_error import UnsupportedCapabilityError
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.errors.system.state_error import StateError
from ...core.events.envelope.raw_event import RawEvent
from ...core.models.checkpoint import Checkpoint
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.thread_metadata import ThreadMetadata
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.emitter import Emit
from .config import AcpConfig
from .interactions import (
    handle_elicitation_request,
    handle_permission_request,
    handle_read_text_file,
    handle_write_text_file,
)
from .options import (
    build_initialize_params,
    build_mcp_servers,
    build_prompt_blocks,
    build_session_setup_params,
    merge_mcp_specs,
    resolve_system_prompt,
    validate_additional_directories,
    validate_prompt_capabilities,
)
from .session import checkpoint_data, plan_session, validate_checkpoint_identity
from .streaming import AcpNotificationMapper, AcpTurnRunner, AcpTurnState, classify_acp_error
from .support import PROTOCOL_VERSION, SUPPORTED_PROTOCOL_VERSIONS, json_safe, safe_error_message
from .transport import AcpLaunchSpec, AcpRpcError, AcpRpcProcess, build_launch

if TYPE_CHECKING:
    from ...runtime.supervision.active_turn import ActiveTurn
    from .harness import AcpHarness

_CLIENT_SESSION_METHODS = frozenset(
    {
        "fs/read_text_file",
        "fs/write_text_file",
        "session/request_permission",
        "elicitation/create",
    }
)


class AcpConnection:
    """Own one ACP agent subprocess and its active native session."""

    def __init__(self, config: AcpConfig, harness: AcpHarness) -> None:
        self.config = config
        self.harness = harness
        self.cwd: str | None = None
        self.session_id: str | None = None
        self.protocol_version = PROTOCOL_VERSION
        self.agent_capabilities: dict[str, Any] = {}
        self.agent_info: dict[str, Any] = {}
        self.auth_methods: list[Any] = []
        self.user_inputs_enabled = False
        self._context: HarnessContext | None = None
        self._rpc: AcpRpcProcess | None = None
        self._launch: AcpLaunchSpec | None = None
        self._setup_params: dict[str, Any] = {}
        self._instructions_fallback = ""
        self._session_roots: tuple[Path, ...] = ()
        self._session_title: str | None = None
        self._session_mode: str | None = None
        self._session_config_options: Any = None
        self._active_state: AcpTurnState | None = None
        self._active_emit: Emit | None = None
        self._mapper = AcpNotificationMapper()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def open(self, context: HarnessContext, checkpoint: Checkpoint | None) -> str:
        self._context = context
        if context.tools:
            raise ConfigurationError(
                "acp adapter does not support portable HostTools; use the ACP agent's own "
                "tools or configure portable MCP servers"
            )
        self.cwd = self._resolve_cwd(context)
        self.user_inputs_enabled = context.user_inputs is not None
        specs = merge_mcp_specs(self.config.mcp_servers, context.mcp_servers)
        launch = build_launch(self.config, cwd=self.cwd, context_env=context.env)
        self._launch = launch
        rpc = AcpRpcProcess(
            launch.command,
            cwd=launch.cwd,
            env=launch.env,
            request_timeout_s=self.config.request_timeout_s,
            close_timeout_s=self.config.close_timeout_s,
            on_notification=self._on_notification,
            on_request=self._on_request,
        )
        self._rpc = rpc
        try:
            await rpc.start()
            init_result = await rpc.request(
                "initialize", build_initialize_params(user_inputs=self.user_inputs_enabled)
            )
            self._process_initialize_result(init_result)
            await self._maybe_authenticate()
            self._prepare_session_setup(context, specs)
            session_id = await self._open_session(checkpoint, context)
        except (CheckpointError, ConfigurationError, HarnessTurnError):
            await self.close()
            raise
        except Exception as exc:
            await self.close()
            raise classify_acp_error(exc) from None
        except BaseException:
            await self.close()
            raise
        self.session_id = session_id
        return session_id

    async def close(self) -> None:
        self._active_state = None
        self._active_emit = None
        rpc = self._rpc
        self._rpc = None
        if rpc is not None:
            with suppress(Exception):
                await rpc.close()
        self.session_id = None

    def _resolve_cwd(self, context: HarnessContext) -> str:
        raw = self.config.cwd or context.workspace or "."
        try:
            path = Path(raw).expanduser().resolve()
        except OSError as exc:
            raise ConfigurationError(f"invalid acp cwd {raw!r}: {exc}") from None
        if not path.is_dir():
            raise ConfigurationError(f"acp cwd does not exist: {raw!r}")
        return str(path)

    # ------------------------------------------------------------------
    # Startup negotiation and session setup
    # ------------------------------------------------------------------

    def _process_initialize_result(self, result: Any) -> None:
        if not isinstance(result, Mapping):
            raise HarnessTurnError(
                "ACP initialize response must be an object",
                code="acp_protocol_error",
                category="protocol",
            )
        version = result.get("protocolVersion")
        if (
            isinstance(version, bool)
            or not isinstance(version, int)
            or version not in SUPPORTED_PROTOCOL_VERSIONS
        ):
            supported = ", ".join(str(item) for item in sorted(SUPPORTED_PROTOCOL_VERSIONS))
            raise HarnessTurnError(
                f"unsupported ACP protocol version from agent: {version!r}; supported: {supported}",
                code="acp_protocol_version_unsupported",
                category="protocol",
            )
        self.protocol_version = version
        raw_caps = result.get("agentCapabilities")
        self.agent_capabilities = dict(raw_caps) if isinstance(raw_caps, Mapping) else {}
        raw_info = result.get("agentInfo")
        self.agent_info = dict(raw_info) if isinstance(raw_info, Mapping) else {}
        raw_auth = result.get("authMethods")
        self.auth_methods = list(raw_auth) if isinstance(raw_auth, list) else []

    def _advertised_auth_ids(self) -> list[str]:
        ids: list[str] = []
        for method in self.auth_methods:
            if isinstance(method, Mapping):
                raw_id = method.get("id")
                if isinstance(raw_id, str) and raw_id:
                    ids.append(raw_id)
        return ids

    async def _maybe_authenticate(self) -> None:
        method_id = self.config.auth_method_id
        if method_id is None:
            return
        method = next(
            (
                item
                for item in self.auth_methods
                if isinstance(item, Mapping) and item.get("id") == method_id
            ),
            None,
        )
        if method is None:
            advertised = ", ".join(self._advertised_auth_ids()) or "none"
            raise ConfigurationError(
                f"unknown ACP auth method {method_id!r}; advertised methods: {advertised}"
            )
        if method.get("type") == "terminal":
            raise ConfigurationError(
                "ACP terminal authentication methods are not supported by this client; "
                "use an agent-handled auth method"
            )
        assert self._rpc is not None
        await self._rpc.request("authenticate", {"methodId": method_id})

    def _prepare_session_setup(
        self, context: HarnessContext, specs: tuple[Any, ...]
    ) -> None:
        assert self.cwd is not None
        mcp_servers = build_mcp_servers(specs, self.agent_capabilities)
        additional = validate_additional_directories(
            self.config.additional_directories, agent_capabilities=self.agent_capabilities
        )
        for directory in additional:
            if not Path(directory).is_dir():
                raise ConfigurationError(f"additional_directories path does not exist: {directory!r}")
        system_prompt, fallback = resolve_system_prompt(
            context.instructions,
            configured_mode=self.config.system_prompt_mode,
            agent_capabilities=self.agent_capabilities,
        )
        self._instructions_fallback = fallback
        self._setup_params = build_session_setup_params(
            cwd=self.cwd,
            mcp_servers=mcp_servers,
            additional_directories=additional,
            system_prompt=system_prompt,
        )
        roots = [Path(self.cwd), *(Path(item) for item in additional)]
        self._session_roots = tuple(root.resolve() for root in roots)

    async def _open_session(self, checkpoint: Checkpoint | None, context: HarnessContext) -> str:
        if (
            checkpoint is not None
            and context.resume_policy is not ResumePolicy.NEW
        ):
            validate_checkpoint_identity(
                checkpoint, cwd=self.cwd or "", agent_info=self.agent_info
            )
        plan = plan_session(
            checkpoint if context.resume_policy is not ResumePolicy.NEW else None,
            context.resume_policy,
            self.agent_capabilities,
        )
        if plan.action == "new":
            return await self._new_session()
        assert plan.session_id is not None
        method = "session/resume" if plan.action == "resume" else "session/load"
        params = {"sessionId": plan.session_id, **self._setup_params}
        try:
            assert self._rpc is not None
            result = await self._rpc.request(method, params)
        except AcpRpcError as exc:
            classified = classify_acp_error(exc)
            if classified.code == "acp_session_unavailable":
                if context.resume_policy is ResumePolicy.REQUIRE:
                    raise CheckpointError("ACP session is not available for resume") from None
                return await self._new_session()
            raise classified from None
        self._apply_session_result(result)
        return plan.session_id

    async def _new_session(self) -> str:
        assert self._rpc is not None
        try:
            result = await self._rpc.request("session/new", self._setup_params)
        except AcpRpcError as exc:
            classified = classify_acp_error(exc)
            if classified.code == "acp_auth_required":
                advertised = ", ".join(self._advertised_auth_ids()) or "none"
                raise HarnessTurnError(
                    f"ACP agent requires authentication before session/new; "
                    f"advertised auth methods: {advertised}; set auth_method_id",
                    code="acp_auth_required",
                    category="authentication",
                    details=dict(classified.details),
                ) from None
            raise classified from None
        if not isinstance(result, Mapping):
            raise HarnessTurnError(
                "ACP session/new response must be an object",
                code="acp_protocol_error",
                category="protocol",
            )
        session_id = result.get("sessionId")
        if not isinstance(session_id, str) or not session_id.strip():
            raise HarnessTurnError(
                "ACP session/new response is missing a non-empty sessionId",
                code="acp_protocol_error",
                category="protocol",
            )
        self._apply_session_result(result)
        return session_id

    def _apply_session_result(self, result: Any) -> None:
        if not isinstance(result, Mapping):
            return
        modes = result.get("modes")
        if isinstance(modes, Mapping):
            current = modes.get("currentModeId")
            if isinstance(current, str) and current:
                self._session_mode = current
        options = result.get("configOptions")
        if isinstance(options, list):
            self._session_config_options = json_safe(options)

    # ------------------------------------------------------------------
    # Turns and client requests
    # ------------------------------------------------------------------

    def attach_turn(self, state: AcpTurnState, emit: Emit) -> None:
        self._active_state = state
        self._active_emit = emit

    def detach_turn(self, state: AcpTurnState) -> None:
        if self._active_state is state:
            self._active_state = None
            self._active_emit = None

    def record_turn_fatal_error(self, error: HarnessTurnError) -> None:
        state = self._active_state
        if state is not None and state.fatal_error is None:
            state.fatal_error = error

    async def run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        if self.session_id is None or self._rpc is None:
            raise StateError("acp harness is not open")
        blocks = build_prompt_blocks(
            turn.content.content,
            instructions=self._instructions_fallback,
            cwd=self.cwd,
        )
        validate_prompt_capabilities(blocks, self.agent_capabilities)
        state = AcpTurnState(session_id=self.session_id)
        runner = AcpTurnRunner(
            self, state=state, turn=turn, emit=emit, blocks=blocks
        )
        return await runner.run()

    async def request(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
        use_default_timeout: bool = True,
    ) -> Any:
        rpc = self.require_rpc()
        return await rpc.request(
            method, params, timeout=timeout, use_default_timeout=use_default_timeout
        )

    async def notify(self, method: str, params: Mapping[str, Any] | None = None) -> None:
        rpc = self.require_rpc()
        await rpc.notify(method, params)

    def require_rpc(self) -> AcpRpcProcess:
        if self._rpc is None:
            raise AcpRpcError(-32000, "acp agent is not running")
        return self._rpc

    async def _on_notification(self, method: str, params: Mapping[str, Any]) -> None:
        try:
            if method == "session/update":
                await self._handle_session_update(dict(params))
            elif self._active_state is not None and self._active_emit is not None:
                await self._active_emit(
                    RawEvent(
                        harness="acp",
                        name=f"acp.{method}",
                        data=json_safe(dict(params)),
                    )
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._record_mapping_error(exc)

    async def _handle_session_update(self, params: dict[str, Any]) -> None:
        session_id = params.get("sessionId")
        update = params.get("update")
        if not isinstance(update, Mapping):
            return
        if self.session_id is not None and session_id != self.session_id:
            return
        self._absorb_session_metadata(update)
        state = self._active_state
        emit = self._active_emit
        if state is None or emit is None:
            return
        if session_id != state.session_id:
            return
        try:
            await self._mapper.handle_update(update, state, emit)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._record_mapping_error(exc)

    def _absorb_session_metadata(self, update: Mapping[str, Any]) -> None:
        kind = update.get("sessionUpdate")
        if kind == "session_info_update":
            title = update.get("title")
            if isinstance(title, str) and title.strip():
                self._session_title = title.strip()
        elif kind == "current_mode_update":
            current = update.get("currentModeId")
            if isinstance(current, str) and current:
                self._session_mode = current
        elif kind == "config_option_update":
            options = update.get("configOptions")
            if isinstance(options, list):
                self._session_config_options = json_safe(options)

    def _record_mapping_error(self, exc: BaseException) -> None:
        state = self._active_state
        if state is not None and state.fatal_error is None:
            state.fatal_error = HarnessTurnError(
                f"ACP notification could not be mapped: {safe_error_message(exc)}",
                code="acp_protocol_error",
                category="protocol",
            )

    async def _on_request(self, method: str, params: Mapping[str, Any]) -> Any:
        if method in _CLIENT_SESSION_METHODS:
            session_id = params.get("sessionId")
            if (
                isinstance(session_id, str)
                and self.session_id is not None
                and session_id != self.session_id
            ):
                raise AcpRpcError(-32002, "Resource not found", {"sessionId": session_id})
        if method == "session/request_permission":
            return await handle_permission_request(self, params)
        if method == "elicitation/create":
            return await handle_elicitation_request(self, params)
        if method == "fs/read_text_file":
            return await handle_read_text_file(self, dict(params))
        if method == "fs/write_text_file":
            return await handle_write_text_file(self, dict(params))
        raise AcpRpcError(-32601, f"unsupported ACP client method: {method}")

    # ------------------------------------------------------------------
    # Session controls and state accessors
    # ------------------------------------------------------------------

    async def delete_session(self) -> str:
        rpc = self.require_rpc()
        old_session = self.session_id
        if old_session is None:
            raise StateError("acp harness has no active session")
        session_caps = self.agent_capabilities.get("sessionCapabilities")
        caps = session_caps if isinstance(session_caps, Mapping) else {}
        if not isinstance(caps.get("delete"), Mapping):
            raise UnsupportedCapabilityError(
                "ACP agent does not advertise sessionCapabilities.delete"
            )
        try:
            await rpc.request("session/delete", {"sessionId": old_session})
        except AcpRpcError as exc:
            classified = classify_acp_error(exc)
            if classified.code != "acp_session_unavailable":
                raise classified from None
        new_session = await self._new_session()
        self.session_id = new_session
        self._session_title = None
        return new_session

    def checkpoint_data(self) -> dict[str, Any]:
        if self.cwd is None:
            return {}
        return checkpoint_data(cwd=self.cwd, agent_info=self.agent_info)

    def thread_metadata(self) -> ThreadMetadata | None:
        if self.session_id is None:
            return None
        extra: dict[str, Any] = {"protocol_version": self.protocol_version}
        if self.agent_info:
            extra["agent"] = {
                key: value
                for key, value in self.agent_info.items()
                if key in {"name", "title", "version"} and isinstance(value, str)
            }
        if self._session_mode:
            extra["mode"] = self._session_mode
        if self._session_config_options is not None:
            extra["config_options"] = self._session_config_options
        return ThreadMetadata(
            native_id=self.session_id,
            title=self._session_title,
            source="acp",
            cwd=self.cwd,
            extra=extra,
        )

    def session_roots(self) -> tuple[Path, ...]:
        if self._session_roots:
            return self._session_roots
        if self.cwd is None:
            return ()
        return (Path(self.cwd).resolve(),)

    @property
    def current_mode(self) -> str | None:
        return self._session_mode

    @property
    def current_context(self) -> HarnessContext:
        if self._context is None:
            raise StateError("acp harness is not open")
        return self._context


__all__ = ["AcpConnection"]
