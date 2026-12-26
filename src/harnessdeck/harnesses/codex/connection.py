"""Codex app-server process, thread, turn, and interaction state manager."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.harness.turn_aborted import TurnAborted
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.errors.system.state_error import StateError
from ...core.models.checkpoint import Checkpoint
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.model.model_option import ModelOption
from ...core.models.tools.host_tool import HostTool
from ...core.models.turn.turn_result import TurnResult
from ...runtime.supervision.emitter import Emit
from .app_server import launcher
from .app_server.rpc import CodexRpcError, CodexRpcProcess
from .config import CodexConfig
from .model_controls import CodexModelController
from .options import (
    build_dynamic_tool_specs,
    build_thread_params,
    build_tool_registry,
    build_turn_input,
)
from .requests import CodexRequestRouter
from .session import plan_session, restore_checkpoint_settings
from .streaming import (
    CodexTurnBinding,
    CodexTurnRunner,
    CodexTurnState,
    classify_codex_error,
)
from .support.constants import ADAPTER_VERSION, CODEX_CLIENT_NAME, CODEX_CLIENT_TITLE
from .support.serialization import json_safe
from .support.versions import check_minimum_version

if TYPE_CHECKING:
    from ...core.models.harness.harness_input import HarnessInput
    from ...runtime.supervision.active_turn import ActiveTurn
    from .harness import CodexHarness


class CodexConnection:
    """Own one Codex app-server process and its thread/turn state."""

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
        self.tools: dict[str, HostTool] = {}
        self.cached_models: tuple[ModelOption, ...] | None = None
        self.default_model: str | None = None
        self._context: HarnessContext | None = None
        self._rpc: CodexRpcProcess | None = None
        self._router = CodexRequestRouter(self)
        self._active_binding: CodexTurnBinding | None = None
        self._binding_ready = asyncio.Event()
        self._thread_ready = False
        self._last_usage_total: tuple[int, int, int] | None = None
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self.models = CodexModelController(self)

    # ------------------------------------------------------------------
    # Properties and guards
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

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def open(self, context: HarnessContext, checkpoint: Checkpoint | None) -> str | None:
        self._context = context
        cwd = self._resolve_cwd(context)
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
            result = await self._run_thread_action(
                plan.action, plan.source_thread_id, context
            )
            self._apply_thread_result(
                result,
                source_id=plan.source_thread_id,
                forked=plan.action == "fork",
            )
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
        cwd = self.cwd or self._resolve_cwd(context)
        self.cwd = cwd
        await self._start_process(context, cwd)
        action = "resume" if self.thread_id is not None else "start"
        source = self.thread_id
        try:
            result = await self._run_thread_action(action, source, context)
            self._apply_thread_result(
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
        rpc = self.require_rpc()
        old = self.thread_id
        if old:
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
        self._last_usage_total = None
        result = await self._run_thread_action("start", None, context)
        self._apply_thread_result(result, forked=False)
        return str(self.thread_id)

    # ------------------------------------------------------------------
    # Process and thread helpers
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
        except HarnessTurnError:
            await self._abort_rpc(rpc)
            self._rpc = None
            raise
        except CodexRpcError as exc:
            await self._abort_rpc(rpc)
            self._rpc = None
            raise classify_codex_error(exc) from None
        self.server_info = dict(json_safe(info))

    async def _run_thread_action(
        self,
        action: str,
        source_id: str | None,
        context: HarnessContext,
    ) -> Any:
        rpc = self.require_rpc()
        cwd = self.cwd or self._resolve_cwd(context)
        if action == "start":
            params = build_thread_params(
                self.config,
                context,
                cwd,
                action="start",
                model=self.model,
                tool_specs=build_dynamic_tool_specs(context.tools),
            )
            method = "thread/start"
        else:
            if not source_id:
                raise HarnessTurnError(
                    "codex thread id is required for resume/fork",
                    code="codex_protocol_error",
                    category="protocol",
                )
            params = build_thread_params(
                self.config, context, cwd, action=action, model=self.model
            )
            params["threadId"] = source_id
            method = "thread/resume" if action == "resume" else "thread/fork"
        try:
            return await rpc.request(method, params)
        except CodexRpcError as exc:
            if action != "start" and _is_provider_mismatch(exc):
                raise ConfigurationError(
                    "codex thread was created with a different model provider; "
                    "resume with the saved provider or set fork_session=True"
                ) from None
            if (
                action != "start"
                and classify_codex_error(exc).code == "codex_thread_unavailable"
            ):
                if context.resume_policy is ResumePolicy.REQUIRE:
                    raise CheckpointError("codex thread is not available for resume") from None
                return await self._run_thread_action("start", None, context)
            if exc.code == -32001:
                await self.force_abort()
            raise classify_codex_error(exc) from None

    def _apply_thread_result(
        self,
        result: Any,
        *,
        source_id: str | None = None,
        forked: bool = False,
    ) -> None:
        if not isinstance(result, Mapping):
            raise HarnessTurnError(
                "codex thread response is not an object",
                code="codex_protocol_error",
                category="protocol",
            )
        thread = result.get("thread")
        thread_data = thread if isinstance(thread, Mapping) else {}
        thread_id = thread_data.get("id") or result.get("threadId")
        if not isinstance(thread_id, str) or not thread_id:
            raise HarnessTurnError(
                "codex thread response did not include a thread id",
                code="codex_protocol_error",
                category="protocol",
            )
        self.thread_id = thread_id
        self._thread_ready = True
        if forked:
            self.forked_from = source_id
        else:
            forked_from = thread_data.get("forkedFromId")
            self.forked_from = (
                forked_from if isinstance(forked_from, str) and forked_from else None
            )
        model = thread_data.get("model")
        if not isinstance(model, str) or not model:
            top_level_model = result.get("model")
            model = top_level_model if isinstance(top_level_model, str) else None
        if model:
            self.thread_model = model

    async def _disconnect_rpc(self) -> None:
        rpc = self._rpc
        self._rpc = None
        self._thread_ready = False
        if rpc is not None:
            with suppress(Exception):
                await rpc.close()

    @staticmethod
    async def _abort_rpc(rpc: CodexRpcProcess) -> None:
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
    # Turns and controls
    # ------------------------------------------------------------------

    async def run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        context = self.current_context
        try:
            await self.ensure_ready(context)
        except CheckpointError as exc:
            if turn.abort_event.is_set():
                raise TurnAborted("aborted") from None
            raise HarnessTurnError(
                str(exc), code="codex_thread_unavailable", category="checkpoint"
            ) from None
        except ConfigurationError as exc:
            if turn.abort_event.is_set():
                raise TurnAborted("aborted") from None
            raise HarnessTurnError(
                str(exc), code="codex_model_provider_unavailable", category="configuration"
            ) from None
        except Exception:
            if turn.abort_event.is_set():
                raise TurnAborted("aborted") from None
            raise
        if turn.abort_event.is_set():
            raise TurnAborted("aborted")
        if self.thread_id is None:
            raise HarnessTurnError(
                "codex thread is not open", code="not_started", category="harness"
            )
        state = CodexTurnState(
            thread_id=self.thread_id,
            model=self.model or self.thread_model,
            effort=self.effort,
            usage_baseline=self._last_usage_total,
        )
        binding = CodexTurnBinding(state=state, emit=emit)
        self._active_binding = binding
        self._binding_ready.clear()
        try:
            params: dict[str, Any] = {
                "threadId": self.thread_id,
                "input": build_turn_input(turn.content.content, cwd=self.cwd),
            }
            if self.model:
                params["model"] = self.model
            if self.effort:
                params["effort"] = self.effort
            if self.config.output_schema is not None:
                params["outputSchema"] = json_safe(dict(self.config.output_schema))
            rpc = self.require_rpc()
            try:
                result = await rpc.request("turn/start", params)
            except CodexRpcError as exc:
                if exc.code == -32001:
                    await self.force_abort()
                raise classify_codex_error(exc) from None
            turn_id = _extract_turn_id(result)
            if turn_id is None:
                raise HarnessTurnError(
                    "codex turn/start response did not include a turn id",
                    code="codex_protocol_error",
                    category="protocol",
                )
            state.turn_id = turn_id
            binding.turn_ready.set()
            self._binding_ready.set()
            return await CodexTurnRunner(self, binding, turn).run()
        finally:
            if state.usage_total_after is not None:
                self._last_usage_total = state.usage_total_after
            if self._active_binding is binding:
                self._active_binding = None
                self._binding_ready.clear()

    async def force_abort(self) -> None:
        self._thread_ready = False
        rpc = self._rpc
        self._rpc = None
        if rpc is not None:
            await self._abort_rpc(rpc)
        binding = self._active_binding
        if binding is not None:
            binding.push_closed(-32002, "codex app-server aborted")

    async def interrupt(self, turn: ActiveTurn | None = None) -> None:
        _ = turn
        binding = self._active_binding
        if binding is None:
            return
        try:
            await asyncio.wait_for(
                binding.turn_ready.wait(), timeout=self.config.request_timeout_s
            )
        except TimeoutError:
            await self.force_abort()
            return
        turn_id = binding.state.turn_id
        rpc = self._rpc
        if turn_id is None or rpc is None or not rpc.running:
            return
        try:
            await rpc.request(
                "turn/interrupt",
                {"threadId": self.thread_id, "turnId": turn_id},
                timeout=min(5.0, self.config.request_timeout_s),
            )
        except CodexRpcError:
            if self._active_binding is binding and binding.state.turn_completed is None:
                await self.force_abort()

    async def steer(self, turn: ActiveTurn, content: HarnessInput) -> None:
        ready = asyncio.create_task(self._binding_ready.wait())
        aborted = asyncio.create_task(turn.abort_event.wait())
        try:
            done, _ = await asyncio.wait(
                {ready, aborted},
                timeout=self.config.request_timeout_s,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            for waiter in (ready, aborted):
                if not waiter.done():
                    waiter.cancel()
            await asyncio.gather(ready, aborted, return_exceptions=True)
        if aborted in done or turn.abort_event.is_set():
            raise HarnessTurnError(
                "codex turn was aborted before steering",
                code="steer_unavailable",
                category="interaction",
            )
        if ready not in done:
            raise HarnessTurnError(
                "codex turn did not start in time for steering",
                code="steer_unavailable",
                category="interaction",
            )
        binding = self._active_binding
        if binding is None or binding.state.turn_id is None:
            raise HarnessTurnError(
                "no active codex turn to steer",
                code="steer_unavailable",
                category="interaction",
            )
        params = {
            "threadId": self.thread_id,
            "input": build_turn_input(content.content, cwd=self.cwd),
            "expectedTurnId": binding.state.turn_id,
        }
        rpc = self.require_rpc()
        try:
            await rpc.request("turn/steer", params)
        except CodexRpcError as exc:
            raise classify_codex_error(exc) from None

    async def fail_active_turn(
        self, error: HarnessTurnError, *, turn_id: Any = None
    ) -> None:
        binding = self._active_binding
        if binding is None:
            return
        if binding.state.fatal_error is None:
            binding.state.fatal_error = error
        resolved = binding.state.turn_id
        if resolved is None and isinstance(turn_id, str) and turn_id:
            resolved = turn_id
        if resolved is None:
            return
        task = asyncio.create_task(self._interrupt_after_failure(resolved))
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _interrupt_after_failure(self, turn_id: str) -> None:
        await asyncio.sleep(0)
        rpc = self._rpc
        if rpc is None or not rpc.running:
            return
        with suppress(Exception):
            await rpc.request(
                "turn/interrupt",
                {"threadId": self.thread_id, "turnId": turn_id},
                timeout=min(5.0, self.config.request_timeout_s),
            )

    def _resolve_cwd(self, context: HarnessContext) -> str:
        raw = self.config.cwd or context.workspace or "."
        try:
            path = Path(raw).expanduser().resolve()
        except OSError as exc:
            raise ConfigurationError(f"invalid codex cwd {raw!r}: {exc}") from None
        if not path.is_dir():
            raise ConfigurationError(f"codex cwd does not exist: {raw!r}")
        return str(path)


def _extract_turn_id(result: Any) -> str | None:
    if not isinstance(result, Mapping):
        return None
    turn = result.get("turn")
    if isinstance(turn, Mapping):
        turn_id = turn.get("id")
        if isinstance(turn_id, str) and turn_id:
            return turn_id
    turn_id = result.get("turnId")
    return turn_id if isinstance(turn_id, str) and turn_id else None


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


def _is_provider_mismatch(exc: CodexRpcError) -> bool:
    data = exc.data if isinstance(exc.data, Mapping) else {}
    marker = str(data.get("type") or "").lower().replace("_", "")
    if marker == "modelprovidermismatch":
        return True
    lowered = exc.message.lower()
    return "model provider" in lowered and ("mismatch" in lowered or "different" in lowered)


__all__ = ["CodexConnection"]
