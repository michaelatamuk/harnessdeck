"""Process-global openJiuwen log routing for the adapter lifecycle."""

from __future__ import annotations

import copy
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_OUTPUT_KEYS = ("output", "interface_output", "prompt_builder_interface_output", "performance_output")


class OpenJiuwenLogging:
    """Apply and restore an openJiuwen logging snapshot around a harness lease."""

    @classmethod
    def apply(cls, *, console_logs: bool = False, log_dir: str | None = None) -> dict[str, Any] | None:
        """Silence console logs by default and optionally route file logs to ``log_dir``."""

        try:
            from openjiuwen.core.common.logging.log_config import (
                configure_log_config,
                get_log_config_snapshot,
            )
        except ImportError:  # pragma: no cover - optional dependency
            return None
        try:
            snapshot = dict(get_log_config_snapshot())
            updated = copy.deepcopy(snapshot)
            cls._rewrite(updated, console_logs=console_logs, log_dir=log_dir)
            configure_log_config(updated)
            return snapshot
        except Exception:  # pragma: no cover - logging must never break a harness
            return None

    @classmethod
    def restore(cls, snapshot: Mapping[str, Any] | None) -> None:
        """Restore a snapshot returned by :meth:`apply`."""

        if snapshot is None:
            return
        try:
            from openjiuwen.core.common.logging.log_config import configure_log_config

            configure_log_config(dict(snapshot))
        except Exception:  # pragma: no cover - best effort cleanup
            return None

    @staticmethod
    def _rewrite(config: dict[str, Any], *, console_logs: bool, log_dir: str | None) -> None:
        if isinstance(config.get("sinks"), Mapping):
            sinks = dict(config["sinks"])
            for name, sink in list(sinks.items()):
                target = sink.get("target") if isinstance(sink, Mapping) else None
                is_console = target in {"stdout", "stderr"}
                drop_console = is_console and not console_logs
                drop_file = log_dir is None and not is_console
                if drop_console or drop_file:
                    sinks.pop(name, None)
            config["sinks"] = sinks
            if log_dir is not None:
                config["log_path"] = str(Path(log_dir).expanduser().resolve()) + os.sep
            routes = config.get("routes")
            if isinstance(routes, Mapping):
                config["routes"] = {
                    key: [name for name in names if name in sinks]
                    for key, names in routes.items()
                }
            return
        for key in _OUTPUT_KEYS:
            if key not in config:
                continue
            outputs: list[str] = []
            if console_logs:
                outputs.append("console")
            if log_dir is not None:
                outputs.append("file")
            config[key] = outputs
        if log_dir is not None:
            config["log_path"] = str(Path(log_dir).expanduser().resolve()) + os.sep


__all__ = ["OpenJiuwenLogging"]
