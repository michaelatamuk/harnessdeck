"""Claude SDK client connection, session, and model state manager."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path
from typing import Any

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.errors.system.state_error import StateError
from ...core.models.checkpoint import Checkpoint
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.model.model_option import ModelOption
from ...core.models.model.model_selection import ModelSelection
from ...runtime.supervision.emitter import Emit
from .config import ClaudeConfig
from .config.fields.scalars import EFFORT_LEVELS
from .options import ClaudeHookBridge, ClaudeOptionBuilder, ClaudePermissionBridge
from .session import delete_saved_session, plan_session, resolve_resume
from .streaming.error_classifier import classify_claude_exception
from .support.sdk import load_claude_sdk


class ClaudeConnection:
    """Own the Claude SDK client and its session/model/options state."""

    def __init__(self, config: ClaudeConfig, harness: Any) -> None:
        self._config = config
        self._harness = harness
        self.sdk: dict[str, Any] | None = None
        self.client: Any = None
        self.cwd: str = "."
        self.session_id: str | None = None
        self.model: str | None = config.model
        self.effort: str | None = config.effort
        self._pending_resume: str | None = None
        self._client_lock = asyncio.Lock()
        self._hook_bridge: ClaudeHookBridge | None = None
        self._option_builder: ClaudeOptionBuilder | None = None

    def set_emit(self, emit: Emit | None) -> None:
        if self._hook_bridge is not None:
            self._hook_bridge.set_emit(emit)

    async def open(self, context: HarnessContext, checkpoint: Checkpoint | None) -> str | None:
        cwd = self._resolve_cwd(context)
        sdk = load_claude_sdk()
        self.sdk = sdk
        if self._config.claude_config_dir is not None:
            Path(self._config.claude_config_dir).mkdir(parents=True, exist_ok=True)
        resume_id = await resolve_resume(
            sdk=sdk,
            config=self._config,
            checkpoint=checkpoint,
            resume_policy=context.resume_policy,
            cwd=cwd,
        )
        if checkpoint is not None and resume_id is None:
            saved_model = checkpoint.data.get("model")
            if isinstance(saved_model, str) and saved_model:
                self.model = saved_model
            saved_effort = checkpoint.data.get("effort")
            if isinstance(saved_effort, str) and saved_effort in EFFORT_LEVELS:
                self.effort = saved_effort
        plan = plan_session(self._config, resume_id)
        self.cwd = cwd
        self._setup_option_builder(sdk)
        options = self._build_options(
            context, session_id=plan.session_id, resume=plan.resume, fork=plan.fork
        )
        client = sdk["ClaudeSDKClient"](options=options)
        try:
            await client.connect()
        except Exception as exc:
            with suppress(Exception):
                await client.disconnect()
            if plan.resume is not None and context.resume_policy is ResumePolicy.REQUIRE:
                classified = classify_claude_exception(exc, sdk)
                if classified.code == "claude_session_unavailable":
                    raise CheckpointError("claude session is not available for resume") from None
            raise classify_claude_exception(exc, sdk) from None
        self.client = client
        self.session_id = plan.session_id or plan.native_id
        return plan.native_id

    def _setup_option_builder(self, sdk: dict[str, Any]) -> None:
        self._hook_bridge = ClaudeHookBridge(sdk, self._config.hooks)
        permissions = ClaudePermissionBridge(self._harness, sdk)
        self._option_builder = ClaudeOptionBuilder(
            self._config, sdk, hooks=self._hook_bridge, permissions=permissions
        )

    def _build_options(
        self,
        context: HarnessContext,
        *,
        session_id: str | None,
        resume: str | None,
        fork: bool,
    ) -> Any:
        if self._option_builder is None:  # pragma: no cover - guarded by open
            raise StateError("claude harness is not open")
        return self._option_builder.build(
            context,
            self.cwd,
            model_name=self.model,
            effort=self.effort,
            session_id=session_id,
            resume=resume,
            fork=fork,
        )

    def _resolve_cwd(self, context: HarnessContext) -> str:
        raw = self._config.cwd or context.workspace or "."
        try:
            return str(Path(raw).expanduser().resolve())
        except OSError as exc:
            raise ConfigurationError(f"invalid claude cwd {raw!r}: {exc}") from None

    async def ensure_client(self, context: HarnessContext) -> Any:
        if self.client is not None:
            return self.client
        async with self._client_lock:
            if self.client is not None:
                return self.client
            sdk = self.sdk
            if sdk is None:  # pragma: no cover - guarded by open
                raise HarnessTurnError("claude harness is not open", code="not_started")
            pending_resume = self._pending_resume
            options = self._build_options(
                context,
                session_id=None if pending_resume else self.session_id,
                resume=pending_resume,
                fork=False,
            )
            client = sdk["ClaudeSDKClient"](options=options)
            try:
                await client.connect()
            except Exception as exc:
                with suppress(Exception):
                    await client.disconnect()
                raise classify_claude_exception(exc, sdk) from None
            self._pending_resume = None
            self.client = client
            return client

    async def delete_session(self) -> str:
        sdk = self.sdk
        if sdk is None:  # pragma: no cover - guarded by open
            raise StateError("claude harness is not open")
        session_id = self.session_id
        if session_id is not None:
            try:
                await delete_saved_session(
                    sdk, session_id, self.cwd, self._config.session_store
                )
            except Exception as exc:
                raise classify_claude_exception(exc, sdk) from None
        client = self.client
        self.client = None
        self._pending_resume = None
        if client is not None:
            with suppress(Exception):
                await client.disconnect()
        new_id = str(uuid.uuid4())
        self.session_id = new_id
        self.model = self._config.model
        self.effort = self._config.effort
        return new_id

    async def interrupt(self) -> None:
        client = self.client
        if client is not None:
            with suppress(Exception):
                await client.interrupt()

    async def force_abort(self) -> None:
        """Drop the client/CLI process; the next turn reconnects lazily."""

        client = self.client
        self.client = None
        if client is not None:
            with suppress(Exception):
                await client.disconnect()

    async def close(self) -> None:
        client = self.client
        self.client = None
        self.set_emit(None)
        if client is not None:
            with suppress(Exception):
                await client.disconnect()

    def update_session(self, session_id: str | None, model: str | None) -> None:
        if session_id and session_id != self.session_id:
            self.session_id = session_id
        if model:
            self.model = model

    def list_models(self) -> tuple[ModelOption, ...]:
        return self._config.models

    async def apply_model(self, selection: ModelSelection) -> None:
        options = {option.id: option for option in self._config.models}
        target = selection.model or self.model
        if target is None or target not in options:
            raise ConfigurationError(f"unknown claude model {target!r}")
        option = options[target]
        new_effort = self.effort
        if selection.effort is not None:
            if selection.effort not in option.efforts:
                raise ConfigurationError(
                    f"unknown effort {selection.effort!r} for claude model {target!r}; "
                    f"configured efforts: {', '.join(option.efforts) or 'none'}"
                )
            new_effort = selection.effort
        model_changed = target != self.model
        effort_changed = new_effort != self.effort
        if not model_changed and not effort_changed:
            return
        if effort_changed:
            self.model = target
            self.effort = new_effort
            client = self.client
            self.client = None
            if client is not None:
                with suppress(Exception):
                    await client.disconnect()
            self._pending_resume = self.session_id
            return
        client = self.client
        if client is not None:
            try:
                await client.set_model(target)
            except Exception as exc:
                raise classify_claude_exception(exc, self.sdk or {}) from None
        self.model = target

    def checkpoint_data(self) -> Mapping[str, Any]:
        data: dict[str, Any] = {}
        if self.model:
            data["model"] = self.model
        if self.effort is not None:
            data["effort"] = self.effort
        return data


__all__ = ["ClaudeConnection"]
