"""High-level runtime facade over provider drivers."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.enums import AbortMode, DeliveryMode, ResumePolicy
from ..core.errors import ProtocolError, StateError
from ..core.events import EventEnvelope, TurnLifecycle
from ..core.interactions import ApprovalHandler
from ..core.models import (
    Checkpoint,
    HarnessContext,
    HarnessInput,
    ModelOption,
    ModelSelection,
    ProviderInfo,
    SendReceipt,
    TurnResult,
)
from ..core.protocol import Harness
from .registry import ProviderRegistry, default_registry


class RuntimeSession:
    """A started harness plus the host context that owns it."""

    def __init__(self, harness: Harness, context: HarnessContext) -> None:
        self.harness = harness
        self.context = context
        self._closed = False

    @property
    def id(self) -> str:
        """Host-owned session identifier."""

        return self.context.host_session_id

    @property
    def agent_id(self) -> str:
        return self.context.agent_id

    @property
    def native_session_id(self) -> str | None:
        return self.harness.native_session_id

    @property
    def info(self) -> ProviderInfo:
        return self.harness.info

    @property
    def closed(self) -> bool:
        return self._closed

    async def send(
        self, content: str | HarnessInput, *, mode: DeliveryMode = DeliveryMode.AUTO
    ) -> SendReceipt:
        self._ensure_open()
        harness_input = HarnessInput(content=content) if isinstance(content, str) else content
        return await self.harness.send(harness_input, mode=mode)

    async def run(
        self, content: str | HarnessInput, *, mode: DeliveryMode = DeliveryMode.AUTO
    ) -> TurnResult:
        """Send one input, consume its turn stream, and return its terminal result."""

        self._ensure_open()
        receipt = await self.send(content, mode=mode)
        terminal: TurnLifecycle | None = None
        async for envelope in self.harness.turn_events(receipt.turn_id):
            if isinstance(envelope.payload, TurnLifecycle) and envelope.payload.result is not None:
                terminal = envelope.payload
        if terminal is None or terminal.result is None:
            raise ProtocolError("turn stream ended without a terminal TurnResult")
        return terminal.result

    async def abort(self, *, mode: AbortMode = AbortMode.GRACEFUL) -> None:
        self._ensure_open()
        await self.harness.abort(mode=mode)

    async def pause(self) -> None:
        self._ensure_open()
        await self.harness.pause()

    async def resume(self) -> None:
        self._ensure_open()
        await self.harness.resume()

    async def export_checkpoint(self) -> Checkpoint | None:
        return await self.harness.export_checkpoint()

    async def list_models(self) -> tuple[ModelOption, ...]:
        return await self.harness.list_models()

    async def set_model(self, selection: ModelSelection) -> None:
        await self.harness.set_model(selection)

    def events(self) -> AsyncIterator[EventEnvelope]:
        return self.harness.events()

    def turn_events(self, turn_id: str | None = None) -> AsyncIterator[EventEnvelope]:
        return self.harness.turn_events(turn_id)

    async def aclose(self) -> None:
        if self._closed:
            return
        await self.harness.stop()
        self._closed = True

    async def __aenter__(self) -> RuntimeSession:
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self.aclose()

    def _ensure_open(self) -> None:
        if self._closed:
            raise StateError("session is closed")


@dataclass(slots=True)
class _OpenOptions:
    driver: str


class Runtime:
    """One user-facing entry point for every registered harness driver."""

    def __init__(self, registry: ProviderRegistry | None = None) -> None:
        self.registry = registry if registry is not None else default_registry()

    def drivers(self) -> tuple[str, ...]:
        return self.registry.names()

    def info(self, driver: str) -> ProviderInfo:
        return self.registry.get(driver).info

    def infos(self) -> dict[str, ProviderInfo]:
        return self.registry.infos()

    async def open(
        self,
        driver: str = "mock",
        *,
        agent_name: str | None = None,
        agent_id: str | None = None,
        host_session_id: str | None = None,
        workspace: str | Path | None = None,
        instructions: str = "",
        env: Mapping[str, str] | None = None,
        metadata: Mapping[str, Any] | None = None,
        approvals: ApprovalHandler | None = None,
        checkpoint: Checkpoint | None = None,
        resume_policy: ResumePolicy | str = ResumePolicy.NEW,
        config: Mapping[str, Any] | None = None,
    ) -> RuntimeSession:
        """Create, configure, and start a harness driver.

        ``config`` is the only driver-specific escape hatch and is passed to
        the provider after validation. Everything else is part of the common
        contract.
        """

        provider = self.registry.get(driver)
        harness = provider.create(config or {})
        resume_policy = ResumePolicy(resume_policy)

        if checkpoint is not None and resume_policy is not ResumePolicy.NEW:
            agent_id = agent_id or checkpoint.agent_id
            host_session_id = host_session_id or checkpoint.host_session_id
        agent_name = agent_name or "agent"
        agent_id = agent_id or f"{agent_name}-{uuid.uuid4().hex[:8]}"
        host_session_id = host_session_id or uuid.uuid4().hex
        workspace_str = str(Path(workspace).expanduser().resolve()) if workspace is not None else None

        context = HarnessContext(
            agent_name=agent_name,
            agent_id=agent_id,
            host_session_id=host_session_id,
            workspace=workspace_str,
            instructions=instructions,
            env=dict(env or {}),
            metadata=dict(metadata or {}),
            checkpoint=checkpoint,
            resume_policy=resume_policy,
            approvals=approvals,
        )
        await harness.start(context)
        return RuntimeSession(harness, context)


__all__ = ["Runtime", "RuntimeSession"]
