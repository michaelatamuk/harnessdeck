# Design plan: openJiuwen DeepAgent and PersistentAgent harness variants

Status: **`openjiuwen-deep` implemented and `openjiuwen-persistent` implemented
(deterministic integration tests; opt-in live validation passed 2026-12-30 with
`deepseek-v4-flash`: DeepAgent 3/3, PersistentAgent 8/8 including tools, approvals,
ask_user, workspace, structured output, and abort).** The existing
`openjiuwen` adapter wraps one `ReActAgent` per HarnessDeck cycle. This note describes
the openJiuwen runtime variants without weakening the Core contract. See
[openjiuwen-deep.md](harnesses/openjiuwen-deep.md) and
[openjiuwen-persistent.md](harnesses/openjiuwen-persistent.md) for the implemented
capability cards and remaining work.

## Proposed harness matrix

| Harness name | Runtime | Best for | First-release capability posture |
|---|---|---|---|
| `openjiuwen` (existing) | `ReActAgent` | Single run, simple tools, batch tasks, mid-turn steering | Keep current capabilities unchanged |
| `openjiuwen-deep` | `DeepAgent` | One autonomous multi-step run: workspace, native tools, subagents/rails when configured | Implemented first release: abort, checkpoint/resume, delete, host tools, MCP, structured output, approvals/user input; no steer/model switching yet |
| `openjiuwen-persistent` | `PersistentAgent` | Long-lived sessions across requests/restarts | Implemented: SQLite host state/event/budget store, checkpoint/resume, delete session, host/configured tools, approvals (incl. remember/session), ask_user pause/resume, `allowed_tools`, graceful abort, MCP, local skills, structured output, workspace read/write, window-management flag; `recovery_ref` continuation/steering blocked upstream |

Product harness order remains:

`claude → codex → deepseek → openjiuwen → openjiuwen-deep → openjiuwen-persistent → acp → mock`

Mock stays last. Control labels/hints:

- `openjiuwen` — single run
- `openjiuwen-deep` — DeepAgent run (implemented)
- `openjiuwen-persistent` — persistent session (implemented first release)

## `openjiuwen-deep` (DeepAgent)

### What changes relative to the ReActAgent adapter

`DeepAgent` wraps a `ReActAgent` with:

- task loop (`LoopCoordinator` / `TaskLoopController`)
- workspace
- subagents (`create_subagent`)
- rails / prompt assembly
- `follow_up`, `steer`, graceful `abort`
- state load/save against a `Session`

The adapter can initially reuse the existing openJiuwen support modules:

- lazy SDK loading / `OpenJiuwenRunnerLease`
- config parsing and model/temperature/reasoning mapping
- native and portable tool registration
- MCP registrar
- skill registrar
- structured output capture and rails
- checkpoint SQLite pool
- streaming event mapper and error classifier

### Mapping to the HarnessDeck contract

| Contract area | DeepAgent mapping |
|---|---|
| `open` | Build `DeepAgent` via `create_deep_agent` with mapped config and a session id |
| `send` / stream | Drive `DeepAgent.stream(...)`; normalize output/tool/usage events; report final result from the terminal round |
| `steer` | Call `DeepAgent.steer(msg, session)`; keep current turn alive |
| `follow_up` | Expose only if Core advertises it; otherwise keep follow-ups host-side |
| graceful abort | Call `DeepAgent.abort(session)` and settle the turn as `ABORTED` |
| checkpoints | Persist openJiuwen session state + adapter metadata; validate session/store on resume like the existing adapter |
| workspace | Pass `context.workspace` to DeepAgent workspace configuration (new config keys validated at open) |
| subagents / rails | Accept native subagent/rail configs; do not claim portable team/subagent events until mapped |
| approvals / user input | Reuse existing openJiuwen interaction mapping (native interrupts + optional approval rail) |

### Capability card (proposed)

Advertise what is actually implemented and tested:

- `steer`, `graceful_abort`, `checkpoint` / `persistent_session`, `delete_session`
- `host_tools`, `mcp_tools`, `model_selection` / `model_discovery`, `structured_output`
- optional host capabilities: `tool_approval`, `user_input`
- no `force_abort` / `pause_resume` until explicitly implemented

DeepAgent-only features (task loop, workspace, subagents, rails) are documented as
adapter capabilities/configuration, not silently promoted to portable Core features.

### Tests

- fake openJiuwen DeepAgent boundary using real option/state dataclasses
- conformance kit subset for all advertised capabilities
- task-loop event normalization, steer during an active multi-round run, abort
- subagent creation/configuration smoke tests
- checkpoint resume/delete and session-store validation
- live opt-in tests gated by environment flags

## `openjiuwen-persistent` (PersistentAgent)

> **Implementation status (2026-12-30): first-release minimal adapter shipped.**
> PersistentAgent requires `PersistentAgentSpec`, `PersistentBuildContext`,
> `PersistentPorts` (mandatory `CommitPort` and `BudgetPort`, plus a `BaseKVStore`
> window backend). The `openjiuwen-persistent` adapter now supplies a small
> SQLite-backed host implementing those ports and window/session state persistence,
> with deterministic tests for plain turns, multi-turn context carryover,
> checkpoint resume in a new adapter instance, session deletion, host/configured
> tools, approval pause/resume allow/deny/remember, `allowed_tools` denial,
> `ask_user` pause/resume, graceful abort, MCP, local skills, structured output,
> workspace read/write, window-management configuration, and model
> selection/discovery with checkpoint restore. Single-round mode
> remains: explicit `recovery_ref` continuation (upstream PA-12 seam still rejects),
> steering/pause_resume, and remote skills are still follow-up work.
> See [openjiuwen-persistent.md](harnesses/openjiuwen-persistent.md).

`PersistentAgent` is a host-oriented execution shell, not a simple agent session class.
The adapter must implement the host side of its ports rather than keeping a live agent
in-process for the whole HarnessDeck session.

### Host responsibilities

The adapter (or a reusable host package) must provide:

- **durable session state / window store** keyed by session and request
- **execution entries**: `execute_persistent_request`, `resume_persistent_request`,
  `abort_persistent_request`, `discard_persistent_confirmation`
- **workspace access port** and permission-aware read/write roots
- **knowledge port** (optional; empty/default if not configured)
- **group chat port** (only needed for group participation scenarios)
- **budget admission/report port** (map from adapter token/usage limits)
- **event recording**: synchronously record critical events (`tool.intent`, paused,
  final) and expose a consistent stream to HarnessDeck

### Mapping to the HarnessDeck contract

| Contract area | PersistentAgent mapping |
|---|---|
| `open` + session id | One HarnessDeck harness cycle = one PA Request/Execution; stable PA Session id across resume/continuation |
| `send` / stream | Drive `execute_persistent_request` (or resume entry) and iterate `AgentEvent` |
| approvals / user input | PA `paused(awaiting_confirmation)` ends the execution; adapter surfaces the pending interaction, then resumes via a new execution with `ConfirmReply` |
| checkpoint / resume | HarnessDeck checkpoint stores PA session/request/recovery references and fingerprint; resume calls the PA continuation entry, never a raw replay |
| pause/resume | Represent explicitly as paused request; unsupported if host store/recovery is missing |
| steering | Not advertised in the first release: PA normal follow-ups create new Requests rather than steering an active Execution |
| subagents / task loop | Not advertised in the first release: current PA execution scope is single-turn and rejects task-loop/subagent modes |
| workspace | Use PA workspace port; never silently share draft directories across sessions |
| tool side effects | Respect PA tool-intent rules; unknown outcomes must fail closed or require verification, never blind retry |

### Capability card (proposed)

- implemented: `checkpoint` / `persistent_session`, `delete_session`, `host_tools`,
  `mcp_tools`, `structured_output`, `graceful_abort`, `model_selection` /
  `model_discovery`, local skills, workspace read/write, window-management flag
- implemented optional host capabilities: `tool_approval` (including
  `approve_for_session` via `ApprovalResponse.remember`) and `user_input` (`ask_user`)
- not yet: remote skills
- **not advertised:** `steer`, `pause_resume`, task-loop, subagents, `force_abort`;
  explicit `recovery_ref` continuation blocked by upstream PA-12 seam

### Host storage

Use a dedicated SQLite namespace (separate tables or database) owned by the adapter,
not the Core checkpoint JSON blob. Persist:

- PA session state records and window archive metadata
- request/execution mapping to HarnessDeck `host_session_id` and checkpoint sequence
- pending confirmation/recovery references
- output/candidate metadata needed for safe handoff

Checkpoint resume must validate:

- HarnessDeck checkpoint harness/session fingerprint
- PA session/request/window identity
- host store version and tool/config binding

Any mismatch fails loudly with a checkpoint/continuation error.

## Rollout order

1. **Design spike + fake boundary** for both variants; add this plan to docs.
2. **Implement `openjiuwen-deep`** behind the optional `openjiuwen` extra; reuse existing
   config/runners; add fake-backed unit + conformance tests.
3. **Implement PA host storage + adapter** in slices:
   - open/send/stream/delete + checkpoint validation (done)
   - host/configured tools and confirmation pause/resume + `allowed_tools` (done)
   - MCP/local skills/structured output/ask_user/approve_for_session/abort (done)
   - workspace read/write and window-management flag (done)
   - remote skills and explicit `recovery_ref` continuation (blocked upstream)
   - optional group/budget ports
4. **Update Control labels/hints** and docs; do not auto-switch harnesses mid-task.
5. **Live validation** with openJiuwen versions that expose the required APIs; record
   versions in the harness docs.

## Explicit non-goals for the first release

- Making RA, DeepAgent, and PersistentAgent share one native session or checkpoint.
- Continuing an RA task through DeepAgent/PersistentAgent (cross-harness handoff needs
  a separate versioned bundle).
- Turning Control into a multi-tenant bot platform.
