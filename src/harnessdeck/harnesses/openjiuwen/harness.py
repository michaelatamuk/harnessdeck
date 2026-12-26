"""HarnessDeck adapter implementation over one openJiuwen ReActAgent session."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.enums.operations.abort_mode import AbortMode
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.errors.system.state_error import StateError
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.harness_input import HarnessInput
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.active_turn import ActiveTurn
from ...runtime.supervision.base_harness import BaseHarness
from ...runtime.supervision.emitter import Emit
from .checkpoint.paths import checkpoint_db_fingerprint, resolve_checkpoint_db_path
from .checkpoint.pool import OpenJiuwenCheckpointerPool
from .checkpoint.store import validate_checkpoint_store
from .config import OpenJiuwenConfig
from .mcp.mcp_registrar import McpServerRegistrar
from .metadata import OPENJIUWEN_HARNESS_INFO
from .streaming.rails import (
    OpenJiuwenToolStreamState,
    make_tool_policy_rail,
    make_tool_rail,
)
from .streaming.turn_runner import OpenJiuwenTurnRunner
from .support.constants import (
    CHECKPOINT_STORE_KIND,
    DEFAULT_SYSTEM_PROMPT,
)
from .support.host_tools import to_native_tool
from .support.runner_lease import OpenJiuwenRunnerLease
from .support.sdk import load_openjiuwen_sdk
from .support.serialization import safe_error_message


class OpenJiuwenHarness(BaseHarness):
    """HarnessDeck adapter over one openJiuwen ReActAgent session."""

    info = OPENJIUWEN_HARNESS_INFO

    def __init__(self, config: OpenJiuwenConfig) -> None:
        super().__init__(event_buffer_capacity=config.event_buffer_capacity)
        self._config = config
        self._sdk: dict[str, Any] | None = None
        self._agent: Any = None
        self._session_id: str | None = None
        self._lease_held = False
        self._steering_queue: asyncio.Queue[str] | None = None
        self._mcp: McpServerRegistrar | None = None
        self._checkpointer: Any = None
        self._resolved_checkpoint_db: str | None = None
        self._sys_operation_id: str | None = None
        self._model_name = config.model_name
        self._tool_stream_state = OpenJiuwenToolStreamState()

    @property
    def agent(self) -> Any:
        """The live openJiuwen agent while the cycle is open, else ``None``."""

        return self._agent

    @property
    def current_model(self) -> str:
        """Model used for the next turn (may change through ``set_model``)."""

        return self._model_name

    # ------------------------------------------------------------------
    # Lifecycle hooks
    # ------------------------------------------------------------------

    async def _open(self, context: HarnessContext) -> str:
        resume_checkpoint = self.validate_checkpoint(context, self.info)
        db_path = resolve_checkpoint_db_path(self._config.checkpoint_db_path, resume_checkpoint)
        session_id = (
            resume_checkpoint.native_session_id
            if resume_checkpoint is not None and resume_checkpoint.native_session_id
            else None
        )
        if resume_checkpoint is not None and context.resume_policy is ResumePolicy.REQUIRE:
            if not session_id:
                raise CheckpointError("checkpoint does not contain a native_session_id")
            validate_checkpoint_store(db_path, session_id=session_id, agent_id=context.agent_id)
        elif resume_checkpoint is not None and session_id is not None:
            try:
                validate_checkpoint_store(db_path, session_id=session_id, agent_id=context.agent_id)
            except CheckpointError:
                session_id = None
        if not session_id:
            session_id = self._config.session_id or f"harnessdeck-{uuid.uuid4().hex[:16]}"

        # Apply openJiuwen log routing before importing heavy SDK modules: some
        # modules emit registration logs at import time.
        await OpenJiuwenRunnerLease.acquire(
            console_logs=self._config.console_logs, log_dir=self._config.log_dir
        )
        self._lease_held = True
        try:
            sdk = load_openjiuwen_sdk()
            self._sdk = sdk
            self._model_name = self._resume_model(resume_checkpoint) or self._config.model_name
            self._prepare_skill_sys_operation(sdk)
            self._agent = self._build_agent(context, sdk, model_name=self._model_name)
            self._steering_queue = asyncio.Queue()
            self._register_tools(sdk, context)
            await self._register_skills(sdk)
            self._tool_stream_state = OpenJiuwenToolStreamState()
            await self._agent.register_rail(make_tool_rail(sdk, self._tool_stream_state))
            if self._config.require_tool_approval or self._config.allowed_tools is not None:
                await self._agent.register_rail(
                    make_tool_policy_rail(
                        sdk,
                        self._tool_stream_state,
                        harness=self,
                        require_approval=self._config.require_tool_approval,
                        allowed_tools=self._config.allowed_tools,
                    )
                )
            for rail in self._config.rails:
                await self._agent.register_rail(rail)
            self._checkpointer = await self._create_checkpointer(sdk, db_path)
            self._resolved_checkpoint_db = db_path
            self._session_id = session_id
            self._mcp = McpServerRegistrar(sdk, self._agent.ability_manager)
            await self._mcp.mount_all(self._merged_mcp_servers(context))
            return session_id
        except Exception:
            await self._cleanup_open_failure()
            raise

    def _register_tools(self, sdk: dict[str, Any], context: HarnessContext) -> None:
        native_tools = [to_native_tool(sdk, tool) for tool in context.tools]
        all_tools = [*native_tools, *self._config.tools]
        names: set[str] = set()
        for tool in all_tools:
            card = getattr(tool, "card", None)
            tool_name = getattr(card, "name", None)
            if not isinstance(tool_name, str) or not tool_name.strip():
                raise ConfigurationError("each openjiuwen tool card must have a non-empty name")
            normalized = tool_name.strip().lower()
            if normalized in names:
                raise ConfigurationError(f"duplicate openjiuwen tool name: {tool_name!r}")
            names.add(normalized)
            ability_manager = self._agent.ability_manager
            if hasattr(ability_manager, "add_ability"):
                ability_manager.add_ability(card, tool)
            else:  # pragma: no cover - compatibility with older SDK snapshots
                ability_manager.add(card)

    def _prepare_skill_sys_operation(self, sdk: dict[str, Any]) -> None:
        if not self._config.skills:
            return
        op_id = f"harnessdeck-skills-{uuid.uuid4().hex[:16]}"
        try:
            card = sdk["SysOperationCard"](
                id=op_id,
                mode=sdk["OperationMode"].LOCAL,
                work_config=sdk["LocalWorkConfig"](),
            )
            result = sdk["Runner"].resource_mgr.add_sys_operation(card)
        except Exception as exc:
            raise ConfigurationError(
                f"failed to register openjiuwen skill system operation: {safe_error_message(exc)}"
            ) from None
        is_ok = getattr(result, "is_ok", None)
        if callable(is_ok) and not is_ok():
            raise ConfigurationError("failed to register openjiuwen skill system operation")
        self._sys_operation_id = op_id

    def _resolve_skill_paths(self) -> tuple[str, ...]:
        resolved: list[str] = []
        for raw in self._config.skills:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = Path.cwd() / path
            try:
                path = path.resolve()
            except OSError as exc:
                raise ConfigurationError(f"invalid openjiuwen skill path {raw!r}: {exc}") from None
            if path.is_file():
                if path.name.lower() != "skill.md":
                    raise ConfigurationError(
                        f"openjiuwen skill file must be named SKILL.md: {raw!r}"
                    )
            elif path.is_dir():
                if not self._directory_has_skill(path):
                    raise ConfigurationError(
                        f"openjiuwen skill directory has no SKILL.md: {raw!r}"
                    )
            else:
                raise ConfigurationError(f"openjiuwen skill path does not exist: {raw!r}")
            resolved.append(str(path))
        return tuple(resolved)

    @staticmethod
    def _directory_has_skill(path: Path) -> bool:
        try:
            entries = list(path.iterdir())
        except OSError:
            return False
        if any(entry.is_file() and entry.name.lower() == "skill.md" for entry in entries):
            return True
        for entry in entries:
            if not entry.is_dir():
                continue
            try:
                if any(child.is_file() and child.name.lower() == "skill.md" for child in entry.iterdir()):
                    return True
            except OSError:
                continue
        return False

    async def _register_skills(self, sdk: dict[str, Any]) -> None:
        if not self._config.skills:
            return
        paths = self._resolve_skill_paths()
        try:
            await self._agent.register_skill(list(paths))
            cards = sdk["Runner"].resource_mgr.get_sys_op_tool_cards(
                sys_operation_id=self._sys_operation_id,
                operation_name="fs",
                tool_name="read_file",
            )
            for card in cards if isinstance(cards, (list, tuple)) else [cards]:
                if card is not None:
                    self._agent.ability_manager.add(card)
        except ConfigurationError:
            raise
        except Exception as exc:
            raise ConfigurationError(
                f"failed to register openjiuwen skills: {safe_error_message(exc)}"
            ) from None

    def _release_skill_sys_operation(self) -> None:
        op_id = self._sys_operation_id
        sdk = self._sdk
        self._sys_operation_id = None
        if op_id is not None and sdk is not None:
            with suppress(Exception):
                sdk["Runner"].resource_mgr.remove_sys_operation(op_id)

    def _merged_mcp_servers(self, context: HarnessContext) -> tuple[Any, ...]:
        entries = [*self._config.mcp_servers, *context.mcp_servers]
        names: set[str] = set()
        for entry in entries:
            server_name = getattr(entry, "name", None) or getattr(entry, "server_name", None)
            if not isinstance(server_name, str):
                continue
            normalized = server_name.strip().lower()
            if normalized in names:
                raise ConfigurationError(f"duplicate MCP server name: {server_name!r}")
            names.add(normalized)
        return tuple(entries)

    def _resume_model(self, resume_checkpoint: Any) -> str | None:
        if resume_checkpoint is None:
            return None
        saved = resume_checkpoint.data.get("model")
        if isinstance(saved, str) and any(option.id == saved for option in self._config.models):
            return saved
        return None

    async def _create_checkpointer(self, sdk: dict[str, Any], db_path: str) -> Any:
        try:
            return await OpenJiuwenCheckpointerPool.acquire(sdk, db_path)
        except ModuleNotFoundError:  # pragma: no cover - optional extra installs aiosqlite
            raise HarnessTurnError(
                "the openjiuwen checkpoint store requires aiosqlite; install "
                "`pip install 'harnessdeck[openjiuwen]'`",
                code="dependency_missing",
                category="configuration",
            ) from None
        except Exception as exc:
            raise HarnessTurnError(
                f"failed to initialize openjiuwen checkpoint store: {safe_error_message(exc)}",
                code="openjiuwen_checkpoint_init_failed",
                category="configuration",
            ) from None

    def _checkpoint_data(self) -> Mapping[str, Any]:
        if self._resolved_checkpoint_db is None:
            return {}
        return {
            "checkpoint_store": CHECKPOINT_STORE_KIND,
            "checkpoint_store_fingerprint": checkpoint_db_fingerprint(self._resolved_checkpoint_db),
            "model": self._model_name,
        }

    def _build_agent(self, context: HarnessContext, sdk: dict[str, Any], *, model_name: str) -> Any:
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
            or DEFAULT_SYSTEM_PROMPT
        )
        react_config = sdk["ReActAgentConfig"]()
        if config.custom_headers:
            react_config.configure_custom_headers(dict(config.custom_headers))
        react_config.configure_model_client(
            provider=config.model_provider,
            api_key=config.api_key or "",
            api_base=config.api_base or "",
            model_name=model_name,
            verify_ssl=config.verify_ssl,
        )
        client_config = getattr(react_config, "model_client_config", None)
        if config.ssl_cert is not None:
            if client_config is None or not hasattr(client_config, "ssl_cert"):
                raise ConfigurationError("this openjiuwen version does not support ssl_cert")
            client_config.ssl_cert = config.ssl_cert
        if config.temperature is not None or config.top_p is not None or config.max_tokens is not None:
            react_config.model_config_obj = sdk["ModelRequestConfig"](
                model_name=model_name,
                temperature=config.temperature,
                top_p=config.top_p,
                max_tokens=config.max_tokens,
            )
        react_config.configure_prompt_template([{"role": "system", "content": system_prompt}])
        react_config.configure_max_iterations(config.max_iterations)
        if self._sys_operation_id is not None:
            react_config.sys_operation_id = self._sys_operation_id
        agent.configure(react_config)
        return agent

    async def _cleanup_open_failure(self) -> None:
        if self._mcp is not None:
            with suppress(Exception):
                await self._mcp.unmount_all()
            self._mcp = None
        self._release_skill_sys_operation()
        await self._release_checkpointer()
        self._agent = None
        self._session_id = None
        self._steering_queue = None
        if self._lease_held:
            self._lease_held = False
            with suppress(Exception):
                await OpenJiuwenRunnerLease.release()

    async def _release_checkpointer(self) -> None:
        checkpointer = self._checkpointer
        db_path = self._resolved_checkpoint_db
        self._checkpointer = None
        self._resolved_checkpoint_db = None
        if checkpointer is not None and db_path is not None:
            with suppress(Exception):
                await OpenJiuwenCheckpointerPool.release(db_path, checkpointer)

    async def _close(self) -> None:
        try:
            if self._mcp is not None:
                with suppress(Exception):
                    await self._mcp.unmount_all()
            self._mcp = None
        finally:
            # Do not clear the openJiuwen session: its persistent checkpointer
            # is the resume source for a future harness cycle.
            self._release_skill_sys_operation()
            await self._release_checkpointer()
            self._agent = None
            self._session_id = None
            self._steering_queue = None
        if self._lease_held:
            self._lease_held = False
            with suppress(Exception):
                await OpenJiuwenRunnerLease.release()

    # ------------------------------------------------------------------
    # Turn hooks
    # ------------------------------------------------------------------

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        agent = self._agent
        sdk = self._sdk
        session_id = self._session_id
        steering_queue = self._steering_queue
        if agent is None or sdk is None or session_id is None:  # pragma: no cover - guarded by base
            raise HarnessTurnError("openjiuwen harness is not open", code="not_started")
        if steering_queue is None:  # pragma: no cover - guarded by _open
            raise HarnessTurnError("openjiuwen steering queue is not initialized", code="not_started")

        runner = OpenJiuwenTurnRunner(
            sdk=sdk,
            agent=agent,
            session_id=session_id,
            steering_queue=steering_queue,
            checkpointer=self._checkpointer,
            model_name=self._model_name,
            approve=self.request_approval,
            ask_user=self.request_user_input,
        )
        return await runner.run(turn, emit)

    async def _steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        queue = self._steering_queue
        if queue is None:
            raise HarnessTurnError("openjiuwen steering queue is not initialized", code="not_started")
        # openJiuwen injects queued steering as a [STEERING] user message before
        # its next model call in the same ReAct loop (and continues the loop if
        # the model had otherwise finished while steering was pending).
        queue.put_nowait(content.text())

    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None:
        # The turn runner races the agent stream against this event, cancels
        # the stream task, and lets openJiuwen's cancellation hooks save context.
        turn.abort_mode = mode
        turn.abort_event.set()

    # ------------------------------------------------------------------
    # Model controls
    # ------------------------------------------------------------------

    async def _list_models(self) -> tuple[ModelOption, ...]:
        return self._config.models

    async def _apply_model(self, selection: ModelSelection) -> None:
        if selection.effort is not None:
            raise ConfigurationError("openjiuwen adapter does not support reasoning effort selection")
        options = {option.id: option for option in self._config.models}
        target = selection.model or self._model_name
        if target not in options:
            raise ConfigurationError(f"unknown openjiuwen model {target!r}")
        agent = self._agent
        sdk = self._sdk
        if agent is None or sdk is None:
            raise StateError("openjiuwen harness is not open")
        if target == self._model_name:
            return
        react_config = getattr(agent, "config", None)
        client_config = getattr(react_config, "model_client_config", None)
        current_model_config = getattr(react_config, "model_config_obj", None)
        if client_config is None or current_model_config is None:
            raise HarnessTurnError(
                "openjiuwen model configuration is unavailable",
                code="openjiuwen_model_unavailable",
                category="configuration",
            )
        updated_model_config = current_model_config.model_copy(update={"model_name": target})
        model = sdk["Model"](model_client_config=client_config, model_config=updated_model_config)
        agent.set_llm(model)
        self._model_name = target
