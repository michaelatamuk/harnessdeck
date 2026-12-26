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
from ...core.errors.harness.turn_aborted import TurnAborted
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.harness_input import HarnessInput
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.active_turn import ActiveTurn
from ...runtime.supervision.base_harness import BaseHarness
from ...runtime.supervision.emitter import Emit
from .config import OpenJiuwenConfig, normalize_checkpoint_db_path
from .mcp.mcp_registrar import McpServerRegistrar
from .metadata import OPENJIUWEN_HARNESS_INFO
from .streaming.tool_rail import make_tool_rail
from .streaming.turn_mapper import OpenJiuwenTurnMapper
from .streaming.turn_state import OpenJiuwenTurnState
from .support.constants import DEFAULT_CHECKPOINT_DB, DEFAULT_SYSTEM_PROMPT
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
        sdk = load_openjiuwen_sdk()
        self._sdk = sdk
        await OpenJiuwenRunnerLease.acquire()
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
            await self._agent.register_rail(make_tool_rail(sdk))
            self._checkpointer = await self._create_checkpointer(sdk, db_path)
            self._resolved_checkpoint_db = db_path
            session_id = None
            if resume_checkpoint is not None and resume_checkpoint.native_session_id:
                session_id = resume_checkpoint.native_session_id
            if not session_id:
                session_id = self._config.session_id or f"harnessdeck-{uuid.uuid4().hex[:16]}"
            self._session_id = session_id
            self._mcp = McpServerRegistrar(sdk, self._agent.ability_manager)
            await self._mcp.mount_all(self._config.mcp_servers)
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
                saved = normalize_checkpoint_db_path(raw_saved)
        if configured is not None:
            if saved is not None and saved != configured:
                raise CheckpointError(
                    "checkpoint was created with a different checkpoint_db_path"
                )
            return configured
        if saved is not None:
            return str(saved)
        return normalize_checkpoint_db_path(str(DEFAULT_CHECKPOINT_DB))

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
                f"failed to initialize openjiuwen checkpoint store: {safe_error_message(exc)}",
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
            or DEFAULT_SYSTEM_PROMPT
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

    async def _cleanup_open_failure(self) -> None:
        if self._mcp is not None:
            with suppress(Exception):
                await self._mcp.unmount_all()
            self._mcp = None
        self._agent = None
        self._session_id = None
        self._steering_queue = None
        self._checkpointer = None
        self._resolved_checkpoint_db = None
        if self._lease_held:
            self._lease_held = False
            with suppress(Exception):
                await OpenJiuwenRunnerLease.release()

    async def _close(self) -> None:
        try:
            if self._mcp is not None:
                with suppress(Exception):
                    await self._mcp.unmount_all()
            self._mcp = None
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
                await OpenJiuwenRunnerLease.release()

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

        state = OpenJiuwenTurnState()
        mapper = OpenJiuwenTurnMapper(model_name=self._config.model_name)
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
                    await mapper.handle_chunk(chunk, state, emit)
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
                safe_error_message(exc),
                code="openjiuwen_runtime_error",
                category="harness",
                details={"exception_type": type(exc).__name__},
            ) from None
        finally:
            if not abort_waiter.done():
                abort_waiter.cancel()
                with suppress(asyncio.CancelledError):
                    await abort_waiter

        self._clear_steering()
        return await mapper.finalize(state, emit)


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
