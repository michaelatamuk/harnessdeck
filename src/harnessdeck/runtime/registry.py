"""Driver discovery and registration."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from importlib.metadata import entry_points
from typing import Any, cast

from ..core.errors import ConfigurationError, DriverNotFoundError
from ..core.models import ProviderInfo
from ..core.protocol import Harness, HarnessProvider

DRIVER_ENTRY_POINT_GROUP = "harnessdeck.drivers"
ProviderFactory = Callable[[], HarnessProvider]


class ProviderRegistry:
    """A small, explicit registry of harness drivers.

    Third-party packages can publish a ``HarnessProvider`` under the
    ``harnessdeck.drivers`` entry-point group; in-process providers can be
    registered directly with ``register``.
    """

    def __init__(self) -> None:
        self._providers: dict[str, HarnessProvider] = {}

    def register(
        self,
        provider: HarnessProvider | ProviderFactory,
        *,
        replace: bool = False,
    ) -> HarnessProvider:
        """Register a provider instance or zero-argument factory."""

        instance: Any = provider
        if not (hasattr(instance, "info") and hasattr(instance, "create")):
            if not callable(instance):
                raise TypeError("provider must expose info/create or be a zero-argument factory")
            instance = instance()
        if not (hasattr(instance, "info") and hasattr(instance, "create")):
            raise TypeError("provider factory did not return a HarnessProvider")
        provider_instance = cast(HarnessProvider, instance)
        info: ProviderInfo = provider_instance.info
        name = info.name
        if name in self._providers and not replace:
            raise ConfigurationError(f"driver {name!r} is already registered")
        self._providers[name] = provider_instance
        return provider_instance

    def unregister(self, name: str) -> None:
        self._providers.pop(name, None)

    def get(self, name: str) -> HarnessProvider:
        try:
            return self._providers[name]
        except KeyError as exc:
            known = ", ".join(self.names()) or "<none>"
            raise DriverNotFoundError(f"unknown driver {name!r}; available: {known}") from exc

    def create(self, name: str, config: Mapping[str, Any] | None = None) -> Harness:
        return self.get(name).create(config)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._providers))

    def infos(self) -> dict[str, ProviderInfo]:
        return {name: provider.info for name, provider in sorted(self._providers.items())}

    def load_entry_points(self, group: str = DRIVER_ENTRY_POINT_GROUP) -> None:
        """Register installed providers that are not already present.

        Built-in and explicitly registered providers always win over an
        installed package with the same name.
        """

        for entry in entry_points(group=group):
            if entry.name in self._providers:
                continue
            try:
                self.register(entry.load())
            except Exception as exc:
                raise ConfigurationError(f"failed to load driver entry point {entry.name!r}: {exc}") from exc


def default_registry(*, load_entry_points: bool = True) -> ProviderRegistry:
    """Return a registry with HarnessDeck's built-in drivers."""

    from ..drivers.mock import MockProvider
    from ..drivers.openjiuwen import OpenJiuwenProvider

    registry = ProviderRegistry()
    registry.register(MockProvider())
    registry.register(OpenJiuwenProvider())
    if load_entry_points:
        registry.load_entry_points()
    return registry


__all__ = ["DRIVER_ENTRY_POINT_GROUP", "ProviderFactory", "ProviderRegistry", "default_registry"]
