"""Codex app-server process, session state, and collaborator wiring."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.errors.system.state_error import StateError
from ...core.models.checkpoint import Checkpoint
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.harness.thread_metadata import ThreadMetadata
from ...core.models.model.model_option import ModelOption
from ...core.models.tools.host_tool import HostTool
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.emitter import Emit
from .app_server import launcher
from .app_server.rpc import CodexRpcError, CodexRpcProcess
from .config import CodexConfig
from .model_controls import CodexModelController
from .options import build_dynamic_tool_specs, build_tool_registry
from .requests import CodexRequestRouter, start_external_login
from .session import plan_session, restore_checkpoint_settings
from .session.thread_controller import CodexThreadController
from .streaming.error_classifier import classify_codex_error
from .streaming.turn_binding import CodexTurnBinding
from .streaming.turn_controller import CodexTurnController
from .support.constants import ADAPTER_VERSION, CODEX_CLIENT_NAME, CODEX_CLIENT_TITLE
from .support.serialization import json_safe
from .support.versions import check_minimum_version

if TYPE_CHECKING:
    from ...core.models.harness.harness_input import HarnessInput
    from ...runtime.supervision.active_turn import ActiveTurn
    from .harness import CodexHarness


class CodexConnection:
    """Own one Codex app-server process and coordinate its collaborators."""

    def __init__(self, config: CodexConfig, harness: CodexHarness) -> None:
        self.config = config
        self.harness = harness
        self.cwd: str | None = None
        self.model: str | None = config.model
        self.effort: str | None = config.effort
        self.thread_id: str | None = None
        self.thread_model: str | None = None
        self.forked_from: str | None = None
        self.codex_version: str | None = None
        self.server_info: dict[str, Any] = {}
        self.native_metadata: ThreadMetadata | None = None
        self.tools: dict[str, HostTool] = {}
        self.cached_models: tuple[ModelOption, ...] | None = None
        self.default_model: str | None = None
        self.last_usage_total: tuple[int, int, int] | None = None
        self._context: HarnessContext | None = None
        self._rpc: CodexRpcProcess | None = None
        self._router = CodexRequestRouter(self)
        self._active_binding: CodexTurnBinding | None = None
        self._binding_ready = asyncio.Event()
        self._thread_ready = False
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self.threads = CodexThreadController(self)
        self.turns = CodexTurnController(self)
        self.models = CodexModelController(self)

    # ------------------------------------------------------------------
    # State accessors
    # ------------------------------------------------------------------

    @property
    def active_binding(self) -> CodexTurnBinding | None:
        return self._active_binding

    @property
    def current_context(self) -> HarnessContext:
        if self._context is None:
            raise StateError("codex harness is not open")
        return self._context

    def require_rpc(self) -> CodexRpcProcess:
        rpc = self._rpc
        if rpc is None or not rpc.running:
            raise HarnessTurnError(
                "codex app-server is not running", code="codex_unavailable", category="harness"
            )
        return rpc

    def idle_rpc(self) -> CodexRpcProcess | None:
        rpc = self._rpc
        if rpc is None or not rpc.running or not self._thread_ready:
            return None
        return rpc

    def take_rpc(self) -> CodexRpcProcess | None:
        rpc = self._rpc
        self._rpc = None
        return rpc

    def mark_thread_ready(self) -> None:
        self._thread_ready = True

    def mark_thread_not_ready(self) -> None:
        self._thread_ready = False

    def activate_binding(self, binding: CodexTurnBinding) -> None:
        self._active_binding = binding
        self._binding_ready.clear()

    def mark_binding_ready(self) -> None:
        self._binding_ready.set()

    def clear_binding(self, binding: CodexTurnBinding) -> None:
        if self._active_binding is binding:
            self._active_binding = None
            self._binding_ready.clear()

    async def wait_binding_ready(self) -> None:
        await self._binding_ready.wait()

    def track_background_task(self, task: asyncio.Task[Any]) -> None:
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def open(self, context: HarnessContext, checkpoint: Checkpoint | None) -> str | None:
        self._context = context
        cwd = self.resolve_cwd(context)
        self.cwd = cwd
        if self.config.codex_home is not None:
            try:
                Path(self.config.codex_home).mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise ConfigurationError(
                    f"invalid codex_home {self.config.codex_home!r}: {type(exc).__name__}"
                ) from None
        plan = plan_session(self.config, checkpoint, context.resume_policy)
        if checkpoint is not None:
            self.model, self.effort = restore_checkpoint_settings(
                self.config,
                checkpoint.data,
                model=self.model,
                effort=self.effort,
            )
        self.tools = build_tool_registry(context.tools)
        build_dynamic_tool_specs(context.tools)
        try:
            await self._start_process(context, cwd)
            result = await self.threads.run_action(
                plan.action, plan.source_thread_id, context
            )
            self.threads.apply_result(
                result,
                source_id=plan.source_thread_id,
                forked=plan.action == "fork",
            )
            await self.threads.apply_name()
        except BaseException:
            await self._disconnect_rpc()
            raise
        return self.thread_id

    async def ensure_ready(self, context: HarnessContext) -> None:
        """Ensure a live app-server process and attached thread for the next turn."""

        rpc = self._rpc
        if rpc is not None and rpc.running and self._thread_ready and self.thread_id:
            return
        await self._disconnect_rpc()
        cwd = self.cwd or self.resolve_cwd(context)
        self.cwd = cwd
        await self._start_process(context, cwd)
        action = "resume" if self.thread_id is not None else "start"
        source = self.thread_id
        try:
            result = await self.threads.run_action(action, source, context)
            self.threads.apply_result(
                result,
                source_id=source if action == "resume" else None,
                forked=False,
            )
        except BaseException:
            await self._disconnect_rpc()
            raise

    async def close(self) -> None:
        self._thread_ready = False
        self._binding_ready.clear()
        binding = self._active_binding
        self._active_binding = None
        if binding is not None:
            binding.push_closed(-32002, "codex app-server closed")
        await self._cancel_background_tasks()
        rpc = self._rpc
        self._rpc = None
        if rpc is not None:
            with suppress(Exception):
                await rpc.close()

    async def delete_session(self, context: HarnessContext) -> str:
        await self.ensure_ready(context)
        old = self.thread_id
        if old and self.config.ephemeral:
            # Ephemeral threads live only in the app-server process and reject
            # thread/delete; tear down the single-thread process to drop it.
            await self._disconnect_rpc()
            await self._start_process(context, self.cwd or self.resolve_cwd(context))
        elif old:
            rpc = self.require_rpc()
            try:
                await rpc.request("thread/delete", {"threadId": old})
            except CodexRpcError as exc:
                classified = classify_codex_error(exc)
                if classified.code != "codex_thread_unavailable":
                    raise classified from None
        self.thread_id = None
        self.thread_model = None
        self.forked_from = None
        self._thread_ready = False
        self.model = self.config.model
        self.effort = self.config.effort
        self.last_usage_total = None
        result = await self.threads.run_action("start", None, context)
        self.threads.apply_result(result, forked=False)
        await self.threads.apply_name()
        return str(self.thread_id)

    # ------------------------------------------------------------------
    # Process lifecycle
    # ------------------------------------------------------------------

    async def _start_process(self, context: HarnessContext, cwd: str) -> None:
        launch = launcher.build_launch(self.config, cwd=cwd, context_env=context.env)
        rpc = CodexRpcProcess(
            launch.command,
            cwd=launch.cwd,
            env=launch.env,
            request_timeout_s=self.config.request_timeout_s,
            close_timeout_s=self.config.close_timeout_s,
            on_notification=self._on_notification,
            on_request=self._on_request,
            on_closed=self._on_closed,
        )
        try:
            await rpc.start()
        except FileNotFoundError:
            raise HarnessTurnError(
                f"codex executable not found: {self.config.codex_bin!r}",
                code="codex_unavailable",
                category="startup",
            ) from None
        except OSError as exc:
            raise HarnessTurnError(
                f"could not start codex app-server: {type(exc).__name__}",
                code="codex_unavailable",
                category="startup",
            ) from None
        self._rpc = rpc
        try:
            info = await rpc.initialize(
                client_name=CODEX_CLIENT_NAME,
                client_title=CODEX_CLIENT_TITLE,
                client_version=ADAPTER_VERSION,
                capabilities={"experimentalApi": True},
            )
            user_agent = info.get("userAgent")
            self.codex_version = check_minimum_version(
                user_agent if isinstance(user_agent, str) else ""
            )
            await start_external_login(rpc, self.config)
        except HarnessTurnError:
            await self.abort_rpc(rpc)
            self._rpc = None
            raise
        except CodexRpcError as exc:
            await self.abort_rpc(rpc)
            self._rpc = None
            raise classify_codex_error(exc) from None
        self.server_info = dict(json_safe(info))

    async def _disconnect_rpc(self) -> None:
        rpc = self.take_rpc()
        self._thread_ready = False
        if rpc is not None:
            with suppress(Exception):
                await rpc.close()

    @staticmethod
    async def abort_rpc(rpc: CodexRpcProcess) -> None:
        with suppress(Exception):
            await rpc.abort()

    async def _cancel_background_tasks(self) -> None:
        tasks = list(self._background_tasks)
        self._background_tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    # ------------------------------------------------------------------
    # Transport callbacks
    # ------------------------------------------------------------------

    async def _on_notification(self, method: str, params: Mapping[str, Any]) -> None:
        if method == "thread/name/updated":
            self.threads.apply_name_notification(params)
        binding = self._active_binding
        if binding is None:
            return
        thread_id = _thread_id_from(method, params)
        if thread_id is not None and self.thread_id is not None and thread_id != self.thread_id:
            return
        binding.push(method, params)

    async def _on_request(self, method: str, params: Mapping[str, Any]) -> Any:
        return await self._router.handle(method, params)

    async def _on_closed(self, error: CodexRpcError) -> None:
        self._thread_ready = False
        binding = self._active_binding
        if binding is not None:
            binding.push_closed(error.code, error.message)

    # ------------------------------------------------------------------
    # Turn/thread delegating controls
    # ------------------------------------------------------------------

    async def run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        return await self.turns.run_turn(turn, emit)

    async def force_abort(self) -> None:
        await self.turns.force_abort()

    async def interrupt(self, turn: ActiveTurn | None = None) -> None:
        await self.turns.interrupt(turn)

    async def steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        await self.turns.steer(turn, content)

    async def fail_active_turn(
        self, error: HarnessTurnError, *, turn_id: Any = None
    ) -> None:
        await self.turns.fail_active_turn(error, turn_id=turn_id)

    async def read_thread_metadata(self) -> ThreadMetadata | None:
        return await self.threads.read_metadata()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def resolve_cwd(self, context: HarnessContext) -> str:
        raw = self.config.cwd or context.workspace or "."
        try:
            path = Path(raw).expanduser().resolve()
        except OSError as exc:
            raise ConfigurationError(f"invalid codex cwd {raw!r}: {exc}") from None
        if not path.is_dir():
            raise ConfigurationError(f"codex cwd does not exist: {raw!r}")
        return str(path)


def _thread_id_from(method: str, params: Mapping[str, Any]) -> str | None:
    thread_id = params.get("threadId")
    if isinstance(thread_id, str) and thread_id:
        return thread_id
    if method == "thread/started":
        thread = params.get("thread")
        if isinstance(thread, Mapping):
            nested = thread.get("id")
            if isinstance(nested, str) and nested:
                return nested
    return None


__all__ = ["CodexConnection"]
