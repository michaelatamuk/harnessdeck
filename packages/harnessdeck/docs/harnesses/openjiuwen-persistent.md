# openJiuwen PersistentAgent harness adapter (`openjiuwen-persistent`)

The `openjiuwen-persistent` harness runs openJiuwen `PersistentAgent` sessions with a
SQLite-backed host store. Use it when you want one long-lived session across multiple
HarnessDeck cycles/restarts rather than a single one-shot run.

Unsupported features fail loudly with `ConfigurationError` before startup.

## Installation and authentication

Same optional dependency and credentials as the `openjiuwen` adapter:

```bash
python -m pip install -e "packages/harnessdeck[openjiuwen]"
```

Select harness name `"openjiuwen-persistent"`. It requires an openJiuwen version that
exposes `openjiuwen.harness.persistent_agent`.

## What the first release supports

| Capability | Status |
|---|---|
| `checkpoint` / `persistent_session` | Yes - session state/window records persist in SQLite; a new adapter instance can resume the same PA session from a checkpoint |
| `delete_session` | Yes - removes the session's PA state/window keys and event log, then allocates a fresh native session id |
| `graceful_abort` | Yes - calls `abort_persistent_request` and consumes the native cancelled ending |
| `host_tools` / configured openJiuwen tools | Yes - exposed through PA `BuiltinToolSpec` providers and owner-scoped per execution; PA `tool.intent` / `tool.completed` map to HarnessDeck tool events |
| `tool_approval` (`require_tool_approval`) | Yes - PA permission pauses map to HarnessDeck approvals and resume with `resume_persistent_request`; `ApprovalResponse.remember=True` maps to PA `approve_for_session`; missing/failing handlers deny fail-closed |
| `allowed_tools` | Yes - unlisted tools are denied by the PA permission policy (`defaults.* = deny`) |
| `mcp_tools` | Yes - portable and native MCP servers are passed through PA `mcps` and mounted on the native agent; MCP resources are released on close |
| local skills | Yes - local skill files/directories are mounted through PA's `core.skill_use` rail; remote skills are not supported yet |
| `structured_output` | Yes - `output_schema` adds the PA `structured_output` tool; captured values populate `TurnResult.structured_output`, missing submissions fail the turn |
| user input (`ask_user`) | Yes - AskUserRail pauses map to HarnessDeck `user_inputs` and resume with answered/timed-out PA replies |
| window management | Yes via `persistent_window_management` - enables PA capacity rollover and session history. Upstream PA's model-facing `new_context` tool remains disabled by its code-level switch and is not exposed |
| workspace read/write | Yes via `persistent_workspace_read` / `persistent_workspace_write` - uses PA workspace access ports and guarded `read_file` / `list_files` / `write_file` / `edit_file` tools |
| `steer` / `pause_resume` | No - PA follow-ups create new Requests rather than steering an active Execution |
| `model_selection` / `model_discovery` | Yes - configured `models` options are listed; selecting a model/effort rebuilds the PA spec for subsequent turns, and selected model/effort are restored from checkpoints |
| subagents / task loop | No - PersistentAgent single-round mode only |
| explicit `recovery_ref` continuation | No - upstream `continuation_support` still rejects it as pending archive integration (PA-12) |

## Configuration

Accepts the common `openjiuwen` model, prompt, checkpoint, and logging configuration
keys (`OPENJIUWEN_*` fallbacks), plus:

| Key | Default / environment fallback | Meaning |
|---|---|---|
| `persistent_db_path` | `~/.harnessdeck/openjiuwen/persistent.db` (`OPENJIUWEN_PERSISTENT_DB`) | SQLite file holding PA window/session state, committed events, and budget receipts |
| `persistent_window_management` | `false` | Enable PA `window_management` feature (capacity rollover + session history) |
| `persistent_workspace_read` | `false` | Enable PA workspace read tools/ports using `HarnessContext.workspace` |
| `persistent_workspace_write` | `false` | Enable PA workspace write tools/ports (requires `persistent_workspace_read`) |

`require_tool_approval` and `allowed_tools` are translated into PA's published permission
policy snapshot and apply to configured, host, workspace, and MCP tools. Custom rails and
remote skills still raise `ConfigurationError` before startup.

## Host storage

The adapter ships a small SQLite host (`openjiuwen_persistent/host.py`) implementing:

- openJiuwen `BaseKVStore` for PA session state records and window archives
- `CommitPort.record` / `read_execution_log` for deduplicated PA execution events
- `BudgetPort.admit` / `report` (admit locally; store usage receipts)
- workspace read/write access ports when workspace features are enabled

Checkpoint data stores only the store fingerprint and model, never the database path or
credentials. Resuming with a different `persistent_db_path` is rejected unless configured
explicitly.

## Tool approval, user input, and pause/resume

When `require_tool_approval` is enabled, PA's permission rail pauses the execution before
a tool runs and emits `execution.paused(awaiting_confirmation)` with the intercepted calls.
Within the same HarnessDeck turn the adapter asks the host's approval handler for each call,
then resumes the PA Request with `resume_persistent_request` in a fresh execution under the
same request id and spec fingerprint. Approvals run the tool (emitting `tool.intent` /
`tool.completed`); rejections resume with host denial feedback so the model can continue
without executing the tool. `ApprovalResponse.remember=True` resumes with PA
`approve_for_session`, so later calls allowed by the same session do not prompt again.

When the model calls the built-in `ask_user` tool, the same PA pause path is routed to the
host `user_inputs` handler. Answers are returned as PA `AnswerResponse` entries keyed by
question text; an empty response is returned as `timed_out`. PA question pause/resume uses
the same spec fingerprint and request id as approval resume.

`abort(mode=GRACEFUL)` calls `abort_persistent_request` with `cancel` and consumes the
native `execution.final(cancelled)` ending instead of cancelling the generator abruptly.

## Workspace, window, MCP, skills, and structured output

- **Workspace read/write** mounts PA's guarded workspace rails. Only the directory supplied
  as `HarnessContext.workspace` is allowed; it must already exist.
- **Window management** enables PA's capacity-based rollover and session-history search.
  PA's own `ACTIVE_WINDOW_SWITCH_ENABLED` flag keeps the model-facing `new_context` tool off
  in this openJiuwen version; fallback guidance is still injected.
- **MCP** converts portable `McpServerSpec` entries (stdio or streamable HTTP) and native
  MCP configs into PA-native MCP configs. Child processes/servers are released on close.
- **Local skills** are validated like the `openjiuwen` adapter and mounted through PA's
  `core.skill_use` rail. Remote skills remain unsupported.
- **Structured output** registers `structured_output` as a PA tool provider and validates
  submissions against `output_schema`. The PA-specific path does not use the ReAct
  force-finish rail (PA's native result handling differs); the model finishes normally and
  the adapter serializes the captured value as the final text.

## How multi-request sessions work

Each HarnessDeck turn creates a new PA Request/Execution in the same PA session id:

1. first turn: new PA Request starts, window/state is saved to the SQLite backend;
2. next turn (same adapter or resumed adapter instance): a new PA Request loads the
   saved session state, so prior conversation context is preserved;
3. `delete_session()` clears that session's PA keys and events and starts a fresh id.

This is **new-request session continuity**, not PA's explicit `recovery_ref` continuation
path (which upstream openJiuwen still rejects as pending archive integration).

## Testing

- Deterministic integration tests run a real openJiuwen `PersistentAgent` against the
  fake OpenAI-compatible server: plain turn, multi-turn context carryover, checkpoint
  resume in a new adapter instance, session delete, tool lifecycle, approval allow/deny
  and `approve_for_session`, `allowed_tools` denial, `ask_user` pause/resume, graceful
  abort, window-management spec, workspace read/write, MCP stdio tool turn, local skills,
  structured output capture/missing failure, and unsupported configuration rejection.
- **Live validation passed (2026-12-30):** **8/8** opt-in live tests passed with
  `deepseek-v4-flash` over an OpenAI-compatible endpoint: multi-turn session memory,
  checkpoint resume across adapter instances, tool approval allow/deny,
  `approve_for_session` persistence, `ask_user` pause/resume, workspace read/write,
  structured output capture, and graceful abort. The live tests are opt-in
  (`OPENJIUWEN_MODEL_NAME`, `OPENJIUWEN_API_KEY`, `OPENJIUWEN_API_BASE`) and skipped in
  CI without credentials. MCP stdio and local skills are covered by deterministic
  integration tests; external MCP/skill services were not live-validated.

## Remaining PersistentAgent work

- explicit `recovery_ref` continuation and archive search (blocked upstream on PA-12)
- steering within an active Execution (PA has no equivalent control)
- remote skills
- subagents / task loop
- external MCP / remote skill service validation (local fixtures are deterministic-tested)
