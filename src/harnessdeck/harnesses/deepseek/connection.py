"""DeepSeek Harness SDK runtime, session, and interaction state manager."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Coroutine
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.harness.turn_aborted import TurnAborted
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.errors.system.state_error import StateError
from ...core.models.checkpoint import Checkpoint
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.emitter import Emit
from .config import DeepSeekConfig
from .interactions import DeepSeekApprovalBridge, make_user_question_handler
from .options import (
    McpPatchWorkspace,
    build_prompt_blocks,
    effective_route,
    merge_mcp_specs,
    resolve_dsh_home,
    resolve_patches,
    runtime_kwargs,
)
from .session import (
    checkpoint_data,
    plan_session,
    validate_checkpoint_identity,
)
from .streaming import DeepSeekTurnRunner, DeepSeekTurnState, classify_deepseek_error
from .support import load_deepseek_sdk

if TYPE_CHECKING:
    from ...runtime.supervision.active_turn import ActiveTurn
    from .harness import DeepSeekHarness

T = TypeVar("T")


class DeepSeekConnection:
    """Own one DeepSeekHarness SDK runtime and its native Session."""

    def __init__(self, config: DeepSeekConfig, harness: DeepSeekHarness) -> None:
        self.config = config
        self.harness = harness
        self.sdk: dict[str, Any] | None = None
        self.sdk_version = ""
        self.loop: asyncio.AbstractEventLoop | None = None
        self.cwd: str | None = None
        self.dsh_home: str | None = None
        self.profile: str = config.profile
        self.patches: tuple[str, ...] = ()
        self.provider: str = ""
        self.model: str = ""
        self.effort: str | None = None
        self.max_tokens: int | None = None
        self.native_session_id: str | None = None
        self.active_state: DeepSeekTurnState | None = None
        self._context: HarnessContext | None = None
        self._runtime: Any = None
        self._session: Any = None
        self._approval_bridge: DeepSeekApprovalBridge | None = None
        self._mcp_workspace = McpPatchWorkspace()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def open(self, context: HarnessContext, checkpoint: Checkpoint | None) -> str | None:
        self._context = context
        self.loop = asyncio.get_running_loop()
        if context.tools:
            raise ConfigurationError(
                "deepseek adapter does not support portable HostTools; configure tools "
                "through the DSH profile/patches or portable MCP servers"
            )
        cwd = self._resolve_cwd(context)
        self.cwd = cwd
        dsh_home = resolve_dsh_home(self.config, context)
        self.dsh_home = dsh_home
        self.profile = self.config.profile
        specs = merge_mcp_specs(self.config.mcp_servers, context.mcp_servers)
        plan = plan_session(checkpoint, context.resume_policy)
        if checkpoint is not None:
            validate_checkpoint_identity(
                checkpoint, dsh_home=dsh_home, profile=self.profile
            )
        provider, model, effort, max_tokens = effective_route(
            self.config,
            checkpoint_data=checkpoint.data if checkpoint is not None else None,
        )
        self.provider = provider
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        sdk = load_deepseek_sdk()
        self.sdk = sdk
        self.sdk_version = str(sdk["version"])
        patches = resolve_patches(
            self._mcp_workspace,
            profile=self.profile,
            user_patches=self.config.patches,
            specs=specs,
        )
        self.patches = patches
        kwargs = runtime_kwargs(
            self.config,
            context,
            cwd=cwd,
            dsh_home=dsh_home,
            provider=provider,
            model=model,
            reasoning_effort=effort,
            max_tokens=max_tokens,
            patches=patches,
        )
        if self.config.user_questions:
            kwargs["on_user_question"] = make_user_question_handler(self)
        runtime = sdk["DeepSeekHarness"](sdk["DeepSeekHarnessConfig"](**kwargs))
        self._runtime = runtime
        try:
            await asyncio.to_thread(runtime.start)
            bridge = DeepSeekApprovalBridge(self, sdk)
            bridge.start(runtime.client)
            self._approval_bridge = bridge
            session_id = await self._open_session(plan, context)
        except (CheckpointError, ConfigurationError, HarnessTurnError):
            await self.close()
            raise
        except Exception as exc:
            await self.close()
            raise classify_deepseek_error(exc, self.sdk) from None
        except BaseException:
            await self.close()
            raise
        self.native_session_id = session_id
        return session_id

    async def _open_session(self, plan: Any, context: HarnessContext) -> str:
        runtime = self._runtime
        if runtime is None:  # pragma: no cover - guarded by open
            raise StateError("deepseek harness is not open")
        if plan.action == "start":
            session = runtime.start_session(plan.session_id)
            self._session = session
            return str(session.id)
        try:
            session = await asyncio.to_thread(runtime.resume_session, plan.session_id)
        except Exception as exc:
            classified = classify_deepseek_error(exc, self.sdk)
            if classified.code == "deepseek_session_unavailable":
                if context.resume_policy is ResumePolicy.REQUIRE:
                    raise CheckpointError("deepseek session is not available for resume") from None
                fallback_id = f"session-{uuid.uuid4().hex}"
                session = runtime.start_session(fallback_id)
                self._session = session
                return str(session.id)
            raise classified from None
        self._session = session
        return str(session.id)

    async def close(self) -> None:
        self.active_state = None
        self._session = None
        runtime = self._runtime
        self._runtime = None
        if runtime is not None:
            with suppress(Exception):
                await asyncio.to_thread(runtime.close)
        bridge = self._approval_bridge
        self._approval_bridge = None
        if bridge is not None:
            with suppress(Exception):
                bridge.stop()
        self._mcp_workspace.cleanup()

    # ------------------------------------------------------------------
    # Turns
    # ------------------------------------------------------------------

    async def run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        if self._session is None or self.sdk is None:
            raise HarnessTurnError(
                "deepseek harness is not open", code="not_started", category="harness"
            )
        context = self.current_context
        blocks = build_prompt_blocks(
            turn.content.content, instructions=context.instructions, cwd=self.cwd
        )
        state = DeepSeekTurnState(
            session_id=str(getattr(self._session, "id", "") or ""),
            provider=self.provider,
            model=self.model,
            effort=self.effort,
        )
        self.active_state = state
        try:
            runner = DeepSeekTurnRunner(
                self,
                session=self._session,
                state=state,
                turn=turn,
                emit=emit,
                blocks=blocks,
            )
            return await runner.run()
        finally:
            if self.active_state is state:
                self.active_state = None

    def record_turn_fatal_error(self, error: HarnessTurnError) -> None:
        state = self.active_state
        if state is not None and state.fatal_error is None:
            state.fatal_error = error

    def call_on_loop(self, coro: Coroutine[Any, Any, T]) -> T:
        loop = self.loop
        if loop is None or loop.is_closed():
            raise StateError("deepseek harness event loop is not available")
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return future.result()

    # ------------------------------------------------------------------
    # State accessors
    # ------------------------------------------------------------------

    @property
    def current_context(self) -> HarnessContext:
        if self._context is None:
            raise StateError("deepseek harness is not open")
        return self._context

    def checkpoint_data(self) -> dict[str, Any]:
        return checkpoint_data(
            dsh_home=self.dsh_home or "",
            profile=self.profile,
            provider=self.provider,
            model=self.model,
            reasoning_effort=self.effort,
            max_tokens=self.max_tokens,
            cwd=self.cwd or "",
        )

    def _resolve_cwd(self, context: HarnessContext) -> str:
        raw = self.config.cwd or context.workspace or "."
        try:
            path = Path(raw).expanduser().resolve()
        except OSError as exc:
            raise ConfigurationError(f"invalid deepseek cwd {raw!r}: {exc}") from None
        if not path.is_dir():
            raise ConfigurationError(f"deepseek cwd does not exist: {raw!r}")
        return str(path)


__all__ = ["DeepSeekConnection"]
