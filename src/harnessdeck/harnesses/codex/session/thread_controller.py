"""Codex thread start/resume/fork actions, naming, and metadata."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from ....core.enums.lifecycle.resume_policy import ResumePolicy
from ....core.errors.harness.harness_turn_error import HarnessTurnError
from ....core.errors.system.checkpoint_error import CheckpointError
from ....core.errors.system.configuration_error import ConfigurationError
from ....core.models.harness.harness_context import HarnessContext
from ....core.models.harness.thread_metadata import ThreadMetadata
from ..app_server.rpc import CodexRpcError
from ..options import build_dynamic_tool_specs, build_thread_params
from ..streaming.error_classifier import classify_codex_error
from .metadata import parse_thread_metadata

if TYPE_CHECKING:
    from ..connection import CodexConnection


class CodexThreadController:
    """Run thread lifecycle requests and keep thread metadata state."""

    def __init__(self, connection: CodexConnection) -> None:
        self._connection = connection

    async def run_action(
        self, action: str, source_id: str | None, context: HarnessContext
    ) -> Any:
        connection = self._connection
        rpc = connection.require_rpc()
        cwd = connection.cwd or connection.resolve_cwd(context)
        if action == "start":
            params = build_thread_params(
                connection.config,
                context,
                cwd,
                action="start",
                model=connection.model,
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
                connection.config,
                context,
                cwd,
                action=action,
                model=connection.model,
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
                return await self.run_action("start", None, context)
            if exc.code == -32001:
                await connection.force_abort()
            raise classify_codex_error(exc) from None

    def apply_result(
        self,
        result: Any,
        *,
        source_id: str | None = None,
        forked: bool = False,
    ) -> None:
        connection = self._connection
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
        connection.thread_id = thread_id
        connection.mark_thread_ready()
        if forked:
            connection.forked_from = source_id
        else:
            forked_from = thread_data.get("forkedFromId")
            connection.forked_from = (
                forked_from if isinstance(forked_from, str) and forked_from else None
            )
        model = thread_data.get("model")
        if not isinstance(model, str) or not model:
            top_level_model = result.get("model")
            model = top_level_model if isinstance(top_level_model, str) else None
        if model:
            connection.thread_model = model
        connection.native_metadata = parse_thread_metadata(thread_data)

    async def apply_name(self) -> None:
        connection = self._connection
        name = connection.config.thread_name
        if not name or connection.thread_id is None:
            return
        rpc = connection.require_rpc()
        try:
            await rpc.request(
                "thread/name/set", {"threadId": connection.thread_id, "name": name}
            )
        except CodexRpcError as exc:
            raise classify_codex_error(exc) from None
        if connection.native_metadata is not None:
            connection.native_metadata = replace(connection.native_metadata, title=name)
        else:
            connection.native_metadata = ThreadMetadata(
                native_id=connection.thread_id, title=name
            )

    async def read_metadata(self) -> ThreadMetadata | None:
        connection = self._connection
        if connection.thread_id is None:
            return connection.native_metadata
        rpc = connection.idle_rpc()
        if rpc is None:
            return connection.native_metadata
        try:
            result = await rpc.request(
                "thread/read", {"threadId": connection.thread_id, "includeTurns": False}
            )
        except CodexRpcError:
            return connection.native_metadata
        thread = result.get("thread") if isinstance(result, Mapping) else None
        if isinstance(thread, Mapping):
            connection.native_metadata = parse_thread_metadata(thread)
        return connection.native_metadata

    def apply_name_notification(self, params: Mapping[str, Any]) -> None:
        connection = self._connection
        if params.get("threadId") != connection.thread_id:
            return
        name = params.get("threadName")
        title = name if isinstance(name, str) and name else None
        if connection.native_metadata is not None:
            connection.native_metadata = replace(connection.native_metadata, title=title)
        elif connection.thread_id is not None:
            connection.native_metadata = ThreadMetadata(
                native_id=connection.thread_id, title=title
            )


def _is_provider_mismatch(exc: CodexRpcError) -> bool:
    data = exc.data if isinstance(exc.data, Mapping) else {}
    marker = str(data.get("type") or "").lower().replace("_", "")
    if marker == "modelprovidermismatch":
        return True
    lowered = exc.message.lower()
    return "model provider" in lowered and ("mismatch" in lowered or "different" in lowered)


__all__ = ["CodexThreadController"]
