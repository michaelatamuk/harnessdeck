from __future__ import annotations

import json

from harnessdeck.cli import main
from harnessdeck.core import TurnPhase, event_from_dict


def test_harnesses_lists_mock(capsys) -> None:
    assert main(["harnesses"]) == 0
    output = capsys.readouterr().out
    assert "HARNESS" in output
    assert "mock" in output
    assert "Deterministic in-memory harness" in output


def test_capabilities_for_one_harness(capsys) -> None:
    assert main(["capabilities", "mock"]) == 0
    output = capsys.readouterr().out
    assert "mock 0.1.0" in output
    assert "protocol: 0.1" in output
    assert "checkpoint" in output
    assert "tool_approval" in output


def test_capabilities_for_all_harnesses(capsys) -> None:
    assert main(["capabilities"]) == 0
    output = capsys.readouterr().out
    assert "mock 0.1.0" in output


def test_unknown_harness_returns_error(capsys) -> None:
    assert main(["capabilities", "does-not-exist"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unknown harness" in captured.err


def test_run_human_output(capsys) -> None:
    assert main(["run", "--harness", "mock", "hello", "deck"]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "Echo: hello deck"
    assert captured.err == ""


def test_run_json_output(capsys) -> None:
    assert main(["run", "--harness", "mock", "--json", "hello"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    event_types = [line["event"]["type"] for line in lines]
    assert "output" in event_types
    assert "turn" in event_types
    terminal = event_from_dict(lines[-1])
    payload = terminal.payload
    assert payload.phase is TurnPhase.FINISHED
    assert payload.result is not None and payload.result.final_text == "Echo: hello"


def test_run_failure_returns_nonzero(capsys) -> None:
    assert main(["run", "--harness", "mock", "fail", "deliberate"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "[failed]" in captured.err
    assert "mock failure: deliberate" in captured.err


def test_run_tool_without_approval_fails_closed(capsys) -> None:
    assert main(["run", "--harness", "mock", 'tool:guarded {"approval": true}']) == 0
    captured = capsys.readouterr()
    assert "Tool denied: guarded" in captured.out
    assert "[tool:failed]" in captured.err
    assert "no approval handler" in captured.err


def test_run_tool_with_approval_flag(capsys) -> None:
    assert main(["run", "--harness", "mock", "--approve-tools", 'tool:guarded {"approval": true}']) == 0
    captured = capsys.readouterr()
    assert "Tool guarded completed" in captured.out
    assert "[tool:done]" in captured.err
