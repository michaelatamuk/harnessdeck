# HarnessDeck architecture

## Purpose

HarnessDeck is a **harness control plane**, not an agent framework and not a
model gateway. It standardizes how a host creates, drives, observes, approves,
cancels, and resumes a single-agent harness while leaving model reasoning and
native tools to the harness adapter.

The layer boundary is intentional:

```text
Application / UI / API
        |
Runtime facade (Runtime, RuntimeSession)
        |
Core contract (Harness, HarnessAdapter, events, interactions, checkpoints)
        |
BaseHarness supervisor (state machine, queueing, event ordering)
        |
Harness adapters (mock, openjiuwen, claude, codex, deepseek, acp, ...)
        |
Vendor SDK / CLI / JSON-RPC process
```

Vocabulary follows the agent-harness ecosystem (AI SDK Harnesses, Coder ACP,
VS Code agent harnesses):

- **Harness**: the complete agent runtime being operated, such as Claude Code,
  Codex, openJiuwen, or DeepSeek Harness.
- **Harness adapter**: the package that connects one harness runtime to the
  HarnessDeck contract. Adapters live under `src/harnessdeck/harnesses/`.
- **Model provider**: the LLM API used by a harness or adapter. This is a
  separate concept and is never called a harness or a driver.

## Related ADRs

- [ADR 0001: Core contract shape](adr/0001-core-contract.md)
- [ADR 0002: Harness adapter naming](adr/0002-harness-adapter-naming.md)
- [ADR 0003: Layer boundary — harness control plane below orchestration layers](adr/0003-layer-boundary.md)

## Design principles

1. **Independent core.** The core is pure Python 3.11+ standard library and does
   not import any vendor SDK. Harness adapters are optional and loaded lazily.
2. **Capability negotiation over silent emulation.** Optional operations are
   advertised in `HarnessInfo.capabilities`. An unsupported operation raises
   `UnsupportedCapabilityError`; it is never approximated.
3. **One logical event channel.** `events()` is cycle-long and
   `turn_events()` is a finite view over the same single-consumer queue. A
   second active consumer raises `StateError`.
4. **Events are not interactions.** Approvals, user questions, elicitations,
   and dynamic tool calls need a response before the adapter can continue and
   therefore use a separate request/response channel.
5. **Checkpoints are opaque.** A checkpoint records harness identity, schema
   version, ownership, sequence, and adapter-owned data. Only its harness
   adapter may interpret `data`.
6. **Adapter config is the explicit escape hatch.** Common fields live on the
   contract; native features stay under `config` and are validated by the
   adapter.
7. **Fail closed on approvals.** Missing handler, denied request, or malformed
   response must block the tool, never silently allow it.
8. **Small, domain-grouped modules.** One primary class per module. Packages
   with many modules are split into meaningfully named subpackages; each
   package's `__init__.py` re-exports its public surface.

## Core contract

`Harness` exposes:

| Member | Meaning |
|---|---|
| `info` | `HarnessInfo`: name, version, protocol version, capabilities, host requirements |
| `state` | `NEW`, `IDLE`, `RUNNING`, `PAUSED`, `STOPPED`, `FAILED` |
| `native_session_id` | harness-native session/thread ID after startup |
| `start(context)` | validate host capabilities, open session, settle in `IDLE` |
| `stop()` | idempotent shutdown; aborts active work when necessary and drops accepted queued follow-ups without emitting turn events for them |
| `send(input, mode)` | accept `AUTO`, `FOLLOW_UP`, or `STEER`; returns `SendReceipt` |
| `events()` / `turn_events(turn_id)` | ordered observation stream(s) |
| `abort(mode)` | request `GRACEFUL` or `FORCE` cancellation |
| `pause()` / `resume()` | optional, requires `PAUSE_RESUME` |
| `export_checkpoint()` | latest opaque checkpoint or `None` |
| `list_models()` / `set_model(selection)` | optional model control |

`HarnessAdapter` exposes `info` and `create(config)`. Registration is handled by
`HarnessRegistry`; third-party packages may publish under the
`harnessdeck.harnesses` entry-point group. See
[harness-adapters.md](harness-adapters.md) for the technical plugin mechanism
and enforcement layers.

## Portable host resources

`Runtime.open(..., tools=[...], mcp_servers=[...], skills=[...])` accepts
adapter-independent declarations and passes them to adapters through
`HarnessContext`:

- `HostTool`: `name`, `description`, JSON-schema `input_schema`, and a sync or
  async `handler(**arguments)`. Adapters advertising `Capability.HOST_TOOLS`
  register the tool and emit normalized `ToolEvent`s. The mock harness executes
  `tool:<name> <json>` against `context.tools`; the openJiuwen adapter wraps
  each `HostTool` as a native `LocalFunction`/`ToolCard`. Native tool objects in
  adapter `config["tools"]` remain available as an escape hatch.
- `McpServerSpec` + `McpTransport` (`stdio` or `streamable-http`): portable MCP
  server declaration (`name`, `command`/`args`/`env`/`cwd` or `url`/`headers`,
  optional `timeout_s`). Adapters advertising `Capability.MCP_TOOLS` translate
  it into their native MCP configuration. Native MCP config objects stay
  available through adapter-specific config (for example openJiuwen's
  `McpServerConfig`).
- `Skill`: `name`, optional `description`, and `instructions`, either inline or
  loaded from a skill directory containing `SKILL.md` / a direct `SKILL.md`
  file (frontmatter may set `name` and `description`). The runtime validates
  skill names and composes skills into `HarnessContext.instructions`, so every
  adapter receives the same prompt text. Portable skills are not native skill
  discovery or file bundling; adapter-native skill config/input remains
  available separately.

Duplicate tool, MCP server, or skill names, in a single declaration list or
across portable + native config, are rejected before execution. Portable skills
carry prompt text only (`SKILL.md`), not neighboring files.

## Turn lifecycle

```text
IDLE --send(AUTO)--> RUNNING
  emit StateChanged(IDLE, RUNNING)
  emit TurnLifecycle(STARTED, turn_id)
  adapter emits output/tool/item/usage/raw events
  adapter returns TurnResult
  emit TurnLifecycle(FINISHED|ABORTED|FAILED, result)
  if more queued turns: repeat without returning to IDLE
  otherwise emit StateChanged(RUNNING, IDLE) and return to IDLE
```

`send` while `RUNNING` accepts a follow-up turn and returns
`accepted_mode = FOLLOW_UP`. Its events begin only after the active turn's
terminal event, so follow-up turns never interleave with the active turn.

`send(mode=STEER)` requires an active turn and `Capability.STEER`; it returns
the active turn's ID with `accepted_mode = STEER`. Adapters decide how steering
is presented to their native SDK.

### Event invariants

- Sequence numbers are strictly increasing across every payload type.
- A started turn has exactly one `STARTED` and exactly one terminal lifecycle
  event. Terminal phase matches `TurnResult.status`.
- The terminal event is last for that turn and always carries a `TurnResult`
  with `duration_ms >= 0`.
- `FAILED` results always carry a safe `TurnError`; raw exceptions and secrets
  never enter public events.
- `turn_events(turn_id)` validates that the next unconsumed turn matches the
  requested ID and raises `ProtocolError` rather than silently skipping turns.
- Event buffers are bounded (`event_buffer_capacity`, default 1024). Producers
  block when the buffer is full; callers should keep consuming while stopping a
  long-running harness.

## Payload types

| Payload | Use |
|---|---|
| `StateChanged` | Lifecycle transitions |
| `TurnLifecycle` | Turn start and terminal outcome |
| `OutputEvent` | Answer/reasoning/system text with `DELTA`, `SNAPSHOT`, or `FINAL` operation |
| `ToolEvent` | Tool call lifecycle: `STARTED`, `COMPLETED`, `FAILED`, `ABORTED` |
| `ItemEvent` | Harness items such as steps, plans, or subagents |
| `UsageEvent` | Token/cost usage updates |
| `DiagnosticEvent` | Safe, already-redacted diagnostic messages |
| `RawEvent` | Harness-native data carried without interpretation: `RawEvent(harness, name, data)` |

`event_to_dict` / `event_from_dict` provide a JSON-safe envelope codec with a
tagged payload union. Unknown payload types are rejected at decode time.
`RawEvent` is the forward-compatibility escape hatch.

## Interactions

`HarnessContext.approvals` is an async callback receiving `ApprovalRequest` and
returning `ApprovalResponse` with the same `request_id`.
`HarnessContext.user_inputs` is an async callback receiving `UserInputRequest`
and returning `UserInputResponse`. `BaseHarness` derives
`HostCapability.TOOL_APPROVAL` and `HostCapability.USER_INPUT` from their
presence and exposes `request_approval(...)` and `request_user_input(...)` to
adapters. Missing approval handlers and failing approval handlers deny
(`fail closed`); a missing user-input handler surfaces a structured
interaction error. Pending host callbacks are cancelled when the active turn is
aborted.

Future interactions (`McpElicitationRequest`, `DynamicToolCallRequest`) belong
on the same channel, not in the event queue.

## Checkpoints and resume

A checkpoint carries:

```text
harness, harness_version, schema_version, agent_id, host_session_id,
native_session_id, sequence, data, created_at
```

`BaseHarness` validates policies before an adapter opens a session:

- `NEW`: ignore any supplied checkpoint and create a fresh native session.
- `REQUIRE`: a checkpoint is mandatory; missing, wrong-harness, wrong-agent,
  or wrong-host-session checkpoints raise `CheckpointError`.
- `IF_AVAILABLE`: use the checkpoint when valid; an adapter may fall back to a
  fresh session only when its native state is unavailable.

A checkpoint never lets a host resume a session with a *different* harness
adapter. Switching adapters requires a new session plus an explicit handoff
artifact.

## Shared supervisor (`BaseHarness`)

Harness adapters implement:

- `_open(context) -> native_session_id`
- `_run_turn(turn, emit) -> TurnResult`
- `_close()` (optional)
- `_steer(turn, content)` when `STEER` is declared
- `_abort(turn, mode)` when abort is declared (default sets the turn abort event)
- `_checkpoint_data()` when `CHECKPOINT` is declared
- `_list_models()` / `_apply_model()` when model capabilities are declared
- `_thread_metadata()` (optional) to expose native `ThreadMetadata` through
  `Harness.thread_metadata()`; adapters without a native surface return `None`

`BaseHarness` owns lifecycle validation, the single active turn, follow-up
queueing, event sequencing, terminal normalization, checkpoint metadata, and
cleanup. Adapter hooks must not emit events after `_run_turn` returns.

## Harness adapters

| Harness | Primary integration surface | Status / notes |
|---|---|---|
| `openjiuwen` | `openjiuwen` Python SDK (`ReActAgent`, agent session + `agent.stream`, injected persistence checkpointer) | **Implemented.** Streaming, native + MCP tools (stdio and Streamable HTTP), tool lifecycle + approval rails, host approvals and user input, structured output via a validated `structured_output` tool + finish rail, steering, graceful abort, model selection, durable SQLite checkpoint/resume, safe error classification, log routing. Details: [harnesses/openjiuwen.md](harnesses/openjiuwen.md). |
| `openjiuwen-deep` | `openjiuwen` Python SDK (`DeepAgent` via `create_deep_agent`, agent session + `agent.stream`, injected persistence checkpointer) | **Implemented (deterministic integration tests; 3/3 opt-in live tests passed 2026-12-30).** DeepAgent runtime with workspace, host tools, MCP, structured output, approvals/user input, graceful abort, checkpoint/resume, delete session. No steer or model switching yet. Details: [harnesses/openjiuwen-deep.md](harnesses/openjiuwen-deep.md). |
| `openjiuwen-persistent` | `openjiuwen` Python SDK (`PersistentAgent` + adapter SQLite host: window KV store, commit log, budget receipts, workspace ports) | **Implemented (deterministic integration tests; 8/8 opt-in live tests passed 2026-12-30).** Long-lived PA sessions across turns and adapter restarts, checkpoint/resume, delete session, host/configured/MCP tools, approvals (incl. remember/session), `ask_user`, `allowed_tools`, graceful abort, model selection/discovery, local skills, structured output, workspace read/write, window-management flag. Single-round scope; explicit `recovery_ref` continuation and steering blocked upstream. Details: [harnesses/openjiuwen-persistent.md](harnesses/openjiuwen-persistent.md). |
| `mock` | In-process deterministic simulator | **Built in.** Full contract coverage for tests and CLI demos, including pause/resume and host approvals/user input. Details: [harnesses/mock.md](harnesses/mock.md). |
| `claude` | Claude Agent SDK (Python) | **Implemented.** Streamed text/reasoning, HostTool in-process MCP, portable MCP, `can_use_tool` → approvals, hooks, structured output/budgets config, `interrupt()`, session resume/fork/delete, model selection. Details: [harnesses/claude.md](harnesses/claude.md). |
| `codex` | Direct `codex app-server --listen stdio://` JSON-RPC over stdio | **Implemented.** Thread start/resume/fork/delete, streaming text/reasoning, tool items, HostTool dynamic tools, portable MCP, command/file/dynamic approvals, user input, model discovery + per-turn model/effort, structured output, steer, graceful + force abort, cumulative usage; pause/budgets/hooks not advertised. Details: [harnesses/codex.md](harnesses/codex.md). |
| `deepseek` | `deepseek-harness-sdk` (Python, pinned `0.3.0rc2`) launching the bundled DSH runtime over JSON-RPC | **Implemented (preview).** Streamed text/reasoning, tool lifecycle, subagent/raw events, usage, checkpoint/resume with `dsh_home` + profile identity, portable MCP via per-cycle `mcp-manager` patch, host approvals via `approval/request`, native user questions via `on_user_question`, safe error classification; steer/abort/pause/delete/HostTools/model selection/structured output/budgets/hooks are not exposed by the SDK and are not advertised. Details: [harnesses/deepseek.md](harnesses/deepseek.md). |
| `acp` | Direct Agent Client Protocol v1 JSON-RPC 2.0 over stdio | **Implemented.** Generic client for OpenCode, Gemini CLI, OpenHands, Goose, and other ACP agents; `initialize`/`authenticate`/`session/new|load|resume|prompt|cancel|delete`, streamed text/thought chunks, tool calls/updates, plan/raw updates, usage/context metadata, checkpoints with agent capability negotiation, portable MCP (stdio + capability-gated HTTP), host approvals via `session/request_permission`, form elicitation via `elicitation/create`, workspace-confined `fs/read_text_file` + `fs/write_text_file`; steer/force abort/pause/HostTools/model selection/structured output/budgets/hooks/terminal callbacks/ACP v2 preview not advertised. Live-validated with OpenCode `2.1.4`. Details: [harnesses/acp.md](harnesses/acp.md). |

Every real harness adapter must have an integration profile that exercises the
same contract assertions run against `mock`, `openjiuwen`, the Claude adapter's
fake-SDK profile, the Codex adapter's fake app-server profile, the DeepSeek
adapter's fake DSH JSON-RPC runtime profile, and the ACP adapter's fake ACP
agent profile.

### openJiuwen adapter control flow

```text
OpenJiuwenHarness._open
  -> validate checkpoint ownership + resolve trusted SQLite path
     (fingerprint check; never follows a path from checkpoint data)
  -> REQUIRE: validate store file/table/session before starting anything
  -> lease Runner (apply log routing, start once per event loop)
  -> build AgentCard(id=agent_id) + ReActAgent + ReActAgentConfig
     (model client, TLS, headers, request options, prompt, max iterations)
  -> register native config tools + context HostTool bridge, and native rails
  -> with output_schema: mount structured_output tool + finish rail (reserved name)
  -> register tool-observation rail and optional allowlist/approval rail
  -> acquire shared persistence checkpointer from the per-store pool
  -> native session id = resumed harness session id or generated id
  -> merge context McpServerSpecs + config MCP servers and attach them to the agent

OpenJiuwenHarness._run_turn -> OpenJiuwenTurnRunner.run
  -> create agent session with the shared checkpointer
  -> session.pre_run -> agent.stream -> session.post_run
  -> map llm_output / llm_reasoning / llm_usage / answer / rail frames
  -> race stream task against turn.abort_event
  -> on __interaction__ frames: ask ApprovalHandler/UserInputHandler,
     resume with InteractiveInput in the same HarnessDeck turn
  -> on close: unmount MCP servers, release/dispose checkpointer pool ref,
     release Runner lease and restore log routing
```

Unsupported openJiuwen features (pause/resume, budgets, and `DeepAgent`
templates) are documented in [harnesses/openjiuwen.md](harnesses/openjiuwen.md).

## Planned contract extensions

- `fork(mode="full" | "before")` as a first-class operation backed by native
  harness forks only.
- Durable command IDs and `send` idempotency.
- Replayable event cursors with acknowledgement for reconnecting clients.
- Per-turn budgets (tokens, cost, wall clock, steps) and first-class per-turn
  structured-output options beyond adapter-level config.
- Session `list` and `delete` at the runtime layer.
- JSON-RPC/HTTP transport and a daemon exposing the control plane to
  TypeScript clients and UIs.

## Security notes

- Do not place credentials, raw environment maps, or full exception text in
  events. `HarnessTurnError` and `TurnError` are for safe messages only.
- Default approval behavior is deny. `allow_all` exists for local demos and
  tests, not production defaults.
- Each adapter must isolate harness-owned state (for example Codex homes, DSH
  homes, and Claude settings sources) using explicit configuration.
