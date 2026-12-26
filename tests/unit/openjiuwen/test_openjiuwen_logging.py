"""Unit tests for openJiuwen logging config rewriting."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from harnessdeck.harnesses.openjiuwen.support.logging import OpenJiuwenLogging


def _default_backend_config() -> dict[str, Any]:
    return {
        "backend": "default",
        "output": ["console", "file"],
        "interface_output": ["console", "file"],
        "prompt_builder_interface_output": ["console", "file"],
        "performance_output": ["console", "file"],
        "log_path": "./logs/",
    }


def test_rewrite_suppresses_console_and_file_by_default() -> None:
    config = _default_backend_config()
    OpenJiuwenLogging._rewrite(config, console_logs=False, log_dir=None)
    assert config["output"] == []
    assert config["interface_output"] == []
    assert config["prompt_builder_interface_output"] == []
    assert config["performance_output"] == []
    assert config["log_path"] == "./logs/"


def test_rewrite_routes_file_logs_to_configured_directory(tmp_path: Path) -> None:
    config = _default_backend_config()
    log_dir = tmp_path / "oj-logs"
    OpenJiuwenLogging._rewrite(config, console_logs=False, log_dir=str(log_dir))
    assert config["output"] == ["file"]
    assert config["performance_output"] == ["file"]
    assert config["log_path"] == str(log_dir.resolve()) + os.sep


def test_rewrite_can_keep_console_logs() -> None:
    config = _default_backend_config()
    OpenJiuwenLogging._rewrite(config, console_logs=True, log_dir=None)
    assert config["output"] == ["console"]


def test_rewrite_handles_loguru_style_sink_config() -> None:
    config: dict[str, Any] = {
        "backend": "loguru",
        "sinks": {
            "console": {"target": "stdout"},
            "app": {"target": "./logs/jiuwen.jsonl"},
        },
        "routes": {"common": ["console", "app"], "*": ["console", "app"]},
    }
    OpenJiuwenLogging._rewrite(config, console_logs=False, log_dir=None)
    assert config["sinks"] == {}
    assert config["routes"] == {"common": [], "*": []}

    with_dir: dict[str, Any] = {
        "backend": "loguru",
        "sinks": {
            "console": {"target": "stdout"},
            "app": {"target": "./logs/jiuwen.jsonl"},
        },
        "routes": {"common": ["console", "app"]},
    }
    log_dir = Path("C:/tmp/oj-logs")
    OpenJiuwenLogging._rewrite(with_dir, console_logs=False, log_dir=str(log_dir))
    assert list(with_dir["sinks"]) == ["app"]
    assert with_dir["routes"] == {"common": ["app"]}
