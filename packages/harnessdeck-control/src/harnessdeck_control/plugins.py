"""Typed plugin and profile composition for HarnessDeck Control."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from importlib import import_module
from importlib.metadata import entry_points
from typing import TYPE_CHECKING, Any, Protocol, cast, runtime_checkable

from .domain import ValidationError

if TYPE_CHECKING:
    from .service import ControlService

PLUGIN_ENTRY_POINT_GROUP = "harnessdeck_control.plugins"


@runtime_checkable
class ControlPlugin(Protocol):
    """Typed lifecycle contract for an optional Control extension."""

    name: str

    def on_start(self, service: ControlService) -> None:
        """Attach to a starting ControlService (register listeners, etc.)."""

    def on_stop(self, service: ControlService) -> None:
        """Release resources when the ControlService stops."""


class BaseControlPlugin:
    """Convenience base class with no-op lifecycle hooks."""

    name = "plugin"

    def on_start(self, service: ControlService) -> None:
        _ = service

    def on_stop(self, service: ControlService) -> None:
        _ = service


@dataclass(frozen=True, slots=True)
class ControlProfile:
    """A named composition of Control options and plugins."""

    name: str = "default"
    plugins: tuple[ControlPlugin, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValidationError("profile name must be a non-empty string")
        object.__setattr__(self, "name", self.name.strip())
        plugins: list[ControlPlugin] = []
        seen: set[str] = set()
        for plugin in self.plugins:
            validate_plugin(plugin)
            if plugin.name in seen:
                raise ValidationError(f"duplicate plugin name: {plugin.name!r}")
            seen.add(plugin.name)
            plugins.append(plugin)
        object.__setattr__(self, "plugins", tuple(plugins))


def validate_plugin(plugin: Any) -> ControlPlugin:
    name = getattr(plugin, "name", None)
    if not isinstance(name, str) or not name.strip():
        raise ValidationError("plugin must expose a non-empty string name")
    if not callable(getattr(plugin, "on_start", None)) or not callable(
        getattr(plugin, "on_stop", None)
    ):
        raise ValidationError(
            f"plugin {name!r} must implement on_start(service) and on_stop(service)"
        )
    return cast(ControlPlugin, plugin)


def _construct_plugin(factory: Any) -> Any:
    if isinstance(factory, type) or not callable(factory):
        return factory
    try:
        return factory()
    except TypeError:
        return factory


def load_plugin(spec: str) -> ControlPlugin:
    """Load a plugin from ``module:attribute`` (class or zero-argument factory)."""

    if not isinstance(spec, str) or ":" not in spec:
        raise ValidationError("plugin spec must be formatted as module:attribute")
    module_name, _, attribute = spec.partition(":")
    module_name = module_name.strip()
    attribute = attribute.strip()
    if not module_name or not attribute:
        raise ValidationError("plugin spec must be formatted as module:attribute")
    try:
        module = import_module(module_name)
    except Exception as exc:
        raise ValidationError(f"could not import plugin module {module_name!r}: {exc}") from None
    try:
        target = getattr(module, attribute)
    except AttributeError:
        raise ValidationError(f"plugin attribute not found: {spec!r}") from None
    if isinstance(target, type):
        try:
            candidate: Any = target()
        except Exception as exc:
            raise ValidationError(f"could not construct plugin {spec!r}: {exc}") from None
    else:
        candidate = _construct_plugin(target)
    if isinstance(candidate, type):
        raise ValidationError(f"plugin {spec!r} did not resolve to an instance")
    return validate_plugin(candidate)


def load_entry_point_plugins(
    group: str = PLUGIN_ENTRY_POINT_GROUP,
) -> tuple[ControlPlugin, ...]:
    """Load installed plugin entry points in the given group."""

    plugins: list[ControlPlugin] = []
    for entry in entry_points(group=group):
        try:
            loaded = _construct_plugin(entry.load())
        except Exception:
            continue
        if isinstance(loaded, type):
            try:
                loaded = loaded()
            except Exception:
                continue
        try:
            plugins.append(validate_plugin(loaded))
        except ValidationError:
            continue
    return tuple(plugins)


def load_plugins(specs: Sequence[str] | None) -> tuple[ControlPlugin, ...]:
    """Load plugins from CLI-style ``module:attribute`` specs."""

    return tuple(load_plugin(spec) for spec in specs or ())


__all__ = [
    "PLUGIN_ENTRY_POINT_GROUP",
    "BaseControlPlugin",
    "ControlPlugin",
    "ControlProfile",
    "load_entry_point_plugins",
    "load_plugin",
    "load_plugins",
    "validate_plugin",
]
