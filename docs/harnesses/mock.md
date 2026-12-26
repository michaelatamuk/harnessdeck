# mock harness adapter

The built-in `mock` harness is a deterministic in-memory harness used by the
CLI demos, examples, and the executable contract tests. It needs no credentials
or optional dependencies and runs entirely in-process.

## Capabilities

| Capability / host service | Status |
|---|---|
| `steer` | Yes - steering text is collected and appended to the active turn result |
| `graceful_abort` / `force_abort` | Yes - active turns stop at the next chunk or wait point; stop uses graceful abort first, then force-cancels |
| `pause_resume` | Yes - `pause()` suspends the active turn at chunk/sleep boundaries; `resume()` continues it |
| `checkpoint` / `persistent_session` | Yes - sessions live in the adapter's in-memory store and resume across harness cycles while that adapter instance exists |
| `delete_session` | Yes - `delete_session()` removes the current in-memory session, resets model/effort, and starts a fresh native session id |
| `host_tools` | Yes - portable `HostTool`s via `HarnessContext.tools` / `Runtime.open(tools=...)`, plus built-in simulated tool calls with lifecycle events and optional approval |
| `model_selection` / `model_discovery` | Yes - `mock-fast` and `mock-smart` with efforts |
| Host `tool_approval` (optional) | Yes - tools tagged with `"approval": true` call the approval handler and fail closed if missing or failing |
| Host `user_input` (optional) | Yes - the `ask:<question>` command calls the user-input handler |
| `mcp_tools` | No - use `openjiuwen` or a real adapter |
| `structured_output` / `budgets` / `hooks` | No - not part of the current core contract |

Required host capabilities: none. `TOOL_APPROVAL` and `USER_INPUT` are optional.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `event_buffer_capacity` | `1024` | Bounded event channel capacity (positive integer) |
| `chunk_delay` | `0.001` | Delay in seconds between streamed answer chunks (non-negative number) |

Unknown keys raise `ConfigurationError`.

## Prompt commands

`send(...)` accepts either a plain string or JSON-serializable content (non-text
content is rendered as compact JSON). Text commands are intentionally small and
deterministic:

| Prompt | Behavior |
|---|---|
| any plain text | echoes `Echo: <text>` in streamed chunks |
| `remember <value>` | stores `<value>` in the session and replies `Stored: <value>` |
| `recall` | replies `Memory: <value>` or `Memory: <empty>` |
| `fail <detail>` | fails the turn with `HarnessTurnError(code="mock_failure", retryable=True)` |
| `slow <delay_s> <chunk_count>` | emits `tick-<n> ` chunks with the given delay, then `Slow done.` (and any steered text) |
| `tool:<name> <json-object>` | emits `ToolEvent(STARTED)`, optionally requests approval, then `COMPLETED` or `FAILED`; invokes a matching `HostTool` if registered, otherwise uses the built-in echo tool |
| `ask:<question>` | calls the user-input handler and replies `User answered: <text>` |
| `ask:` (empty) | fails the turn with `code="bad_request"` |

Tool arguments with `"approval": true` request host approval. For built-in echo
calls, approved calls return `{"echo": arguments, "approved": true}`; for
portable `HostTool`s the control-only `approval` key is stripped before the
handler receives keyword arguments, and the handler's return value becomes the
tool result. Handler exceptions emit `ToolEvent(FAILED)` and finish the turn
with `Tool <name> failed: ...`. Denied calls emit `ToolEvent(FAILED)` and finish
with a `Tool denied: ...` message. Invalid JSON/syntax produces a structured
failed turn and the session recovers.

## Pause and resume

`pause()` requires an active turn and moves `RUNNING -> PAUSED`; the next
streamed chunk or sleep waits until `resume()` returns `PAUSED -> RUNNING`.
Sending input while paused raises `StateError`. `abort()` and `stop()` work while
paused: the turn terminates as `ABORTED` and the harness recovers to `IDLE` (or
stops). Calling `pause()` outside an active turn or `resume()` when not paused
raises `StateError`.

## Host interactions

- **Approvals:** provide `context.approvals`. The mock calls it only for tool
  arguments containing `"approval": true`. With no handler, the call fails
  closed (`no approval handler is configured`). If the handler raises, the call
  fails closed with `approval handler failed` and the exception text is not
  exposed. Aborting the turn cancels a pending approval handler and aborts the
  turn.
- **User input:** provide `context.user_inputs`; the `ask:` command sends a
  `UserInputRequest(request_id, prompt)`. The response `text` (or JSON-encoded
  `answers`) becomes the turn reply. Without a handler the turn fails with
  `code="user_input_unavailable"`; handler errors become
  `code="user_input_handler_failed"`; abort cancels a pending handler.

## Models

`list_models()` returns:

- `mock-fast` (efforts `low`, `medium`), the default;
- `mock-smart` (efforts `low`, `high`).

`set_model(ModelSelection(model=..., effort=...))` validates both values against
the catalog and applies them to subsequent turns; failed selections do not
mutate the current selection. The model and effort appear in
`TurnResult.metadata`. Selected model/effort are stored in session state and in
checkpoint data.

## Checkpoints and sessions

- `start()` creates a `mock-<12 hex>` session and stores it in the adapter's
  session map. `MockAdapter` instances own their session store; a new adapter
  instance (or a new process) does not see old in-memory sessions.
- `export_checkpoint()` returns `data={"history_length": ..., "model": ...}`.
- `ResumePolicy.REQUIRE` fails with `CheckpointError` when the native session is
  absent from the adapter store.
- `ResumePolicy.IF_AVAILABLE` falls back to a fresh session when the session is
  missing.
- `ResumePolicy.NEW` ignores the checkpoint.
- Ownership validation (harness name, `agent_id`, `host_session_id`) is shared
  with every adapter.
- `delete_session()` requires an `IDLE` started harness; it removes the current
  session from the adapter store, clears `export_checkpoint()`, resets
  model/effort selection, and creates a fresh `mock-<hex>` session id so old
  checkpoints cannot resume it.

## Testing

The mock runs the packaged conformance suite from `harnessdeck.testing` through
`tests/contract/mock_conformance_profile.py` and
`tests/contract/test_conformance_mock.py`; the openJiuwen adapter runs the same
`ALL_CHECKS` list through its own profile. `tests/contract/test_harness_contract.py`
keeps mock-specific behavioral tests for exact prompt commands, pause/resume,
and host-tool control flags.

Together they cover lifecycle and idempotent stop, single-consumer event lease,
streamed text, follow-up serialization, steering, abort/recovery, structured
failures, tool lifecycles, approval allow/deny/fail-closed/exception/abort,
user input, pause/resume, checkpoint validation, model selection, and
stop-while-paused.

## Limitations

The mock is a deterministic test double, not a real agent runtime: it has no
real model, MCP, hooks, structured output, budgets, or durable disk persistence.
