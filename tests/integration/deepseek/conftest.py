"""Shared fixtures for DeepSeek Harness adapter integration tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("deepseek_harness")

import harnessdeck.harnesses.deepseek.connection as deepseek_connection_module
from harnessdeck.harnesses.deepseek.support.sdk import load_deepseek_sdk

FAKE_RUNTIME_MODULE = "tests.integration.fixtures.deepseek_fake"


def _fake_runtime_sdk() -> dict[str, Any]:
    sdk = dict(load_deepseek_sdk())
    real_cls = sdk["DeepSeekHarness"]

    class _FakeRuntimeHarness(real_cls):  # type: ignore[misc,valid-type]
        """Mirror the SDK launch arguments while spawning the fake runtime."""

        def __init__(self, config: Any = None, **kwargs: Any) -> None:
            kwargs.pop("_launch_args", None)
            args: list[str] = [sys.executable, "-m", FAKE_RUNTIME_MODULE]
            if config is not None:
                args.extend(["--profile", config.profile])
                for patch in config.patches:
                    args.extend(["--patch", str(Path(patch).expanduser().resolve())])
                env = dict(config.env)
                dsh_home = (
                    config.dsh_home
                    or env.get("DSH_HOME")
                    or os.environ.get("DSH_HOME")
                )
                if isinstance(dsh_home, str) and dsh_home.strip():
                    env["DSH_HOME"] = str(Path(dsh_home).expanduser().resolve())
                config.env = env
            super().__init__(config, _launch_args=tuple(args), **kwargs)

    sdk["DeepSeekHarness"] = _FakeRuntimeHarness
    return sdk


@pytest.fixture
def deepseek_fake_launcher(monkeypatch: pytest.MonkeyPatch) -> None:
    """Patch the adapter SDK loader so the real SDK launches the fake runtime."""

    sdk = _fake_runtime_sdk()
    monkeypatch.setattr(deepseek_connection_module, "load_deepseek_sdk", lambda: sdk)


@pytest.fixture
def deepseek_state_file(tmp_path: Path) -> Path:
    return tmp_path / "deepseek_fake_state.json"
