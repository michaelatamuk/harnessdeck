"""Harness adapter discovery and registration."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from importlib.metadata import entry_points
from typing import Any, cast

from ..core.errors import ConfigurationError, HarnessNotFoundError
from ..core.models import HarnessInfo
from ..core.protocols import Harness, HarnessAdapter

HARNESS_ENTRY_POINT_GROUP = "harnessdeck.harnesses"
AdapterFactory = Callable[[], HarnessAdapter]


def _construct_adapter(factory: Any) -> Any:
    """Instantiate an adapter class or call a zero-argument factory."""

    try:
        return factory()
    except Exception as exc:
        raise TypeError(
            f"could not construct harness adapter: {type(exc).__name__}: {exc}"
        ) from exc


class HarnessRegistry:
    """A small, explicit registry of harness adapters.

    Third-party packages can publish a ``HarnessAdapter`` under the
    ``harnessdeck.harnesses`` entry-point group; in-process adapters can be
    registered directly with ``register``.
    """

    def __init__(self) -> None:
        self._adapters: dict[str, HarnessAdapter] = {}

    def register(
        self,
        adapter: HarnessAdapter | AdapterFactory,
        *,
        replace: bool = False,
    ) -> HarnessAdapter:
        """Register an adapter instance, an adapter class, or a zero-argument factory."""

        instance: Any = adapter
        if isinstance(instance, type):
            instance = _construct_adapter(instance)
        elif not hasattr(instance, "info") and not hasattr(instance, "create"):
            # A plain factory function/callable has neither adapter attribute.
            # Incomplete adapter objects (one attribute present) fall through to
            # validation so the error names the missing/bad member.
            if not callable(instance):
                raise TypeError(
                    "harness adapter must be an instance, a class, or a zero-argument factory"
                )
            instance = _construct_adapter(instance)
        info = getattr(instance, "info", None)
        if not isinstance(info, HarnessInfo):
            raise TypeError("harness adapter must expose .info as a HarnessInfo instance")
        if not callable(getattr(instance, "create", None)):
            raise TypeError("harness adapter must expose a callable create(config) method")
        adapter_instance = cast(HarnessAdapter, instance)
        name = info.name
        if name in self._adapters and not replace:
            raise ConfigurationError(f"harness {name!r} is already registered")
        self._adapters[name] = adapter_instance
        return adapter_instance

    def unregister(self, name: str) -> None:
        self._adapters.pop(name, None)

    def get(self, name: str) -> HarnessAdapter:
        try:
            return self._adapters[name]
        except KeyError as exc:
            known = ", ".join(self.names()) or "<none>"
            raise HarnessNotFoundError(f"unknown harness {name!r}; available: {known}") from exc

    def create(self, name: str, config: Mapping[str, Any] | None = None) -> Harness:
        return self.get(name).create(config)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._adapters))

    def infos(self) -> dict[str, HarnessInfo]:
        return {name: adapter.info for name, adapter in sorted(self._adapters.items())}

    def load_entry_points(self, group: str = HARNESS_ENTRY_POINT_GROUP) -> None:
        """Register installed harness adapters that are not already present.

        Built-in and explicitly registered adapters always win over an
        installed package with the same name.
        """

        for entry in entry_points(group=group):
            if entry.name in self._adapters:
                continue
            try:
                self.register(entry.load())
            except Exception as exc:
                raise ConfigurationError(
                    f"failed to load harness entry point {entry.name!r}: {exc}"
                ) from exc


def default_registry(*, load_entry_points: bool = True) -> HarnessRegistry:
    """Return a registry with HarnessDeck's built-in harness adapters."""

    from ..harnesses.acp import AcpAdapter
    from ..harnesses.claude import ClaudeAdapter
    from ..harnesses.codex import CodexAdapter
    from ..harnesses.deepseek import DeepSeekAdapter
    from ..harnesses.mock import MockAdapter
    from ..harnesses.openjiuwen import OpenJiuwenAdapter
    from ..harnesses.openjiuwen_deep import OpenJiuwenDeepAdapter
    from ..harnesses.openjiuwen_persistent import OpenJiuwenPersistentAdapter

    registry = HarnessRegistry()
    registry.register(MockAdapter())
    registry.register(OpenJiuwenAdapter())
    registry.register(OpenJiuwenDeepAdapter())
    registry.register(OpenJiuwenPersistentAdapter())
    registry.register(ClaudeAdapter())
    registry.register(CodexAdapter())
    registry.register(DeepSeekAdapter())
    registry.register(AcpAdapter())
    if load_entry_points:
        registry.load_entry_points()
    return registry


__all__ = [
    "HARNESS_ENTRY_POINT_GROUP",
    "AdapterFactory",
    "HarnessRegistry",
    "default_registry",
]
