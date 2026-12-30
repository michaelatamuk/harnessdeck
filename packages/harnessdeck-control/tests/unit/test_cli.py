"""Unit tests for the hd-control CLI entry point."""

from __future__ import annotations

import pytest

from harnessdeck_control import __version__
from harnessdeck_control.cli import main


def test_cli_version() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0


def test_cli_without_args_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "hd-control" in out
    assert __version__


def test_cli_rejects_invalid_token_owner_configuration() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["serve", "--token-owner", "missing-equals"])
    assert excinfo.value.code == 2
    with pytest.raises(SystemExit) as excinfo:
        main(["serve", "--token", "shared", "--token-owner", "alice=token-a"])
    assert excinfo.value.code == 2
