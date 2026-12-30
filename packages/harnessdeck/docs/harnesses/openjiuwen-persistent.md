# openJiuwen PersistentAgent harness adapter (`openjiuwen-persistent`)

The `openjiuwen-persistent` harness runs openJiuwen `PersistentAgent` sessions with a
SQLite-backed host store. Use it when you want one long-lived session across multiple
HarnessDeck cycles/restarts rather than a single one-shot run.

First-release scope is deliberately narrow and fails loudly for unsupported features.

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
| `checkpoint` / `persistent_session` | Yes — session state/window records persist in SQLite; a new adapter instance can resume the same PA session from a checkpoint |
| `delete_session` | Yes — removes the session's PA state/window keys and event log, then allocates a fresh native session id |
| `host_tools` / configured openJiuwen tools | Yes — host tools and configured openJiuwen tools are exposed through PA `BuiltinToolSpec` providers and owner-scoped per execution; PA `tool.intent` / `tool.completed` map to HarnessDeck tool events |
| `tool_approval` (`require_tool_approval`) | Yes — PA permission pauses are mapped to HarnessDeck approvals and resumed with `resume_persistent_request`; a missing or failing approval handler denies fail-closed |
| `allowed_tools` | Yes — unlisted tools are denied by the PA permission policy |
| `graceful_abort` | No — not advertised yet |
| `steer` / `pause_resume` | No — not advertised |
| `mcp_tools` / skills / rails / structured output | No — passing MCP servers, rails, skills, remote skills, or an output schema raises `ConfigurationError` |
| `model_selection` / `model_discovery` | No — configured model only |
| user input (`ask_user`) | No — not advertised |
| subagents / task loop | No — PersistentAgent single-round mode only |

## Configuration

Accepts the common `openjiuwen` model, prompt, checkpoint, and logging configuration
keys (`OPENJIUWEN_*` fallbacks), plus:

| Key | Default / environment fallback | Meaning |
|---|---|---|
| `persistent_db_path` | `~/.harnessdeck/openjiuwen/persistent.db` (`OPENJIUWEN_PERSISTENT_DB`) | SQLite file holding PA window/session state, committed events, and budget receipts |

Additional keys not supported by this first release should be left unset; unsupported
MCP/skill/rail/structured-output settings raise `ConfigurationError` before startup.
`require_tool_approval` and `allowed_tools` are translated into PA's published permission
policy snapshot and work for both host and configured tools.

## Host storage

The adapter ships a small SQLite host (`openjiuwen_persistent/host.py`) implementing:

- openJiuwen `BaseKVStore` for PA session state records and window archives
- `CommitPort.record` / `read_execution_log` for deduplicated PA execution events
- `BudgetPort.admit` / `report` (admit locally; store usage receipts)

Checkpoint data stores only the store fingerprint and model, never the database path or
credentials. Resuming with a different `persistent_db_path` is rejected unless configured
explicitly.

## Tool approval and pause/resume

When `require_tool_approval` is enabled, PA's permission rail pauses the execution before
a tool runs and emits `execution.paused(awaiting_confirmation)` with the intercepted calls.
Within the same HarnessDeck turn the adapter asks the host's approval handler for each call,
then resumes the PA Request with `resume_persistent_request` in a fresh execution under the
same request id and spec fingerprint. Approvals run the tool (emitting `tool.intent` /
`tool.completed`); rejections resume with host denial feedback so the model can continue
without executing the tool. PA does not expose `approve_for_session` through HarnessDeck's
binary approval response yet, and a missing approval handler rejects fail-closed.

## How multi-request sessions work

Each HarnessDeck turn creates a new PA Request/Execution in the same PA session id:

1. first turn: new PA Request starts, window/state is saved to the SQLite backend;
2. next turn (same adapter or resumed adapter instance): a new PA Request loads the
   saved session state, so prior conversation context is preserved;
3. `delete_session()` clears that session's PA keys and events and starts a fresh id.

This is **new-request session continuity**, not PA's explicit `recovery_ref` continuation
path (which openJiuwen still marks as pending archive integration).

## Testing

- Deterministic integration tests run a real openJiuwen `PersistentAgent` against the
  fake OpenAI-compatible server: plain turn, multi-turn context carryover, checkpoint
  resume in a new adapter instance, session delete, tool turn with lifecycle events,
  approval allow/deny pause/resume, `allowed_tools` denial, and rejection of unsupported
  configuration.
- **Live validation passed (2026-12-30):** 2/2 opt-in live tests passed with
  `deepseek-v4-flash` over an OpenAI-compatible endpoint: multi-turn session memory
  (`COBALT-731`) and checkpoint resume across adapter instances (`SILVER-482`). The live
  tests are opt-in (`OPENJIUWEN_MODEL_NAME`, `OPENJIUWEN_API_KEY`,
  `OPENJIUWEN_API_BASE`) and skipped in CI without credentials. Live validation of the
  PA tool/approval path is still pending.

## Remaining PersistentAgent work

- PA user-input (`ask_user`) question pause/resume mapped to HarnessDeck user input
- `approve_for_session` via a host capability beyond binary approval
- explicit `recovery_ref` continuation and archive search
- MCP / skills / structured output through PA
- workspace/knowledge/group ports and window management features
- steering/abort controls and model switching
