"""HarnessDeck adapter over openJiuwen PersistentAgent with a SQLite host store."""

from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any

from ...core.enums.lifecycle.resume_policy import ResumePolicy
from ...core.enums.lifecycle.turn_status import TurnStatus
from ...core.errors.harness.harness_turn_error import HarnessTurnError
from ...core.errors.harness.turn_aborted import TurnAborted
from ...core.errors.system.checkpoint_error import CheckpointError
from ...core.errors.system.configuration_error import ConfigurationError
from ...core.errors.system.state_error import StateError
from ...core.events.activity.tool_event import ToolEvent
from ...core.events.envelope.raw_event import RawEvent
from ...core.events.lifecycle.lifecycle_phase import LifecyclePhase
from ...core.events.output.output_channel import OutputChannel
from ...core.events.output.output_event import OutputEvent
from ...core.events.output.output_kind import OutputKind
from ...core.events.output.output_operation import OutputOperation
from ...core.models.harness.harness_context import HarnessContext
from ...core.models.model.model_selection import ModelSelection
from ...core.models.turn.turn_result import TurnResult
from ...core.models.turn.usage import Usage
from ...runtime.supervision.active_turn import ActiveTurn
from ...runtime.supervision.emitter import Emit
from ..openjiuwen.checkpoint.paths import checkpoint_db_fingerprint, normalize_checkpoint_db_path
from ..openjiuwen.config import OpenJiuwenConfig
from ..openjiuwen.harness import OpenJiuwenHarness
from ..openjiuwen.mcp.mcp_registrar import McpServerRegistrar
from ..openjiuwen.skills import OpenJiuwenSkillRegistrar
from ..openjiuwen.streaming.error_classifier import classify_openjiuwen_error
from ..openjiuwen.structured_output import (
    OpenJiuwenStructuredOutputCapture,
    make_structured_output_tool,
)
from ..openjiuwen.support.constants import (
    DEFAULT_SYSTEM_PROMPT,
    MAX_INTERACTION_ROUNDS,
    STRUCTURED_OUTPUT_TOOL_NAME,
)
from ..openjiuwen.support.host_tools import to_native_tool
from ..openjiuwen.support.persistent_sdk import (
    load_openjiuwen_persistent_sdk,
    unregister_openjiuwen_tool_provider,
)
from ..openjiuwen.support.runner_lease import OpenJiuwenRunnerLease
from ..openjiuwen.support.serialization import safe_error_message
from .host import create_persistent_host
from .metadata import OPENJIUWEN_PERSISTENT_HARNESS_INFO

PERSISTENT_STATE_STORE_KIND = "harnessdeck.openjiuwen.persistent.sqlite"
DEFAULT_PERSISTENT_DB = Path.home() / ".harnessdeck" / "openjiuwen" / "persistent.db"
_UNSUPPORTED_CONFIG = (
    "openjiuwen-persistent does not support custom rails or remote skills yet"
)


class OpenJiuwenPersistentHarness(OpenJiuwenHarness):
    """HarnessDeck adapter over openJiuwen PersistentAgent sessions."""

    info = OPENJIUWEN_PERSISTENT_HARNESS_INFO

    def __init__(self, config: OpenJiuwenConfig) -> None:
        super().__init__(config)
        self._pa_host: Any = None
        self._pa_spec: Any = None
        self._pa_agent_id: str | None = None
        self._pa_db_fingerprint: str | None = None
        self._pa_tool_providers: list[str] = []
        self._pa_mcp_servers: list[Any] = []
        self._pa_mcp_server_ids: list[str] = []
        self._pa_skill_paths: list[str] = []
        self._pa_workspace_root: str | None = None

    def _validate_config(self, context: HarnessContext) -> None:
        config = self._config
        if config.rails or config.remote_skills:
            raise ConfigurationError(_UNSUPPORTED_CONFIG)
        entries = [*config.mcp_servers, *context.mcp_servers]
        names: set[str] = set()
        for entry in entries:
            name = getattr(entry, "name", None) or getattr(entry, "server_name", None)
            if not isinstance(name, str) or not name.strip():
                raise ConfigurationError("each openjiuwen MCP server must have a non-empty name")
            normalized = name.strip().lower()
            if normalized in names:
                raise ConfigurationError(f"duplicate openjiuwen MCP server name: {name!r}")
            names.add(normalized)
            if not hasattr(entry, "name"):
                server_id = getattr(entry, "server_id", None)
                if not isinstance(server_id, str) or not server_id.strip():
                    raise ConfigurationError("each openjiuwen MCP server must expose a server_id")
                if not hasattr(entry, "client_type"):
                    raise ConfigurationError("each openjiuwen MCP server must expose client_type")
        if config.persistent_workspace_write and not config.persistent_workspace_read:
            raise ConfigurationError(
                "openjiuwen-persistent persistent_workspace_write requires persistent_workspace_read"
            )

    def _resolve_workspace_root(self, context: HarnessContext) -> str | None:
        config = self._config
        if not (config.persistent_workspace_read or config.persistent_workspace_write):
            return None
        raw = (context.workspace or "").strip()
        if not raw:
            raise ConfigurationError(
                "openjiuwen-persistent workspace features require a context.workspace directory"
            )
        workspace = Path(raw).expanduser().resolve()
        if not workspace.is_dir():
            raise ConfigurationError(
                f"openjiuwen-persistent workspace directory does not exist: {raw}"
            )
        return str(workspace)

    async def _open(self, context: HarnessContext) -> str:
        self._validate_config(context)
        resume_checkpoint = self.validate_checkpoint(context, self.info)
        db_path = normalize_checkpoint_db_path(
            self._config.persistent_db_path
            if self._config.persistent_db_path is not None
            else str(DEFAULT_PERSISTENT_DB)
        )
        if resume_checkpoint is not None:
            data = resume_checkpoint.data
            saved_store = data.get("persistent_state_store")
            if saved_store is not None and saved_store != PERSISTENT_STATE_STORE_KIND:
                raise CheckpointError("checkpoint was created with a different persistent store")
            saved_fp = data.get("persistent_state_fingerprint")
            if saved_fp is not None:
                if not isinstance(saved_fp, str) or not saved_fp:
                    raise CheckpointError("checkpoint persistent store fingerprint is invalid")
                if checkpoint_db_fingerprint(db_path) != saved_fp:
                    if self._config.persistent_db_path is None:
                        raise CheckpointError(
                            "checkpoint was created with a different persistent store; "
                            "configure persistent_db_path to resume it"
                        )
                    raise CheckpointError(
                        "checkpoint was created with a different persistent_db_path"
                    )
        session_id = (
            resume_checkpoint.native_session_id
            if resume_checkpoint is not None and resume_checkpoint.native_session_id
            else None
        )
        if (
            resume_checkpoint is not None
            and context.resume_policy is ResumePolicy.REQUIRE
            and not session_id
        ):
            raise CheckpointError("checkpoint does not contain a native_session_id")
        if not session_id:
            session_id = self._config.session_id or f"harnessdeck-{uuid.uuid4().hex[:16]}"

        await OpenJiuwenRunnerLease.acquire(
            console_logs=self._config.console_logs, log_dir=self._config.log_dir
        )
        self._lease_held = True
        try:
            sdk = load_openjiuwen_persistent_sdk()
            self._sdk = sdk
            self._model_name = self._resume_model(resume_checkpoint) or self._config.model_name
            self._effort = self._resume_effort(resume_checkpoint) or self._configured_effort()
            self._structured_capture = (
                OpenJiuwenStructuredOutputCapture(self._config.output_schema)
                if self._config.output_schema is not None
                else None
            )
            self._pa_workspace_root = self._resolve_workspace_root(context)
            if self._config.skills:
                skill_registrar = OpenJiuwenSkillRegistrar(
                    sdk,
                    local_skills=self._config.skills,
                    remote_skills=(),
                )
                self._pa_skill_paths = list(skill_registrar.resolve_local_paths())
            else:
                self._pa_skill_paths = []
            registrar = McpServerRegistrar(sdk, None)
            self._pa_mcp_servers = [
                registrar.to_native_config(entry)
                for entry in [*self._config.mcp_servers, *context.mcp_servers]
            ]
            self._pa_mcp_server_ids = [
                str(server.server_id) for server in self._pa_mcp_servers
            ]
            host = create_persistent_host(
                db_path,
                workspace_root=self._pa_workspace_root,
                workspace_writable=self._config.persistent_workspace_write,
            )
            spec = self._build_spec(context, sdk)
            self._pa_host = host
            self._pa_spec = spec
            self._pa_agent_id = context.agent_id
            self._pa_db_fingerprint = checkpoint_db_fingerprint(db_path)
            self._session_id = session_id
            return session_id
        except Exception:
            self._drop_tool_providers()
            await self._drop_mcp_servers()
            self._structured_capture = None
            self._pa_workspace_root = None
            self._pa_skill_paths = []
            with suppress(Exception):
                await OpenJiuwenRunnerLease.release()
            self._lease_held = False
            self._sdk = None
            self._pa_host = None
            self._pa_spec = None
            self._session_id = None
            raise

    def _drop_tool_providers(self) -> None:
        for name in self._pa_tool_providers:
            unregister_openjiuwen_tool_provider(name)
        self._pa_tool_providers = []

    async def _drop_mcp_servers(self) -> None:
        server_ids = list(self._pa_mcp_server_ids)
        self._pa_mcp_server_ids = []
        self._pa_mcp_servers = []
        sdk = self._sdk
        if not server_ids or sdk is None:
            return
        resource_mgr = sdk["Runner"].resource_mgr
        for server_id in server_ids:
            with suppress(Exception):
                await resource_mgr.remove_mcp_server(
                    server_id=server_id, ignore_exception=True
                )

    def _build_spec(self, context: HarnessContext, sdk: dict[str, Any]) -> Any:
        config = self._config
        card = sdk["AgentCard"](
            id=context.agent_id,
            name=context.agent_name or "harnessdeck-agent",
            description="Agent run by HarnessDeck through openJiuwen PersistentAgent",
        )
        system_prompt = (
            context.instructions.strip()
            or (config.system_prompt or "").strip()
            or DEFAULT_SYSTEM_PROMPT
        )
        client_kwargs: dict[str, Any] = {
            "client_provider": config.model_provider,
            "api_key": config.api_key or "",
            "api_base": config.api_base or "",
            "verify_ssl": config.verify_ssl,
        }
        if config.custom_headers:
            client_kwargs["custom_headers"] = dict(config.custom_headers)
        if config.ssl_cert is not None:
            client_kwargs["ssl_cert"] = config.ssl_cert
        model_client = sdk["ModelClientConfig"](**client_kwargs)
        request_kwargs: dict[str, Any] = {
            "model_name": self._model_name,
            "context_window": 128_000,
        }
        if config.temperature is not None:
            request_kwargs["temperature"] = config.temperature
        if config.top_p is not None:
            request_kwargs["top_p"] = config.top_p
        if config.max_tokens is not None:
            request_kwargs["max_tokens"] = config.max_tokens
        reasoning = dict(config.reasoning) if config.reasoning is not None else {}
        if self._effort is not None:
            reasoning["mode"] = reasoning.get("mode", "enabled")
            reasoning["effort"] = self._effort
        if reasoning:
            request_kwargs["reasoning"] = reasoning
        model_request = sdk["DeepModelRequestConfig"](**request_kwargs)
        host_tools = list(context.tools)
        configured_tools = list(config.tools)
        names: set[str] = set()
        tool_names: list[str] = []
        for tool in [*host_tools, *configured_tools]:
            card_obj = getattr(tool, "card", None)
            source = card_obj if card_obj is not None else tool
            tool_name = getattr(source, "name", None)
            if not isinstance(tool_name, str) or not tool_name.strip():
                raise ConfigurationError("each openjiuwen tool card must have a non-empty name")
            normalized = tool_name.strip().lower()
            if normalized in names:
                raise ConfigurationError(f"duplicate openjiuwen tool name: {tool_name!r}")
            names.add(normalized)
            tool_names.append(tool_name)

        structured_capture = self._structured_capture
        if structured_capture is not None and STRUCTURED_OUTPUT_TOOL_NAME in names:
            raise ConfigurationError(
                f"duplicate openjiuwen tool name: {STRUCTURED_OUTPUT_TOOL_NAME!r}"
            )

        features = {"construction"}
        internal_tools = ["ask_user", "share_file"]
        if config.persistent_window_management:
            features.add("window_management")
            internal_tools.append("new_context")
        if config.persistent_workspace_read:
            features.add("workspace_read")
            internal_tools.extend(["read_file", "list_files"])
        if config.persistent_workspace_write:
            features.add("workspace_write")
            internal_tools.extend(["write_file", "edit_file"])
        if structured_capture is not None:
            internal_tools.append(STRUCTURED_OUTPUT_TOOL_NAME)
        always_allowed = {
            "ask_user",
            "new_context",
            "share_file",
            STRUCTURED_OUTPUT_TOOL_NAME,
        }

        permissions: dict[str, Any] | None = None
        if config.require_tool_approval or config.allowed_tools is not None:
            allowed = (
                {name.strip().lower() for name in config.allowed_tools}
                if config.allowed_tools is not None
                else None
            )
            tool_policy: dict[str, str] = {}
            policy_names: list[str] = []
            seen_policy: set[str] = set()
            for tool_name in [*tool_names, *internal_tools]:
                normalized = tool_name.strip().lower()
                if normalized in seen_policy:
                    continue
                seen_policy.add(normalized)
                policy_names.append(tool_name)
            for tool_name in policy_names:
                normalized = tool_name.strip().lower()
                if normalized in always_allowed:
                    tool_policy[tool_name] = "allow"
                elif allowed is not None and normalized not in allowed:
                    tool_policy[tool_name] = "deny"
                elif config.require_tool_approval:
                    tool_policy[tool_name] = "ask"
                else:
                    tool_policy[tool_name] = "allow"
            permissions = {
                "enabled": True,
                "tools": tool_policy,
                "defaults": {"*": "deny" if allowed is not None else "ask"},
            }

        workspace_spec: Any = None
        if self._pa_workspace_root is not None:
            workspace_spec = sdk["WorkspaceSpec"](root_path=self._pa_workspace_root)

        BuiltinToolSpec = sdk["BuiltinToolSpec"]
        register_tool_provider = sdk["register_tool_provider"]
        tool_specs: list[Any] = []
        for host_tool in host_tools:
            provider_name = f"harnessdeck.host.{uuid.uuid4().hex}"
            register_tool_provider(
                provider_name,
                lambda _params, _context, _tool=host_tool: to_native_tool(sdk, _tool),
            )
            self._pa_tool_providers.append(provider_name)
            tool_specs.append(BuiltinToolSpec(type=provider_name))
        for configured_tool in configured_tools:
            provider_name = f"harnessdeck.configured.{uuid.uuid4().hex}"
            register_tool_provider(
                provider_name,
                lambda _params, _context, _tool=configured_tool: _tool,
            )
            self._pa_tool_providers.append(provider_name)
            tool_specs.append(BuiltinToolSpec(type=provider_name))
        rails: list[Any] = [sdk["RailSpec"](type="core.ask_user")]
        if self._pa_skill_paths:
            rails.append(
                sdk["RailSpec"](
                    type="core.skill_use",
                    params={
                        "skills_dir": list(self._pa_skill_paths),
                        "skill_mode": "all",
                    },
                )
            )
        if structured_capture is not None:
            structured_tool_provider = f"harnessdeck.structured.tool.{uuid.uuid4().hex}"
            register_tool_provider(
                structured_tool_provider,
                lambda _params, _context: make_structured_output_tool(
                    sdk, structured_capture
                ),
            )
            self._pa_tool_providers.append(structured_tool_provider)
            tool_specs.append(BuiltinToolSpec(type=structured_tool_provider))
        return sdk["PersistentAgentSpec"](
            card=card,
            model=sdk["ModelSpec"](
                model_client_config=model_client,
                model_request_config=model_request,
            ),
            system_prompt=system_prompt,
            enable_sys_operation=workspace_spec is not None or bool(self._pa_skill_paths),
            enable_task_loop=False,
            enable_security_rail=False,
            enable_tool_resilience_rail=False,
            auto_create_workspace=False,
            max_iterations=config.max_iterations,
            tools=tool_specs,
            mcps=self._pa_mcp_servers or None,
            permissions=permissions,
            rails=rails,
            workspace=workspace_spec,
            enabled_features=frozenset(features),
        )

    def _checkpoint_data(self) -> dict[str, Any]:
        data: dict[str, Any] = {"model": self._model_name}
        if self._effort is not None:
            data["reasoning_effort"] = self._effort
        if self._pa_db_fingerprint is not None:
            data.update(
                {
                    "persistent_state_store": PERSISTENT_STATE_STORE_KIND,
                    "persistent_state_fingerprint": self._pa_db_fingerprint,
                }
            )
        return data

    async def _apply_model(self, selection: ModelSelection) -> None:
        options = {option.id: option for option in self._config.models}
        target = selection.model or self._model_name
        if target not in options:
            raise ConfigurationError(f"unknown openjiuwen model {target!r}")
        option = options[target]
        if selection.effort is not None and selection.effort not in option.efforts:
            raise ConfigurationError(
                f"unknown effort {selection.effort!r} for openjiuwen model {target!r}; "
                f"configured efforts: {', '.join(option.efforts) or 'none'}"
            )
        sdk = self._sdk
        context = self.context
        if sdk is None or context is None or self._pa_spec is None or self._pa_host is None:
            raise StateError("openjiuwen-persistent harness is not open")
        if target == self._model_name and selection.effort is None:
            return

        previous_model = self._model_name
        previous_effort = self._effort
        previous_providers = list(self._pa_tool_providers)
        self._pa_tool_providers = []
        self._model_name = target
        if selection.effort is not None:
            self._effort = selection.effort
        try:
            new_spec = self._build_spec(context, sdk)
        except Exception:
            for name in self._pa_tool_providers:
                unregister_openjiuwen_tool_provider(name)
            self._pa_tool_providers = previous_providers
            self._model_name = previous_model
            self._effort = previous_effort
            raise
        for name in previous_providers:
            unregister_openjiuwen_tool_provider(name)
        self._pa_spec = new_spec

    def _execution_context(
        self,
        sdk: dict[str, Any],
        spec: Any,
        *,
        agent_id: str,
        session_id: str,
        request_id: str,
        execution_id: str,
        turn_id: str,
    ) -> Any:
        return sdk["ExecutionContext"](
            namespace_id="harnessdeck",
            agent_id=agent_id,
            session_id=session_id,
            request_id=request_id,
            execution_id=execution_id,
            config_version="1",
            config_fingerprint=spec.fingerprint(),
            source_ref=f"turn:{turn_id}",
            principal_ref="harnessdeck",
            startup_scope=frozenset({"read"}),
            source_scope=frozenset({"read"}),
            policy_revision="v1",
            capability_snapshot=spec.enabled_features,
        )

    def _turn_context(
        self,
        sdk: dict[str, Any],
        spec: Any,
        host: Any,
        *,
        agent_id: str,
        session_id: str,
        request_id: str,
        execution_id: str,
        turn_id: str,
    ) -> Any:
        execution = self._execution_context(
            sdk,
            spec,
            agent_id=agent_id,
            session_id=session_id,
            request_id=request_id,
            execution_id=execution_id,
            turn_id=turn_id,
        )
        session = sdk["create_agent_session"](
            session_id=session_id, card=spec.card, checkpointer=sdk["NoopCheckpointer"]()
        )
        port_kwargs: dict[str, Any] = {
            "commit": host,
            "budget": host,
            "window_backend": host,
        }
        if self._config.persistent_workspace_read:
            port_kwargs["workspace_access"] = host
        if self._config.persistent_workspace_write:
            port_kwargs["workspace_write_access"] = host
        return sdk["PersistentBuildContext"](
            execution=execution,
            session=session,
            ports=sdk["PersistentPorts"](**port_kwargs),
        )

    async def _approval_responses(self, intercepted: Any) -> list[dict[str, Any]]:
        responses: list[dict[str, Any]] = []
        for call in intercepted:
            tool_call_id = str(getattr(call, "tool_call_id", "") or "")
            tool_name = str(getattr(call, "tool_name", "") or "tool")
            raw_arguments = getattr(call, "arguments", "{}")
            arguments: dict[str, Any] = {}
            if isinstance(raw_arguments, str):
                try:
                    parsed = json.loads(raw_arguments)
                    arguments = parsed if isinstance(parsed, dict) else {"value": parsed}
                except ValueError:
                    arguments = {"value": raw_arguments}
            if tool_name == "ask_user":
                raw_questions = arguments.get("questions")
                questions = (
                    [dict(item) for item in raw_questions if isinstance(item, dict)]
                    if isinstance(raw_questions, list)
                    else []
                )
                user_reply = await self.request_user_input(
                    prompt="openjiuwen PersistentAgent requested user input",
                    questions=questions,
                    metadata={
                        "tool_call_id": tool_call_id,
                        "tool_name": tool_name,
                    },
                )
                answers: dict[str, str] = {}
                for question in questions:
                    text = str(question.get("question", ""))
                    if not text:
                        continue
                    if text in user_reply.answers:
                        answers[text] = str(user_reply.answers[text])
                    elif user_reply.text is not None:
                        answers[text] = str(user_reply.text)
                if answers and any(value != "" for value in answers.values()):
                    responses.append(
                        {
                            "kind": "answer",
                            "tool_call_id": tool_call_id,
                            "outcome": "answered",
                            "answers": answers,
                        }
                    )
                else:
                    responses.append(
                        {
                            "kind": "answer",
                            "tool_call_id": tool_call_id,
                            "outcome": "timed_out",
                        }
                    )
                continue
            reply = await self.request_approval(
                tool_call_id=tool_call_id or "persistent-tool",
                tool_name=tool_name,
                arguments=arguments,
                reason="openjiuwen PersistentAgent tool call requires host approval",
                cancel_on_abort=True,
            )
            if reply.approved:
                responses.append(
                    {
                        "kind": "permission",
                        "tool_call_id": tool_call_id,
                        "choice": (
                            "approve_for_session"
                            if getattr(reply, "remember", False)
                            else "approve"
                        ),
                    }
                )
            else:
                responses.append(
                    {
                        "kind": "permission",
                        "tool_call_id": tool_call_id,
                        "choice": "reject",
                        "feedback": (
                            f"denied by host: {reply.reason}"
                            if reply.reason
                            else "denied by host"
                        ),
                    }
                )
        return responses

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        sdk = self._sdk
        spec = self._pa_spec
        host = self._pa_host
        session_id = self._session_id
        agent_id = self._pa_agent_id
        if sdk is None or spec is None or host is None or session_id is None or agent_id is None:
            raise HarnessTurnError("openjiuwen-persistent harness is not open", code="not_started")

        capture = self._structured_capture
        if capture is not None:
            capture.reset()
        request_id = f"req-{uuid.uuid4().hex[:12]}"
        execution_id = f"exec-{uuid.uuid4().hex[:12]}"
        input_tokens = 0
        output_tokens = 0
        final_text: str | None = None
        final_status: str | None = None
        final_reason: str | None = None
        paused_reason: str | None = None
        paused_detail: str | None = None
        responses: list[dict[str, Any]] | None = None
        for round_index in range(MAX_INTERACTION_ROUNDS):
            if round_index > 0:
                execution_id = f"exec-{uuid.uuid4().hex[:12]}"
            context = self._turn_context(
                sdk,
                spec,
                host,
                agent_id=agent_id,
                session_id=session_id,
                request_id=request_id,
                execution_id=execution_id,
                turn_id=turn.turn_id,
            )
            if responses is None:
                stream = sdk["execute_persistent_request"](
                    spec,
                    context,
                    {"kind": "scheduled", "text": turn.content.text(), "reply_target": "harnessdeck"},
                )
            else:
                stream = sdk["resume_persistent_request"](
                    spec, context, {"responses": responses}
                )
            final_text = None
            final_status = None
            final_reason = None
            paused_reason = None
            paused_detail = None
            intercepted: Any = ()
            try:
                iterator = stream.__aiter__()
                abort_sent = False
                while True:
                    next_task: asyncio.Task[Any] = asyncio.create_task(iterator.__anext__())
                    if not abort_sent and not turn.abort_event.is_set():
                        abort_task: asyncio.Task[bool] = asyncio.create_task(
                            turn.abort_event.wait()
                        )
                        done, _ = await asyncio.wait(
                            {next_task, abort_task}, return_when=asyncio.FIRST_COMPLETED
                        )
                        abort_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await abort_task
                        if abort_task in done:
                            abort_sent = True
                            aborted = False
                            try:
                                await sdk["abort_persistent_request"](context, reason="cancel")
                                aborted = True
                            except Exception:
                                aborted = False
                            # If the native abort could not be recorded, fall back to closing
                            # the stream task and settling the turn immediately.
                            if not aborted:
                                next_task.cancel()
                                with suppress(BaseException):
                                    await next_task
                                raise TurnAborted("aborted")
                    elif turn.abort_event.is_set() and not abort_sent:
                        abort_sent = True
                        with suppress(Exception):
                            await sdk["abort_persistent_request"](context, reason="cancel")
                    try:
                        event = await next_task
                    except StopAsyncIteration:
                        break
                    event_type = getattr(event.event_type, "value", str(event.event_type))
                    payload = event.payload
                    if event_type == "reply.delta":
                        text = getattr(payload, "text", "")
                        if isinstance(text, str) and text:
                            await emit(
                                OutputEvent(
                                    output_id="answer",
                                    kind=OutputKind.TEXT,
                                    channel=OutputChannel.ANSWER,
                                    operation=OutputOperation.DELTA,
                                    content=text,
                                )
                            )
                    elif event_type == "output.proposed":
                        if getattr(payload, "share_mode", None) == "message":
                            text = getattr(payload, "text", None)
                            if isinstance(text, str):
                                final_text = text
                    elif event_type == "model.completed":
                        usage = getattr(payload, "usage", None)
                        input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
                        output_tokens += int(getattr(usage, "output_tokens", 0) or 0)
                    elif event_type == "execution.final":
                        final_status = getattr(payload, "status", None)
                        final_reason = getattr(payload, "reason", None)
                    elif event_type == "execution.paused":
                        paused_reason = getattr(payload, "reason", None)
                        paused_detail = getattr(payload, "detail", None)
                        intercepted = getattr(payload, "intercepted", ())
                    elif event_type == "tool.intent":
                        args_summary = getattr(payload, "args_summary", "")
                        arguments: dict[str, Any] = {}
                        if isinstance(args_summary, str):
                            try:
                                parsed = json.loads(args_summary)
                                if isinstance(parsed, dict):
                                    arguments = parsed
                            except ValueError:
                                arguments = {}
                        await emit(
                            ToolEvent(
                                tool_call_id=str(getattr(payload, "tool_call_id", "persistent-tool")),
                                name=str(getattr(payload, "tool_name", "tool")),
                                phase=LifecyclePhase.STARTED,
                                arguments=arguments,
                            )
                        )
                    elif event_type == "tool.completed":
                        status = str(getattr(payload, "status", "failed"))
                        summary = str(
                            getattr(payload, "result_summary", "")
                            or getattr(payload, "reason", "")
                            or "tool did not complete"
                        )
                        if status == "succeeded":
                            await emit(
                                ToolEvent(
                                    tool_call_id=str(
                                        getattr(payload, "tool_call_id", "persistent-tool")
                                    ),
                                    name=str(getattr(payload, "tool_name", "tool")),
                                    phase=LifecyclePhase.COMPLETED,
                                    result=summary,
                                )
                            )
                        else:
                            await emit(
                                ToolEvent(
                                    tool_call_id=str(
                                        getattr(payload, "tool_call_id", "persistent-tool")
                                    ),
                                    name=str(getattr(payload, "tool_name", "tool")),
                                    phase=LifecyclePhase.FAILED,
                                    error=summary,
                                )
                            )
                    elif event_type not in {"execution.started", "progress.updated"}:
                        await emit(
                            RawEvent(
                                harness=self.info.name,
                                name=event_type,
                                data=(
                                    payload.model_dump() if hasattr(payload, "model_dump") else {}
                                ),
                            )
                        )
            except (HarnessTurnError, TurnAborted, asyncio.CancelledError):
                raise
            except Exception as exc:
                message = safe_error_message(exc)
                code, category, retryable = classify_openjiuwen_error(message)
                raise HarnessTurnError(
                    message,
                    code=code,
                    category=category,
                    retryable=retryable,
                ) from None

            if paused_reason == "awaiting_confirmation" and intercepted:
                responses = await self._approval_responses(intercepted)
                if round_index == MAX_INTERACTION_ROUNDS - 1:
                    raise HarnessTurnError(
                        "openjiuwen PersistentAgent requested too many approval rounds for one turn",
                        code="openjiuwen_interaction_limit",
                        category="interaction",
                    )
                continue
            break

        usage = Usage(input_tokens=input_tokens, output_tokens=output_tokens)
        metadata = {
            "harness": self.info.name,
            "model": self._model_name,
            "request_id": request_id,
            "execution_id": execution_id,
        }
        if final_status == "completed":
            structured_output: dict[str, Any] | None = None
            if capture is not None:
                if capture.captured is None:
                    raise HarnessTurnError(
                        "openjiuwen PersistentAgent finished without submitting a valid result "
                        "through the structured_output tool",
                        code="openjiuwen_structured_output_missing",
                        category="harness",
                        retryable=False,
                    )
                structured_output = dict(capture.captured)
                final_text = json.dumps(structured_output, ensure_ascii=False, sort_keys=True)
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
            return TurnResult(
                status=TurnStatus.COMPLETED,
                final_text=final_text or "",
                structured_output=structured_output,
                usage=usage,
                finish_reason="end_turn",
                messages=(
                    ({"role": "assistant", "content": final_text},) if final_text else ()
                ),
                metadata=metadata,
            )
        if final_status == "cancelled":
            raise TurnAborted(final_reason or "cancelled")
        if final_status in {"failed", "ignored"} or paused_reason is not None:
            reason = (
                final_reason
                or paused_detail
                or (f"persistent execution paused: {paused_reason}" if paused_reason else None)
                or "persistent execution did not complete"
            )
            raise HarnessTurnError(
                str(reason),
                code=(
                    "openjiuwen_persistent_paused"
                    if paused_reason is not None
                    else "openjiuwen_persistent_failed"
                ),
                category="harness",
            )
        raise HarnessTurnError(
            "openjiuwen PersistentAgent ended without a final event",
            code="openjiuwen_persistent_protocol_error",
            category="harness",
        )

    async def _delete_session(self) -> None:
        host = self._pa_host
        agent_id = self._pa_agent_id
        session_id = self._session_id
        if host is None or agent_id is None or session_id is None:
            raise HarnessTurnError("openjiuwen-persistent harness is not open", code="not_started")
        await host.clear_session(agent_id, session_id)
        new_session_id = f"harnessdeck-{uuid.uuid4().hex[:16]}"
        self._session_id = new_session_id
        self._native_session_id = new_session_id

    async def _close(self) -> None:
        self._drop_tool_providers()
        await self._drop_mcp_servers()
        self._structured_capture = None
        self._pa_host = None
        self._pa_spec = None
        self._pa_agent_id = None
        self._pa_workspace_root = None
        self._pa_skill_paths = []
        self._sdk = None
        self._session_id = None
        if self._lease_held:
            self._lease_held = False
            with suppress(Exception):
                await OpenJiuwenRunnerLease.release()


__all__ = ["DEFAULT_PERSISTENT_DB", "OpenJiuwenPersistentHarness"]
