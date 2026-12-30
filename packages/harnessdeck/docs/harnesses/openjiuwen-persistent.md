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
| `graceful_abort` | No — not advertised yet |
| `steer` / `pause_resume` | No — not advertised |
| `host_tools` / `mcp_tools` / skills / rails / structured output | No — passing tools, MCP servers, rails, skills, output schema, or tool-approval policy raises `ConfigurationError` |
| `model_selection` / `model_discovery` | No — configured model only |
| approvals / user input | No — not advertised; confirmation-pause resume is not exposed yet |
| subagents / task loop | No — PersistentAgent single-round mode only |

## Configuration

Accepts the common `openjiuwen` model, prompt, checkpoint, and logging configuration
keys (`OPENJIUWEN_*` fallbacks), plus:

| Key | Default / environment fallback | Meaning |
|---|---|---|
| `persistent_db_path` | `~/.harnessdeck/openjiuwen/persistent.db` (`OPENJIUWEN_PERSISTENT_DB`) | SQLite file holding PA window/session state, committed events, and budget receipts |

Additional keys not supported by this first release should be left unset; unsupported
tool/MCP/skill/rail/structured-output settings raise `ConfigurationError` before startup.

## Host storage

The adapter ships a small SQLite host (`openjiuwen_persistent/host.py`) implementing:

- openJiuwen `BaseKVStore` for PA session state records and window archives
- `CommitPort.record` / `read_execution_log` for deduplicated PA execution events
- `BudgetPort.admit` / `report` (admit locally; store usage receipts)

Checkpoint data stores only the store fingerprint and model, never the database path or
credentials. Resuming with a different `persistent_db_path` is rejected unless configured
explicitly.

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
  resume in a new adapter instance, session delete, and rejection of unsupported tool
  configuration.
- **Live validation passed (2026-12-30):** 2/2 opt-in live tests passed with
  `deepseek-v4-flash` over an OpenAI-compatible endpoint: multi-turn session memory
  (`COBALT-731`) and checkpoint resume across adapter instances (`SILVER-482`). The live
  tests are opt-in (`OPENJIUWEN_MODEL_NAME`, `OPENJIUWEN_API_KEY`,
  `OPENJIUWEN_API_BASE`) and skipped in CI without credentials.

## Remaining PersistentAgent work

- confirmation pause/resume mapped to HarnessDeck approvals/user input
- explicit `recovery_ref` continuation and archive search
- host tools / MCP / skills / structured output through PA
- workspace/knowledge/group ports and window management features
- steering/abort controls and model switching
