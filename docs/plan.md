# HarnessDeck — Detailed Next-Steps Plan

- **Status:** living document, created 2026-12-26
- **Repository:** `C:\workspace\openjiuwen-trc\harnessdeck`
- **Baseline commit:** `516c107` (`refactor: split core, runtime, and harness adapters into focused modules`)
- **Purpose:** complete the harness-adapter platform, harden the existing openJiuwen adapter, add the remaining priority adapters, and prepare the project for a real release.

## How to use this plan

- `[x]` = already implemented and verified at the baseline.
- `[ ]` = still to do. Items tagged **P0** block a credible public alpha; **P1** block a public beta / broad use; **P2** are later differentiators.
- Do not delete completed items; add date/commit notes instead.
- Every new adapter must satisfy the “Definition of done” section at the end.
- Keep security-sensitive details out of commits and logs (API keys, tokens, private endpoints).

---

## 0. Product decisions still to lock

These are not code tasks, but they affect everything below.

- [ ] **License:** choose before any external release; currently `LICENSE` is absent and the README says “not selected yet”. Decide proprietary vs Apache-2.0/MIT.
- [ ] **Name and namespace re-check:** confirm `harnessdeck` is still free on PyPI/npm/GitHub and decide whether a domain is needed. (It was free when checked, but re-check before publishing.)
- [ ] **Distribution model:** keep all adapters in the `harnessdeck` distribution with optional extras, or publish separate `harnessdeck-*` packages? Recommendation: core + separate adapter packages eventually; monorepo with extras is acceptable until the adapter count grows.
- [ ] **Supported Python versions:** code currently declares `>=3.11`; `openjiuwen` requires `<3.14`. Commit to and CI-test 3.11, 3.12, 3.13; decide whether 3.14 becomes supported for core only.
- [ ] **Platform support:** Windows is currently the only environment exercised (openJiuwen tests pass there). Decide whether Linux/macOS are first-class and add CI.
- [ ] **Authentication stance:** each harness keeps its native auth (Claude subscription/API key, Codex ChatGPT login/API key, openJiuwen/DSH model keys). Decide whether HarnessDeck only passes secret references through, or adds a credential-provider abstraction. Do not centralize keys in checkpoint/event data.
- [ ] **Product scope:** local developer control plane first, or hosted multi-tenant service from day one? The plan below assumes local-first, then optional daemon/service.
- [x] **Adapter priority:** Claude, Codex, DeepSeek Harness, and generic ACP were implemented in that recommended order (2026-12-26); later framework-style adapters remain in Workstream G2.
- [ ] **API stability promise:** pre-1.0, breaking changes allowed? Recommend documenting a `0.x` policy and freezing core protocol names at `0.2` or `0.3`.
- [ ] **Telemetry defaults:** no telemetry by default; define opt-in OpenTelemetry / local diagnostics policy.
- [ ] **Definition of “supported adapter”:** see the final checklist; agree on mandatory live tests vs opt-in live tests.
- [ ] **Budget/cost policy:** decide default caps (time, tokens, spend), whether limits are enforced per turn/session/tenant, and what happens on exhaustion.
- [ ] **Data retention/privacy policy:** decide how long raw events, logs, checkpoints, checkpointer DBs, and live-test artifacts are kept and how users delete them.
- [ ] **Auth UX:** decide which login flows HarnessDeck itself owns (browser/device login, token refresh, keyring storage, multi-account profiles) vs delegating to each harness CLI.
- [ ] **Sync vs async API:** keep async-first Python API; decide whether to add ergonomic synchronous wrappers.
- [ ] **Out-of-scope declaration:** explicitly list non-goals (e.g., training/fine-tuning models, being an LLM gateway, emulating absent vendor features, migrating native sessions between vendors) so scope does not drift.
- [ ] **Compatibility & deprecation policy:** define minimum supported Python/OS/adapter versions, how long deprecated fields/APIs live, and how breaking changes are announced.
- [ ] **Documentation languages/owners:** English-first is assumed; decide whether Russian/Hebrew/Chinese docs are maintained and by whom.
- [ ] **Support model:** community-only vs commercial support, issue response expectations, security disclosure contact, and release cadence.

---

## 1. Baseline audit — what is already done

### 1.1 Core contract and runtime

- [x] `HarnessAdapter` / `Harness` protocols in `core/protocols/`.
- [x] `HarnessInfo` capability card with capabilities, required/optional host capabilities, protocol version.
- [x] Enums: `HarnessState`, `Capability`, `HostCapability`, `DeliveryMode`, `AbortMode`, `ResumePolicy`, `TurnStatus`.
- [x] Value objects: `HarnessContext`, `HarnessInput`, `SendReceipt`, `Checkpoint`, `Usage`, `TurnError`, `TurnResult`, `ModelOption`, `ModelSelection`.
- [x] Normalized events: state, turn lifecycle, output (delta/snapshot/final), tool lifecycle, item lifecycle, usage, diagnostic, raw passthrough; JSON codec.
- [x] Approval request/response/handler and built-in allow-all/deny-all policies.
- [x] `BaseHarness` supervisor: turn queueing, follow-ups, steering hook, abort hook, checkpoint metadata, idempotent/concurrent `stop`, bounded event channel, single-consumer lease, terminal normalization.
- [x] `EventChannel` separated from `BaseHarness`.
- [x] `HarnessRegistry`: built-in registration, class/factory/instance handling, entry-point discovery (`harnessdeck.harnesses`), `.info`/`.create` validation, created-harness surface validation in `Runtime.open`.
- [x] `Runtime` / `RuntimeSession` facade with `open`, `run`, `send`, streaming, approval handler, checkpoint resume, model controls.
- [x] “One primary class per module” refactor: zero files with more than one top-level class.
- [x] Domain subpackages: large folders split into subfolders (`core/events/*`, `core/models/*`, `core/errors/*`, `core/enums/*`, `core/interactions/{approvals,user_inputs}/`, `runtime/{facade,supervision}/`, `harnesses/openjiuwen/{checkpoint,mcp,streaming,streaming/rails,support}/`); no source folder has more than 7 Python files (including `__init__.py`).
- [x] `UserInputHandler`/`UserInputRequest`/`UserInputResponse` added to core interactions and `HarnessContext.user_inputs`; `Runtime.open` passes `user_inputs` through; approval/user-input handlers cancel on abort and fail closed on missing/erroring handlers (2026-12-26).
- [x] Portable host resources: `HostTool` (`core/models/tools/`) and `McpServerSpec` + `McpTransport` (`core/models/mcp/`, `core/enums/operations/`) passed via `Runtime.open(tools=..., mcp_servers=...)` and `HarnessContext`; mock executes `HostTool`s, openJiuwen bridges `HostTool` to `LocalFunction` and accepts `McpServerSpec` alongside native config; duplicate tool/MCP names rejected (2026-12-26). General examples now declare tools/MCP once instead of per adapter. Examples are grouped by capability (`basics/`, `interactions/`, `mcp/`) with generic helpers in `_shared/`; no folder has fewer than two files; harness setup lives in adapter-owned `example_profile.py` modules so adding a harness changes no example script or shared helper (2026-12-26).
- [x] `HarnessProvider`/`ProviderInfo`/`ProviderRegistry`/`Driver*` naming replaced by harness/adapter vocabulary.

### 1.2 Mock adapter

- [x] Streaming text, tool events, approvals (allow/deny/fail-closed), follow-ups, steering, graceful abort, forced-stop path.
- [x] Checkpoint/resume, model discovery/selection, structured failed turns.
- [x] Reference contract tests (mock) covering event invariants, single-consumer lease, checkpoints, interactions, stop races.
- [x] Pause/resume (`PAUSED` state, wait points, abort/stop while paused), user-input `ask:` command, approval/user-input handler exception/timeout fail-closed behavior, and abort cancellation of pending interactions added and contract-tested (2026-12-26).
- [x] Mock documentation and unified examples added (`docs/harnesses/mock.md`, `examples/` README + matching mock/openJiuwen scripts, 2026-12-26).

### 1.3 openJiuwen adapter

- [x] Real openJiuwen `ReActAgent` integration via agent session + `agent.stream` + injected persistence checkpointer.
- [x] Streaming text/reasoning/usage; authoritative `answer` frame → final output and finish reason.
- [x] Native openJiuwen tools via `config["tools"]` and a tool-observation `AgentRail` → `ToolEvent`s.
- [x] MCP stdio servers (portable mapping, real FastMCP fixture test), Streamable HTTP mapping and native `McpServerConfig` passthrough (HTTP/mapping not yet end-to-end tested).
- [x] Steering via native `_steering_queue`; graceful abort cancelling the active stream.
- [x] Durable SQLite checkpoint/resume via injected persistence checkpointer; cross-adapter-instance resume verified; wrong-store / missing-checkpoint / missing-store rejection.
- [x] Structured SDK errors mapped to failed turns; live tests opt-in through env vars.
- [x] Verified against openJiuwen `0.1.19` and `0.1.23.post1`.
- [x] Live tests passed against DeepSeek V4 Flash (plain turn, tool call, follow-up memory, abort, durable resume across harness cycles) using credentials loaded at runtime from `C:\Users\m00645993\Documents\opencode.jsonc`; credentials are never committed.
- [x] Adapter split into focused modules (`adapter`, `harness`, `config`, `turn_mapper`, `turn_state`, `mcp_server`, `mcp_registrar`, `tool_rail`, `runner_lease`, `sdk`, `serialization`, `metadata`, `constants`).
- [x] openJiuwen completion pass (2026-12-26): host approvals + user input with resume, model discovery/selection, request options/custom headers/TLS, MCP HTTP + timeout/cleanup/allowlist, pooled checkpointer validation/disposal/cross-process/concurrency, Runner lease hardening/atexit/log routing, safe error classification, env/secret redaction, docs/examples; see Workstream C notes and `docs/harnesses/openjiuwen.md`.

### 1.4 CLI, docs, tests

- [x] `hd` / `hdeck`: `harnesses`, `capabilities [harness]`, `run --harness ... [--json] [--approve-tools]`.
- [x] Examples: flat feature-grouped generic `--harness` examples (basics, interactions, mcp) with adapter-owned example profiles; see `examples/README.md`.
- [x] Docs: README, architecture, adapter guide, openJiuwen adapter doc, ADR 0001 (core contract), ADR 0002 (naming).
- [x] Tests at baseline: **81 passed, 1 skipped** (live module skipped without env); live: 5 passed on openJiuwen 0.1.19 and 0.1.23.post1; 9 deterministic integration tests + 5 live passed on 0.1.23.post1.
- [x] `ruff` and `mypy --strict` clean.
- [x] Git history: initial scaffold → openJiuwen adapter → steering/MCP/checkpoints/live tests → naming refactor → registration validation/docs → module split.

### 1.5 Known limitations and debts at baseline

- [ ] `runtime/supervision/base_harness.py` is still ~420 lines (one class). Acceptable for a central state machine, but split further if a strict <300-line policy is desired.
- [ ] `core/events/codec.py` is 225 lines of functions; `cli/main.py` is 176 lines of functions. No multi-class issue, but could be split by command/rendering later.
- [ ] No fork/list session operations, budgets, structured-output request, or durable event replay. `delete_session` is now a portable `DELETE_SESSION` capability implemented by mock and openjiuwen (2026-12-26).
- [x] `CHECKPOINT` semantics do not include adapter-side retention/cleanup; openJiuwen creates a SQLite engine per harness and does not explicitly dispose it. (2026-12-26: openJiuwen pools checkpointers per store, disposes the SQLite engine on last release/stop, and clears session state on delete_session; disposal tests added.)
- [x] `checkpoint_db_path` is stored inside checkpoint data; assess privacy/path-leak implications before exposing checkpoints over a network. (2026-12-26: checkpoints store only a SHA-256 store fingerprint; legacy `checkpoint_db_path` values are compared, never followed; mismatch/malformed-path tests added.)
- [ ] openJiuwen adapter still lacks pause/resume, multimodal input, and structured output/budgets. Progress (2026-12-26): host approvals/user input with resume, model/reasoning selection, skills, MCP HTTP/timeout/allowlist, TLS/proxy/logging/redaction, pooled checkpointer disposal, and delete_session are implemented and tested; remaining gaps are documented in `docs/harnesses/openjiuwen.md`.
- [ ] No CI, coverage, packaging test, or Python 3.11/3.12 run yet.
- [ ] No real external third-party adapter has been installed via an actual built wheel; entry-point loading is monkeypatch-tested only.
- [ ] No `LICENSE`, changelog, contribution guide, security policy, or release process.

---

## 2. Workstream A — Core contract and runtime hardening (P0/P1)

### A1. Turn timeouts, cancellation, and stop semantics (P0)

- [ ] Add per-turn timeout/deadline in `HarnessInput.metadata` or a typed `TurnOptions`; enforce in runtime and/or adapters.
- [ ] Define stop-with-active-turn timeout so a stuck adapter cannot hang `stop()` forever.
- [x] Decide and document semantics for queued follow-up turns when `stop()` is called: currently they are dropped silently; either emit terminal `ABORTED` events per accepted queued turn or explicitly document/justify dropping. (2026-12-26: `stop()` drops accepted queued follow-ups without terminal events; documented in `docs/architecture.md` and adapter docs, and enforced by conformance `stop_during_active_turn_aborts_and_closes`.)
- [x] Ensure pending approvals/interactions are cancelled on abort/stop and add tests (approval handler blocked forever while abort/stop occurs). (2026-12-26: `BaseHarness` cancels pending host callbacks on abort; conformance abort-pending-approval/user-input checks plus mock/openjiuwen/Codex/Claude/DeepSeek/ACP integration tests cover allow/deny/missing/exception/cancel/abort paths.)
- [ ] Add cancellation tests for all adapter hooks: `_run_turn` awaiting network, `_abort` raising, `_close` raising.
- [ ] Ensure `BaseHarness.stop()` can complete while a full event buffer has a slow/no consumer, or document/handle the backpressure limitation with a bounded shutdown path.
- [ ] Add test for `stop()` racing with natural turn completion, abort-request racing completion, and duplicate terminal prevention (some exist; add explicit timeout paths).
- [ ] Add deadline/timeout to `RunnerLease.acquire/release` and adapter startup.

### A2. Lifecycle gaps (P1)

- [x] Decide whether `start()` after `STOPPED`/`FAILED` is forbidden forever (current: NEW→IDLE→STOPPED only) or supported by creating a new cycle; document and test. (2026-12-26: one cycle per harness is the contract; starting after `STOPPED` raises `StateError`, covered by conformance start/stop and stop-before-start checks, and the state machine is documented in README/architecture.)
- [x] Decide if `HarnessState.PAUSED` and `FAILED` will be implemented or removed from the public state machine; at present pause/resume always raises unsupported and FAILED is not used as a resting state. (2026-12-26: both remain implemented and documented: `PAUSED` is used by pause-capable adapters such as mock; `FAILED` is the supervisor-failure resting state in README/architecture.)
- [x] Define pause/resume contract for adapters that can support it (state transitions, queued input, event semantics); mock should implement or contract should keep it explicitly optional. (2026-12-26: `BaseHarness` pause gate + `PAUSED` state, mock pause/resume, conformance checks for pause/abort/stop while paused, and mock docs cover the contract.)
- [ ] Define what happens to in-flight turn streams and queued turns on unexpected supervisor failure.
- [ ] Add tests for direct `Harness` implementations that do not subclass `BaseHarness`, including validation errors.

### A3. Inputs, outputs, and per-turn options (P1/P2)

- [ ] Define a portable content-block schema (text, image, file/attachment references) instead of `HarnessInput.text()` JSON fallback; make adapters declare input modality capabilities.
- [ ] Define a per-turn options object: output schema/structured output, model override, budget/timeout, metadata, approval policy, workspace/sandbox hints. Avoid stuffing everything into free-form `metadata`.
- [ ] Decide if `structured_output` is requested via `SendReceipt`/`HarnessInput` or a new `TurnRequest` object; update codec/tests/docs.
- [ ] Add multimodal support to mock (test fixture) and openJiuwen where supported.
- [ ] Define attachment/upload handling without embedding large binaries in events.

### A4. Session operations and portability (P1/P2)

- [ ] Add first-class native `fork` only for adapters that support it; no transcript-based fake forks.
- [ ] Add runtime-level `list_sessions` backed by a session store, not by scraping adapter internals. (`delete_session` is available on `Harness`/`RuntimeSession` with `DELETE_SESSION`; runtime-level listing remains open.)
- [ ] Design cross-adapter handoff artifact (`HandoffBundle`: summary, decisions, artifacts, changed files, open tasks) and an explicit switch flow; do not migrate native sessions.
- [ ] Design a portable `AgentSpec` / compiler for instructions, tools/MCP, skills, model preferences, policy, limits; reject unsupported native fields explicitly.
- [ ] Decide whether agent teams/subagents are first-class in the contract or remain adapter-native `ItemEvent`s.

### A5. Event and checkpoint contract evolution (P1)

- [ ] Add schema/version metadata to event envelopes or codec; define compatibility policy for unknown payload types.
- [ ] Decide whether raw/telemetry frames should be filterable at runtime (openJiuwen ignores `context.usage`/`tracer_*`; mock has none).
- [ ] Add tests for `RawEvent` roundtrip, unknown raw fields, large payload truncation limits, and codec backward compatibility.
- [x] Audit `EventChannel.turn_events()` wrong-turn-id behavior (currently consumes up to first STARTED then raises); document and test all variants. (2026-12-26: behavior documented in `EventChannel.turn_events` and covered by `test_turn_events_rejects_wrong_turn_id`.)
- [ ] Add explicit error taxonomy/consistency check across adapters (codes/categories).
- [ ] Add platform/version compatibility policy for checkpoints and resume policy semantics.

### A6. Code quality and structure follow-ups (P1)

- [ ] Decide whether to extract `request_approval` and stop logic from `base_harness.py` into helper modules to reduce the file below ~350 lines.
- [ ] Review comments/docstrings for stale wording after the harness-adapter rename.
- [ ] Ensure all public exports are documented and covered by import smoke tests.
- [x] Add a small test that verifies every `__all__` export of all 30 packages resolves (`tests/unit/test_public_api.py`, 2026-12-26).
- [ ] Add pre-commit hooks or a `make check`/`scripts/check.ps1` target for lint + type + tests.

### A7. Error taxonomy, retry, rate-limit, and protocol-version policy (P1)

- [ ] Define a stable error taxonomy (codes, categories, retryability, safe-message rules, provider details placement) and document it.
- [ ] Define retry/backoff rules for transient failures (429/5xx/timeouts/disconnects), including `Retry-After`, jitter, caps, and which operations are never auto-retried.
- [ ] Add optional per-turn/per-session retry policy (default off or conservative) and expose attempt history via diagnostics, not duplicate terminal events.
- [ ] Define protocol version negotiation: currently adapter `protocol_version` must equal the runtime's exact version; add compatible-version ranges and tests for older/newer adapters.
- [ ] Add tests/fixtures for old event/checkpoint JSON shapes and define migration/deprecation windows before external release.
- [ ] Decide whether `HarnessInput.metadata` remains free-form or is superseded by typed options; define forward-compatibility rules for unknown fields.
- [ ] Add a synchronization helper layer if desired (`run_sync`, context-manager convenience) without duplicating core logic.

---

## 3. Workstream B — Plugin SDK, registry, packaging, and release engineering (P0/P1)

- [x] **Reusable conformance kit (P0):** packaged `harnessdeck.testing` with `ConformanceProfile`/`ConformanceScenario` (`plain`, `slow`, `steer`, `failure`, `tool`, `tool_error`, `approval`, `user_input`, `checkpoint_*`, `models`), shared assertions, `ALL_CHECKS`, and `run_conformance`; mock and openJiuwen profiles run the same 28 checks (2026-12-26).
- [ ] Add a **third-party adapter template** (Copier/cookiecutter or a documented minimal package) with `pyproject.toml`, entry point, `adapter.py`, `harness.py`, tests.
- [ ] Add **real entry-point packaging test:** build a wheel of `harnessdeck` and a tiny third-party adapter wheel, install both in a clean venv, run `hd harnesses` and `Runtime.open`; ensure built-ins win on duplicate names.
- [ ] Fix/verify entry-point duplicate logic: skip behavior currently checks `entry.name` while registration uses `info.name`; define behavior for mismatch and test.
- [ ] Decide whether to cache discovered entry points across `Runtime()` instances; add option to disable plugin discovery for deterministic deployments.
- [ ] Add `hd doctor` and/or `hd validate-harness <name>` to validate registration, capabilities, and basic adapter health.
- [ ] Add adapter package metadata policy: optional dependency extras, version pin ranges, OS markers, Python markers.
- [ ] Decide adapter distribution strategy: extras only vs separate packages; if separate, move `openjiuwen` out of the core wheel and update docs/tests.
- [ ] Add `LICENSE`, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, issue templates, code of conduct, and release checklist (license decision is a prerequisite).
- [ ] Add CI (GitHub Actions or internal equivalent): matrix Python 3.11/3.12/3.13, Windows/Linux/macOS where supported; `ruff`, `mypy`, `pytest`, packaging smoke test; optional live-test job gated by secrets.
- [ ] Add test coverage reporting and set a minimum threshold.
- [ ] Add build artifacts verification (`python -m build`, wheel/sdist install test) and pre-release version bump process.
- [ ] Consider `pyright`/`mypy` over tests as a second static check; document optional SDK typing gaps.
- [ ] **Plugin trust & security:** entry-point loading executes third-party code at registry load. Decide trusted-by-default vs opt-in allowlist/signature policy, document it, and test failure behavior for broken/malicious plugins.
- [ ] **Dependency-conflict audit:** test installing multiple extras together (openJiuwen pulls many dependencies); detect conflicts in CI; document recommended isolated environments/separate distributions where needed.
- [ ] **Package bloat/size check:** measure wheel and extra install footprint; ensure optional heavy dependencies are never pulled by core.
- [ ] **Entry-point naming/namespace review:** guard against accidental shadowing of built-ins (`mock`, `openjiuwen`), name squatting, and mismatches between entry-point name and `HarnessInfo.name`.
- [ ] **Plugin catalog/conformance badge:** optional verified-adapter listing with SDK version compatibility and last-tested date.
- [ ] **Docs generation:** auto-generate API reference from docstrings/type hints and validate examples in CI (doctest or executable snippets).
- [ ] **Automated generated capability matrix:** derive per-adapter capability/version table from `HarnessInfo` + tests to prevent docs drift.

---

## 4. Workstream C — Finish and harden the openJiuwen adapter (P0/P1)

### C1. Host interactions and approvals (P0/P1)

- [x] Map openJiuwen ReActAgent interrupts (`__interaction__` frames / `result_type=interrupt`) to the HarnessDeck approval/user-input channel (2026-12-26):
  - [x] approval/permission/confirm/skill/team interrupts → `ApprovalRequest` and fail-closed behavior;
  - [x] ask-user interrupts → `request_user_input` (`UserInputRequest`/`UserInputResponse`);
  - [x] workflow/external-tool/client-tool interrupts → explicit `openjiuwen_interaction_unsupported` error and paused SDK state cleared.
- [x] Resume the paused openJiuwen turn/session with the host response; `OpenJiuwenTurnRunner` keeps the same HarnessDeck turn alive across rounds (2026-12-26).
- [x] Cancel pending interactions on abort/stop; tests cover handler exceptions/timeouts, denied approvals, missing handlers, and abort cancellation (2026-12-26).
- [x] Verified/documented scope: plain ReActAgent tools are not approval-gated by default; the adapter adds an optional `require_tool_approval` rail and handles native rail interrupts (2026-12-26).
- [x] Added deterministic interaction tests and an opt-in live tool-approval-gate test (2026-12-26).
- [x] Declared `HostCapability.TOOL_APPROVAL`/`USER_INPUT` as optional host capabilities and documented requirements (2026-12-26).

### C2. Model and lifecycle controls (P1/P2)

- [x] Implemented model discovery/selection for configured `models` via `Model`/`agent.set_llm`; selected model and `reasoning_effort` are checkpointed and restored. Configured per-model `efforts` enable `set_model(effort=...)`; `config["reasoning"]` maps to openJiuwen `ModelRequestConfig.reasoning` (`ReasoningConfig(mode, effort, budget_tokens)`) and is forwarded (verified in fake-server request bodies) (2026-12-26).
- [x] Single-agent `ReActAgent` turns expose no pause/resume (openJiuwen 0.1.23 has pause only in `TeamRunner`); `pause_resume` remains unsupported and documented (2026-12-26).
- [x] Structured output and per-turn budgets are outside the current core contract and remain unadvertised; the adapter exposes `max_iterations`/`max_tokens` only (2026-12-26).
- [x] Added validated `temperature`, `top_p`, `max_tokens`, `custom_headers`, and `ssl_cert` options with forwarding tests (2026-12-26).

### C3. MCP hardening (P1)

- [x] Streamable HTTP MCP tested end-to-end against a local FastMCP HTTP fixture with bearer auth headers; wrong auth/unreachable endpoints fail cleanly; stdio handshake timeout tested (2026-12-26).
- [x] Tested MCP failure cleanup: unreachable HTTP, wrong auth, handshake timeout, partial-mount failure, duplicate-name config rejection, and no leaked child processes (2026-12-26).
- [x] Verified stdio child processes terminate on close/unmount and after timeout via PID files; process-leak tests added (2026-12-26).
- [x] Added `allowed_tools` allowlist enforcement for native and MCP tools with allow/deny tests (2026-12-26).
- [x] Decision: keep global `Runner.resource_mgr` with unique server ids and `harnessdeck` tags; concurrent harnesses tested; documented that openJiuwen 0.1.x provides no full per-session MCP isolation (2026-12-26).
- [x] Documented portable stdio/HTTP schema, validation rules, and native `McpServerConfig` escape hatch (2026-12-26).

### C4. Checkpoint hardening (P0/P1)

- [x] Checkpointer engine is disposed when the last pooled user closes; no public SDK close exists, so lifecycle is documented and disposal is tested (2026-12-26).
- [x] Added unit/integration tests for missing, empty, corrupt, no-table, and wrong-session stores; `REQUIRE` fails clearly before SDK startup (2026-12-26).
- [x] Added cross-process resume test using worker subprocesses for create and resume (2026-12-26).
- [x] Tested concurrent harnesses sharing one SQLite store with a pooled checkpointer/engine; different workspaces are not forwarded by the adapter (2026-12-26).
- [x] Kept default `~/.harnessdeck/openjiuwen/checkpoints.db`; POSIX parent chmod 0700; checkpoints store only a SHA-256 store fingerprint, never absolute paths (2026-12-26).
- [x] Added portable `DELETE_SESSION` capability: `Harness.delete_session()` / `RuntimeSession.delete_session()` clears openJiuwen context, removes persisted checkpoint rows, clears the latest checkpoint, and allocates a fresh native session id; mock supports it in-memory; conformance check verifies old checkpoints are stale (2026-12-26).
- [x] Documented checkpoint schema v1, tolerance for extra data keys, and one-compatible-SDK-minor-per-DB expectation (2026-12-26).

### C5. Runner and process lifecycle (P1)

- [x] Runner lease unit tests + concurrent harness integration test verify start-once/stop-after-last behavior (2026-12-26).
- [x] Tests cover start false/exception, stop exception, acquire cancellation, logging restoration, and separate event loops (2026-12-26).
- [x] Pre-started external Runner is shared and left running on release; unit-tested (2026-12-26).
- [x] Added atexit best-effort owned-Runner stop, unit-tested (2026-12-26).
- [x] Console/file logs suppressed by default; optional `log_dir`/`console_logs`; tests verify log routing, cwd hygiene, restore snapshot, and import-time logging caveat documented (2026-12-26).

### C6. Native tools, skills, and performance (P1/P2)

- [x] Tool validation covers `.card`, non-empty name, description type, input_params shape, callable invoke, and duplicate names; async tools tested (2026-12-26).
- [x] Decided and implemented openJiuwen native extension config (2026-12-26): native rails via `config["rails"]`; local Agent Skills via `config["skills"]` and GitHub remote skills via `config["remote_skills"]` (registered through a per-harness `SysOperation`, skill prompt injected, `fs.read_file` exposed, system operation removed on close/failure; integration tests for local directory/parent/invalid/cleanup plus remote download/token-redaction/network-failure); openJiuwen `AgentTemplateSpec` targets `DeepAgent` rather than the adapter's `ReActAgent` and stays documented as not exposed.
- [x] Measured and documented latency/token snapshot: first open ~10 s incl. SDK import, first turn ~380 ms, follow-ups median ~44 ms; usage equals provider tokens (2026-12-26).
- [x] Added exploding-tool integration test confirming `ToolEvent(FAILED)` without crashing the turn (2026-12-26).
- [x] openJiuwen executes the packaged `harnessdeck.testing.ALL_CHECKS` conformance suite (28 checks) through `tests/integration/openjiuwen/conformance_profile.py` (2026-12-26); mock executes the same checks through `tests/contract/test_conformance_mock.py`.
- [x] Upper bound pinned `<0.2`; full offline suite passes on `0.1.19` and `0.1.23.post1` (2026-12-26); continue tracking 0.2 when released.
- [x] Updated README, architecture, harness docs (openjiuwen + mock), examples README, and plan (2026-12-26).

### C7. Security, auth, and environment hardening (P0/P1)

- [x] Fixed untrusted checkpoint path risk: checkpoint data only carries a store fingerprint and is never followed as a path; explicit config is required for non-default stores; legacy path values are compared only, never opened (2026-12-26).
- [x] Added TLS tests (custom CA where supported, `SSL_CERT_FILE` workaround on Windows, `verify_ssl` off/rejection of untrusted cert) and `NO_PROXY` loopback test; errors redact credentials (2026-12-26).
- [x] 401/403/429/5xx/generic errors are classified into safe codes/categories/retryable flags and tested (2026-12-26).
- [x] Redaction tests cover config `repr`, checkpoints, events, log files, and error messages; MCP env/header fields are repr-hidden (2026-12-26).
- [x] Parent directory created with 0700 on POSIX; Windows inherits user-profile ACLs; cleanup/disposal and platform behavior documented (2026-12-26).
- [x] Verified generated openJiuwen logs contain no API key/header secrets and can be suppressed or routed via config; import-time logging caveat documented (2026-12-26).
- [x] Fallback restricted to `OPENJIUWEN_*` only; generic `API_KEY`/`MODEL_NAME`/`OPENAI_*` values are ignored and tested; precedence documented (2026-12-26).
- [x] Tested large tool outputs (20k), Unicode/non-ASCII and long Windows (>260 char) checkpoint paths, read-only/missing workspace behavior (`context.workspace` is not forwarded, created, or written), and read-only checkpoint store failures (structured failed turn; `REQUIRE` raises `CheckpointError`) (2026-12-26).

### C8. Adapter scope decision — ReActAgent first, DeepAgent as possible sibling (post-adapters)

- [x] Decision (2026-12-26): the current `openjiuwen` adapter wraps `ReActAgent` (single-agent core loop) rather than `DeepAgent` (higher-level platform with workspace handling, templates, skill discovery tools, and team runtime). Rationale: smaller/more stable surface across openJiuwen `0.1.19`/`0.1.23.post1`, clean 1:1 mapping to one HarnessDeck harness cycle, avoids overlapping HarnessDeck's control-plane ownership (sessions, checkpoints, approvals, tools, models, deletion), and keeps the adapter testable while Claude/Codex platforms are evaluated separately.
- [x] Do not rewrite the existing `openjiuwen` adapter; keep it as the lightweight direct `ReActAgent` integration, and make capability differences explicit in the capability matrix/docs.
- [ ] After Claude, Codex, DeepSeek Harness, and the generic ACP adapters exist (and after the post-adapter team-agent audit), evaluate adding a **separate sibling adapter** such as `openjiuwen-deepagent` for DeepAgent-only capabilities (agent templates, workspace tools, native subagents/teams). Add it only if real demand and contract fit are confirmed; it would need its own config, example profile, conformance profile, docs, and capability card rather than replacing or overloading `openjiuwen`.

---

## 5. Workstream D — Claude Agent SDK harness adapter (P0)

Build under `src/harnessdeck/harnesses/claude/` with lazy `claude_agent_sdk` import and optional extra.

### D1. Contract and config

- [x] Created `adapter.py` (`ClaudeAdapter`, `HarnessInfo`), `config/` package + field parsers, `harness.py`, `connection.py`, `options/` builder/MCP/permission/hook bridges, `session/` resume/plan/delete helpers, `streaming/` mappers/result builder/turn runner, `support/` lazy SDK loader/serialization/constants, `example_profile.py` (2026-12-26).
- [x] Config: `cwd`, default-isolated `setting_sources=[]` + optional settings, system prompt append/replace, model/fallback/models with efforts, initial/dynamic effort/thinking, permission mode, max turns, allowed/disallowed tools, portable MCP servers, hooks, agents, skills, sandbox, `cli_path`, `env`, `add_dirs`, `max_budget_usd`/`task_budget`, `output_format`, session/resume/fork/continue/`claude_config_dir`, `session_store` + `session_store_flush` (2026-12-26).
- [x] Auth decision: rely on existing Claude Code CLI login or `ANTHROPIC_API_KEY`; adapter adds no browser/login flow and never stores/prints secrets; `env` and MCP headers are repr-hidden (2026-12-26).
- [x] Unknown config keys/malformed values rejected with `ConfigurationError` before startup; secrets never enter events/checkpoints; 47 config unit tests pass without importing the SDK (2026-12-26).

### D2. Lifecycle and event mapping

- [x] Mapped `ClaudeSDKClient` messages: system init (minimal RawEvent), assistant text/thinking/tool_use, user/assistant tool_result, result message (success/error, usage/cost, stop reason), `StreamEvent` partial text/reasoning deltas, unknown messages as RawEvent (2026-12-26).
- [x] `TurnResult` maps usage tokens/cost micros/USD, metadata (model, subtype, session id, turns, stop/terminal reason, denials, effort), `structured_output` from `output_format` results (2026-12-26).
- [x] Sessions: generated/provided UUID, `resume`, `continue_conversation`, `fork_session`, local or store-backed (`get_session_info_from_store`) validation for REQUIRE/IF_AVAILABLE, `delete_session` transcript + store deletion/fresh-id; checkpoint data stores model/effort only (2026-12-26).
- [x] Permissions: `can_use_tool` → host `ApprovalRequest`/`ApprovalResponse`; normalized `mcp__harnessdeck__*` tool names; fail closed without handler; permission mode and allow/deny lists forwarded; HostTools pre-approved unless `require_tool_approval=True` (2026-12-26).
- [x] Hooks: `config["hooks"]` callbacks wrapped to emit redacted `RawEvent(name="hook")` observations after callback execution; no raw hook input/output in events (2026-12-26).
- [x] Steering: not advertised (streaming input mode not used for mid-turn steering) (2026-12-26).
- [x] Abort: graceful `ClaudeSDKClient.interrupt()` and `FORCE_ABORT` via immediate client disconnect/reconnect; abort-event racing, bounded result grace, single terminal `ABORTED` event, and follow-up recovery tested (2026-12-26).
- [x] Model controls: live model discovery from Claude initialize `models` (`resolvedModel`/`displayName`/`supportedEffortLevels`) with configured `models` fallback; `set_model(model=...)` via `client.set_model`; `set_model(effort=...)` validated against advertised/configured model `efforts` and applied by reconnecting with the same session resume id; model/effort restored from checkpoint (2026-12-26).
- [x] Checkpoints: opaque Claude session UUID + resume/fork rules; delete makes old checkpoints stale; unsupported combinations (`continue_conversation` with resume, fork without resume) rejected (2026-12-26).

### D3. Tests and docs

- [x] Unit tests for metadata and config validation without importing the SDK (`tests/unit/claude/test_claude_config.py`) (2026-12-26).
- [x] Deterministic fake Claude SDK boundary using real SDK option/message dataclasses; all 28 packaged `ALL_CHECKS` conformance checks pass; additional feature/session/option tests pass (2026-12-26).
- [x] Opt-in live tests added (`test_claude_live.py` for plain turn/HostTool/follow-up/resume/fork/delete; `test_claude_live_controls.py` for graceful/force abort and approval allow/deny), gated by `HARNESSDECK_CLAUDE_LIVE=1`; automated live model run requires valid Claude auth (real bounded CLI smoke reached provider 403 and was safely classified) (2026-12-26).
- [x] Settings isolation test: default `setting_sources=[]`, explicit `claude_config_dir` → `CLAUDE_CONFIG_DIR`, no implicit user/project settings loading (2026-12-26).
- [x] Windows process test: bundled Windows `claude.exe` started via the real SDK in an adapter smoke; fake-SDK tests cover process contract without platform CLIs. Cross-platform live process matrix remains environment-dependent (2026-12-26).
- [x] Adapter docs (`docs/harnesses/claude.md`) cover config, skills/agents/hooks/MCP, auth, examples, limitations, and tests (2026-12-26).

---

## 6. Workstream E — Codex harness adapter (P1)

Build under `src/harnessdeck/harnesses/codex/`.

### E1. Transport and config

- [x] Decision: direct `codex app-server --listen stdio://` JSON-RPC over stdio (newline-delimited JSON) instead of an SDK wrapper; the adapter speaks the protocol itself, spawns one subprocess per cycle, and sends `capabilities.experimentalApi = true` for dynamic tools (2026-12-26).
- [x] Pinned/tested against Codex CLI `0.180.0` app-server protocol; minimum enforced version `0.180.0` parsed from initialize `userAgent` (`codex_version_unsupported` below it); generated JSON schemas from `codex app-server generate-json-schema --experimental` were used to pin request/notification/server-request shapes, and the fake fixture mirrors them without vendoring large schema files (2026-12-26).
- [x] Config: `codex_bin`, `codex_home` (`CODEX_HOME` isolation), `cwd`, `env`, `sandbox` (`read-only`/`workspace-write`/`danger-full-access`, alias `full-access`), approval policy (string or `granular` mapping), `model`, `model_provider`, `effort`, `thread_name`, `thread_source`, `base_instructions`, `developer_instructions`, `config_overrides`, portable `mcp_servers`, `fork_session`, `ephemeral`, `require_tool_approval`, `output_schema`, `chatgpt_auth_provider`, timeouts, event buffer; portable `HostTool`s are the dynamic tools; `HarnessInput` supports text + image/localImage/audio/skill/mention attachments (2026-12-26).
- [x] Auth: native Codex login/API-key environment is inherited; auth/rate-limit/usage/overload failures are classified safely; `env`/MCP headers are repr-hidden and never written to checkpoints or events (2026-12-26).

### E2. Protocol mapping

- [x] Thread lifecycle: `thread/start`, `thread/resume`, `thread/fork`, `thread/delete`; dynamic tools only on start (Codex persists them in rollout metadata; fake tests cover restore across resume/fork); checkpoint metadata captures selected model/effort, provider, sandbox, approval policy, cwd, fork parent (2026-12-26).
- [x] Thread metadata surface: portable `ThreadMetadata` model + `Harness.thread_metadata()` / `RuntimeSession.thread_metadata()`; Codex populates it from start/resume/fork responses, `thread/name/updated`, and `thread/read` refresh; `thread_name` applies `thread/name/set`, `thread_source` tags start/fork; other adapters return `None` (2026-12-26).
- [x] Turn lifecycle: `turn/start`, `turn/steer` (`expectedTurnId`), `turn/interrupt`, `turn/completed` completed/failed/interrupted statuses, bounded abort grace with force teardown fallback (2026-12-26).
- [x] Event mapping: agent message deltas/completion, reasoning deltas/completion, tool items (`commandExecution`, `fileChange`, `mcpToolCall`, `dynamicToolCall`, `webSearch`) → `ToolEvent`s; `plan`/collab/unknown items and unknown notifications → `RawEvent`; `model/rerouted` updates metadata; stable item ids dedupe tool lifecycle (2026-12-26).
- [x] Server-initiated requests: modern + legacy command/file approvals, `item/tool/requestUserInput` user input, `item/tool/call` dynamic tools, `item/permissions/requestApproval` via host approval (grant only requested subset), MCP URL/form elicitation via host approval/user input with schema type coercion, and external ChatGPT token refresh via `chatgpt_auth_provider` (initial `account/login/start` + refresh); fail closed without handlers; abort cancels pending approvals/user input/elicitation; unsupported elicitation modes decline; unknown requests receive a JSON-RPC error (2026-12-26).
- [x] Dynamic host tools: `context.tools` → `thread/start.dynamicTools`; `item/tool/call` executes `HostTool`s with optional `require_tool_approval`; completion/error events and safe failure payloads tested; definitions preserved across resume/fork through Codex rollout metadata and adapter registry rebuild from context (2026-12-26).
- [x] Usage/rate-limit mapping: cumulative thread `total` delta from turn baseline with `last` call fallback; usage event emitted; cost stays zero (app-server exposes no per-turn USD cost); provider rate/usage-limit error info classified (2026-12-26).
- [x] Structured output: `output_schema` → `turn/start.outputSchema`; JSON-object final answer populates `TurnResult.structured_output` (2026-12-26).
- [x] Model list/selection: `model/list` cursor pagination, live model ids/display names/efforts cached per cycle, `set_model` validates model + effort and applies model/effort overrides on subsequent `turn/start`s; provider-not-configured errors become `ConfigurationError` (2026-12-26).
- [x] Checkpoints: thread id + saved model/effort/provider/sandbox/approval policy/cwd/fork parent; checkpoint restore only fills fields config leaves unset; REQUIRE/IF_AVAILABLE resume failures, provider mismatch, fork parent links, ephemeral process-restart delete and post-loss resume limitation, and secret-free checkpoint data tested (2026-12-26).

### E3. Tests and docs

- [x] Fake app-server JSON-RPC subprocess harness (`tests/integration/fixtures/codex_fake/`) with persistent state: initialize/initialized handshake, thread start/resume/fork/read/delete, turn stream, steer, interrupt, approvals, user input, dynamic tools, failures, model pagination, crash, large unicode, cumulative usage (2026-12-26).
- [x] All 28 packaged conformance checks pass against the Codex profile plus Codex unit and fake app-server integration tests; opt-in live tests (`test_codex_live.py`, `test_codex_live_controls.py`, gated by `HARNESSDECK_CODEX_LIVE=1`) cover plain turn, checkpoint resume/delete, models, host-tool approval allow/deny, and graceful/force abort recovery. Real CLI 0.180.0 handshake/thread/start/model/list/turn/start error classification was smoke-tested on Windows; a successful live model turn awaits an authenticated environment (2026-12-26).
- [x] Subprocess cleanup (graceful stdin close then Windows `taskkill /F /T` process-tree kill / POSIX process-group kill), stderr tail containment + redaction, JSONL framing with 16 MiB line limit, large unicode message test, unexpected-crash-to-failure + lazy reconnect/resume test (2026-12-26).
- [x] Version compatibility matrix and docs: `docs/harnesses/codex.md` covers requirements/version pin, config, capabilities, protocol mapping, error table, examples, limitations, and tests; README/architecture/examples docs updated (2026-12-26).

---

## 7. Workstream F — DeepSeek Harness adapter (P1, preview-risk)

Build under `src/harnessdeck/harnesses/deepseek/`; treat DSH as a fast-moving developer preview.

- [x] Pin DSH SDK/runtime version (`deepseek-harness-sdk` current line `0.3.0rc2`); expect breaking changes; add compatibility shim layer (2026-12-26): optional extra `.[deepseek]`, lazy loader `support/sdk.py` verifies the exact installed version and public SDK + error symbols before use, and raises `ConfigurationError` on missing/mismatched installs.
- [x] Wrap `DeepSeekHarness` Python SDK: `dsh_home` (explicit isolated home, never implicit `~/.dsh`), `cwd`, profile (`sdk`/`sdk-minimal`/custom), patches, provider, model, reasoning effort, max tokens (2026-12-26). Also `runtime_cwd`, `dsh_bin`, `env`, `base_url`/`api_key` (repr-hidden), `approval_requests`/`user_questions` toggles, initialize/request/shutdown timeouts, event buffer capacity.
- [x] Session create/resume (`resume_session`, session ID), working directory get/set (2026-12-26): new cycles generate `session-<uuid>` lazily created by the first `session/query`; checkpoint resume uses `session/resume`; the fake runtime covers working-directory get/set and `session/wait`, while the adapter itself keeps a fixed session `cwd` (no portable working-directory contract action yet).
- [x] Notification mapping: `turn/start`, `step/start`, assistant text/reasoning chunks, tool call/result, subagent started/finished, usage, compaction/goal/plan events; unknown notifications → `RawEvent` (2026-12-26): `assistant/message` stream chunks/reasoning/usage, `tool/call`/`tool/result` lifecycle (JSON arguments/results, error flag), `turn/start`/`turn/end` outcomes (`completed`, `error`, `aborted`/`interrupted`, `blocked`, `max-tokens`), subagent `RawEvent`s and descendant session events, and `deepseek.<event or method>` `RawEvent` for everything else.
- [x] Approvals: low-level `HarnessClient.next_request()` / `approval/request` → `ApprovalRequest`/`ApprovalResponse`; concurrent request-handler thread design; fail closed (2026-12-26): a worker thread drains incoming requests, maps `approval/request` to the host `ApprovalHandler` through the event loop, answers `allowed-once` only for approved calls otherwise `rejected`, answers unknown server requests with `-32601`, and fails closed on missing/erroring handlers; `approval_requests=false` disables the handshake opt-in.
- [x] User questions (`on_user_question` / `ask_user_question`), plan review, permission commands; map if SDK exposes (2026-12-26): `on_user_question` is wired to `UserInputHandler` with id/text/free-text matching, option-label vs custom mapping, multi-select splitting, and cancellation; missing handler fails the turn with `user_input_unavailable`, handler errors with `user_input_handler_failed`; `user_questions=false` omits the capability. Native plan review/permission slash commands are not routed by the adapter (documented limitation).
- [x] Control capabilities: check SDK for abort/steer/cancel; if absent, do **not** claim them (current DSH Python SDK does not expose general mid-turn abort/steer; kill/restart is not equivalent) (2026-12-26): capability card declares only `checkpoint`, `persistent_session`, `mcp_tools` plus optional host `tool_approval`/`user_input`; steer/graceful/force abort/pause/delete/host-tools/model selection/discovery/structured output/budgets/hooks raise `UnsupportedCapabilityError` or are not advertised. `stop()` still cancels the active turn and shuts down the runtime process.
- [x] MCP plugin configuration via DSH patches/profiles; test mount and cleanup; avoid global resource conflicts (2026-12-26): portable `McpServerSpec`s from config + context generate one temporary `mcp-manager` row patch per cycle (stdio command/args/env/cwd and streamable-http url/headers; `timeout_s` to startup/tool timeouts), passed after user patches, removed on close, and rejected for `sdk-minimal` (no `mcp-manager` row).
- [x] Checkpoint persistence: check DSH session resume semantics; store required home/profile identity; decide whether durable checkpoints are possible without DSH home or need host-managed state (2026-12-26): DSH persists sessions under its home, so checkpoints store `dsh_home`, `profile`, route (`provider`, `model`, optional `reasoning_effort`, `max_tokens`), and `cwd`, never secrets; mismatched home/profile raises `ConfigurationError`; `require` missing-session raises `CheckpointError`; `if_available` falls back; config route fields override saved values and unset config inherits them.
- [x] Model/provider selection per runtime/profile; structured output/budget support if available (2026-12-26): provider/model/reasoning effort/max tokens are startup route config for the runtime/profile (no mid-cycle discovery or selection API); structured output and budgets are not available and are not claimed.
- [x] Tests: config/unit; fake JSON-RPC runtime harness if feasible; real DSH live tests (opt-in), Mac/Linux/Windows notes; Windows first since current environment is Windows (2026-12-26): `tests/unit/deepseek/` covers config, prompt/MCP/route helpers, session planning/checkpoint identity, redaction/error classification, SDK loader, and question mapping; `tests/integration/fixtures/deepseek_fake/` is a deterministic ndjson JSON-RPC fake DSH runtime with persistent sessions; all 28 conformance checks pass plus feature/session/interaction/process tests; opt-in `test_deepseek_live.py` gated by `HARNESSDECK_DEEPSEEK_LIVE=1`. **Live validation passed (2026-12-26):** both live tests (plain turn + checkpoint resume with history recall) succeeded against the official DeepSeek endpoint (`deepseek-site-toga` key loaded at runtime from local config, never stored) using model `deepseek-flash`; `DeepSeekHarness` default `deepseek-v4-flash` also resolved live. Discovery: DSH `deepseek-official` uses the DeepSeek Messages API; omitting `DEEPSEEK_BASE_URL` uses the official default, while overriding it requires the Messages base (`https://api.deepseek.com/anthropic`) because the OpenAI-compatible root returns HTTP 404 for DSH requests (documented in `docs/harnesses/deepseek.md`).
- [x] Docs: developer-preview warnings, capability matrix, plugin/native-extension limits, profile/patch examples (2026-12-26): `docs/harnesses/deepseek.md`, README/architecture/examples/plan updates.
- [x] Conformance kit update (2026-12-26): abort-only checks skip when `GRACEFUL_ABORT` is absent, portable HostTool/approval checks skip when `HOST_TOOLS` is absent, and idle `abort()` expects `UnsupportedCapabilityError` when the adapter does not advertise graceful abort; existing adapters remain unchanged and their conformance suites still pass.

---

## 8. Workstream G — Generic ACP adapter and additional harnesses (P1/P2)

### G1. Generic Agent Client Protocol adapter

- [x] Implement an ACP client transport over stdio (JSON-RPC line-delimited), process spawn/cancel/close, stderr handling (2026-12-26): pure-stdlib asyncio transport (`transport/rpc.py`, `launcher.py`, `process_tree.py`), string request ids, concurrent server-request handling, redacted stderr tail, close via stdin EOF + bounded wait + process-tree kill. No optional extra; adapter registered as `acp`.
- [x] Protocol surface: `initialize`, `session/new`, `session/load`/resume (where available), `session/prompt`, `session/cancel`, `session/update` notifications, permission requests, fs/terminal callbacks if required by agents, auth methods (2026-12-26): `initialize` (v1 + clientInfo/capabilities), `authenticate` for configured agent-handled `auth_method_id`, `session/new`, `session/load` and `session/resume` (resume preferred, load replay swallowed), `session/prompt`, `session/cancel` on graceful abort, `session/delete`, `session/request_permission`, `elicitation/create` form mode, `fs/read_text_file`/`fs/write_text_file`, unknown client requests `-32601`; terminal callbacks and terminal auth methods are intentionally not advertised/rejected.
- [x] Map ACP content blocks, tool calls/updates, plan updates, usage/cost when provided, permission options → HarnessDeck capabilities/interactions (2026-12-26): text/image/audio/resource/resource_link prompt blocks with capability validation; agent/thought chunks → answer/reasoning deltas; tool_call/update → ToolEvent lifecycle + progress RawEvents; plan/unknown updates/metadata updates → RawEvents; usage_update → UsageEvent/context metadata; session/request_permission → host ApprovalHandler (allow_once preference, fail closed); elicitation form → host UserInputHandler (schema questions → content coercion).
- [x] Capability negotiation: ACP variants/versions and per-agent feature differences; unsupported features must fail loudly (2026-12-26): agentCapabilities/promptCapabilities/mcpCapabilities/sessionCapabilities/authMethods are read from initialize; HTTP MCP requires `mcpCapabilities.http`; resume/load/delete/systemPrompt/additionalDirectories require their advertised capabilities; prompt content requires `promptCapabilities`; protocol version mismatch → `acp_protocol_version_unsupported`; unknown auth method/terminal auth fail at start; unsupported contract operations raise `UnsupportedCapabilityError`; portable HostTools raise `ConfigurationError`.
- [x] Handle ACP v1 vs v2-preview differences and schema changes; pin schema/version (2026-12-26): adapter pins ACP v1 (`protocolVersion: 1`, config only accepts 1); agents responding with another major version fail loudly at start with `acp_protocol_version_unsupported`; v2 preview is documented as not implemented rather than silently approximated.
- [x] Build fake ACP agent for deterministic contract tests (2026-12-26): `tests/integration/fixtures/acp_fake/` implements `initialize`/`authenticate`/`session/new|load|resume|prompt|cancel|delete|close|list`/`session/update`/client callbacks with persisted sessions, load replay, scripted text/thought/tool/plan/usage/metadata/failure/slow turns, and `full`/`load`/`minimal` capability profiles plus auth/protocol-version switches; all 28 conformance checks pass plus unit/feature/session/interaction/process tests.
- [ ] Test with real ACP agents: Gemini CLI (`--acp`), OpenCode, OpenHands, Goose, GitHub Copilot CLI, Cursor CLI, Qwen Code, Cline (pick a representative subset per release). **Progress (2026-12-26):** live suite (`test_acp_live.py`) passed both plain turn and checkpoint-resume/history-recall tests against **OpenCode 2.1.4** (`opencode acp`, Windows) using OpenCode's stored DeepSeek credentials and a temporary `OPENCODE_CONFIG` selecting `deepseek/deepseek-flash` (credentials never printed/stored/committed). Gemini CLI, OpenHands, Goose, Copilot CLI, Cursor, Qwen Code, and Cline still await installed/authenticated environments.
- [x] Document that ACP is the long-tail path; Claude/Codex native adapters remain primary for richer native capabilities (2026-12-26): `docs/harnesses/acp.md`, README/architecture/examples/plan updates, opt-in live tests and fake agent docs.

### G2. Additional harnesses to add after the first four

- [ ] **Gemini CLI** (native ACP; lower effort).
- [x] **OpenCode** (ACP; popular open-source coding agent) — covered by the generic `acp` adapter; live-validated against OpenCode 2.1.4 (`opencode acp`) for plain turn and checkpoint resume on 2026-12-26; no dedicated adapter needed.
- [ ] **OpenHands** (ACP; sandboxed SWE agent).
- [ ] **Goose** (ACP; provider-agnostic).
- [ ] **GitHub Copilot CLI** (ACP preview; enterprise demand).
- [ ] **Cursor CLI / Qwen Code / Cline** via ACP if demand exists.
- [ ] **OpenAI Agents SDK** adapter (framework-style, custom agents/tools/handoffs/guardrails/sessions) — distinct from Codex; requires a different adapter shape than a coding harness.
- [ ] **Google ADK** adapter (multi-agent, A2A, deployment, evaluation).
- [ ] **PydanticAI** adapter (lightweight typed Python agents).
- [ ] **Microsoft Agent Framework** adapter (Python/.NET, Azure, durable workflows) if enterprise target.
- [ ] **LangGraph** adapter only if durable graph workflows are a first-class requirement (semantics differ from single-agent harness).
- [ ] **Mastra** adapter only if TypeScript-first users demand it.
- [x] Do **not** add AutoGen/Semantic Kernel separately (superseded by Microsoft Agent Framework); do not add raw model SDKs as harness adapters. (Followed as of 2026-12-26: built-ins are mock, openjiuwen, Claude, Codex, DeepSeek, ACP; no raw model SDK adapters were added.)

---

## 9. Workstream H — Transport, service, persistence, and multi-tenancy (P1/P2)

- [ ] Define a stable JSON-RPC/HTTP/WebSocket wire protocol on top of events/commands/sessions (versioned schemas, error envelopes).
- [ ] Expose `Runtime` as a local daemon / service; provide a TypeScript or thin Python client; keep in-process Python API.
- [ ] Session registry service: create/list/get/delete/fork, turn submission, cancellation, approval routing, subscription streams.
- [ ] Durable event log with cursor/ack/replay for reconnect and crash recovery; idempotent `send` request IDs and dedupe.
- [ ] Process pool / sandbox worker lifecycle; resource limits; graceful and forced shutdown; per-session homes/directories.
- [ ] Persistent checkpoint store abstraction (local SQLite/file store now, external DB later); encryption at rest if network-exposed.
- [ ] Multi-tenancy: tenant isolation, authentication, authorization, quotas, per-tenant tool/MCP catalogs, audit log.
- [ ] Hosted deployment packaging: Docker image, health/readiness, configuration, secrets injection, log redaction.
- [ ] Define service-level concurrency/backpressure limits and load tests.

---

## 10. Workstream I — Tools, policy, security, observability (P1)

### Tools and policy

- [ ] Define portable host-tool gateway (`context.tools` equivalent) with JSON Schema, async execution, cancellation, result limits, and policy evaluation.
- [ ] MCP server policy: allowlist/denylist tools, timeout, auth/headers, server isolation, health checks, secret handling.
- [ ] Approval policy model (ask/allow/deny rules, persistence scope, session vs per-call), interactive approval UI/CLI path.
- [x] Ensure default-deny on missing/broken handlers for every adapter; test across adapters. (2026-12-26: `BaseHarness.request_approval`/`request_user_input` fail closed; conformance missing/exception checks plus dedicated Codex/DeepSeek/ACP/Claude/openjiuwen/mock tests cover all adapters.)
- [ ] Sandbox/workspace policy normalization (read-only, workspace-write, full-access, custom roots) with explicit capability mapping; never silently weaken a requested policy.
- [ ] Skill installation: portable skill bundles; adapter-specific target directories; conflict handling (`skip`/`replace`); cleanup semantics.

### Security and privacy

- [ ] Threat model: prompt injection via tools/MCP, malicious workspace files, credential exfiltration, path traversal, unsafe defaults.
- [x] Secret redaction tests across errors/diagnostics/raw events/logs; never log config objects containing keys (`api_key` fields must stay `repr=False`). (2026-12-26: repr-hidden secrets and redaction/leakage tests exist across mock/openjiuwen/Claude/Codex/DeepSeek/ACP.)
- [ ] Credential storage guidance; no secrets in checkpoints/events; optional environment allowlist for child processes.
- [ ] Filesystem permissions for checkpoint DB and logs; Windows/Linux differences.
- [ ] Dependency/supply-chain scanning; pin/hash optional extras; security review before public release.
- [ ] Define telemetry opt-in and data minimization.

### Observability

- [ ] Map events to OpenTelemetry spans/metrics (turn, tool, MCP, approval wait, usage/cost) with trace/span linkage.
- [ ] Normalize cost/budget fields; map openJiuwen/Claude/Codex usage data correctly; define missing-cost semantics.
- [ ] Structured logs with correlation IDs; keep stdout clean for CLI JSON.
- [ ] Debug mode that records redacted event transcripts for adapter debugging; off by default.
- [ ] **Untrusted checkpoints:** validate all checkpoint fields as untrusted input; disallow checkpoint-supplied file paths/URLs unless explicitly trusted; consider signed/encrypted checkpoints for remote use.
- [ ] **Output safety:** truncate/redact tool and MCP results (including images/base64 and terminal escape sequences) before emitting events or rendering in CLI.
- [ ] **Audit logs:** record approvals/denials, tool invocations, session creation/deletion, and policy changes without storing secrets.
- [ ] **Local service security:** bind localhost by default, require auth for remote bind, validate Host/Origin/CORS, TLS for non-loopback, body/size limits.
- [ ] **Secret storage:** optional OS keyring integration for credentials; never write keys to config/checkpoint/event files by default.
- [ ] **Supply-chain:** lockfile/hash policy for optional extras, dependency vulnerability scanning, release provenance/signing.
- [ ] **Workspace trust:** prompt or warn before running untrusted repositories/skills/hooks/MCP servers; document prompt-injection risks.

---

## 11. Workstream J — CLI, UX, docs, developer experience (P1/P2)

- [ ] Expand CLI: `init`/config file, `doctor`, `harnesses`, `capabilities`, `run` (single-turn, streaming, `--resume <checkpoint>`, interactive approvals), `sessions` (`list`/`show`/`delete` once supported), `validate-harness`.
- [ ] Add `--config`/env handling and clear precedence; interactive approval prompt; `--dangerously-auto-approve` naming instead of ambiguous `--approve-tools` if appropriate.
- [x] Human output: separate stderr for tool/approval logs, avoid mixed blank lines, color optional, Windows terminal compatibility. (2026-12-26: CLI writes answer text to stdout and tool/failure notices to stderr with no color dependency; human/JSON/failure/tool tests pass; Windows is the exercised platform.)
- [x] JSON output: stable NDJSON schema, no library logs on stdout, tested with openJiuwen. (2026-12-26: NDJSON uses `event_to_dict`; CLI JSON tests cover stable envelopes; openJiuwen logging routing tests verify console/stdout cleanliness.)
- [x] Adapter install helper (`hd install openjiuwen`? or docs only) and clear missing-dependency errors. (2026-12-26: docs-only path chosen; optional extras documented in README/examples; openJiuwen/Claude/DeepSeek loaders raise `ConfigurationError` with install commands and Codex/ACP raise clear executable/config errors.)
- [ ] Docs site or MkDocs; quickstarts per adapter; migration from other tools; FAQ; troubleshooting (optional dependency install, auth, logs, checkpoints).
- [ ] More examples: custom adapter template, checkpoint handoff, MCP stdio/HTTP, approval policy, live DeepSeek run, multi-turn CLI. Progress (2026-12-26): approval policy example, MCP stdio example, DeepSeek/ACP example profiles, live DeepSeek/OpenCode validation, and a minimal ACP agent template exist; custom adapter template, checkpoint handoff, MCP HTTP example, and multi-turn CLI remain open.
- [ ] `CONTRIBUTING.md`, architecture diagrams, ADR index, changelog, release notes, roadmap sync with this plan.
- [ ] Add shell completion and a concise `hd help`/error-code reference; keep argparse or adopt a CLI library only if justified by complexity.
- [ ] Add a local web UI/dashboard prototype? Decide whether UI is in scope or explicitly deferred; if built, consume the wire protocol, not internal APIs.
- [ ] Add sync convenience wrappers (`run_once`/`run_sync`) if user research shows async-only usage is a blocker.
- [ ] Add docs search, versioned docs, 404/link checks, and analytics-free doc quality checks.
- [ ] Add typed configuration file schema (JSON Schema for `config`/`AgentSpec`) and editor completion.
- [ ] Add migration guides for every breaking change after first external release.
- [ ] Collect user feedback channels (issues, discussions, design partners) and review plan quarterly.

---

## 12. Workstream K — Evaluation, benchmarks, and quality signals (P1)

- [ ] Define representative benchmark task suites per harness class: repo bug fix, multi-file refactor, test generation, research, long-context task, tool + MCP task, approval/HITL task, abort/resume task, handoff task.
- [ ] Pin models/providers and record adapter/SDK versions per benchmark run so comparisons are reproducible.
- [ ] Measure success (tests passing, diff quality, artifact correctness), time-to-first-token, total latency, token usage, cost, tool-call counts, approval waits, and failure categories.
- [ ] Build an internal leaderboard / matrix showing each harness adapter’s strengths, weaknesses, cost profile, and stability per release.
- [ ] Add regression thresholds to CI: benchmark suites that fail on material quality/cost regressions.
- [ ] Add live-test budgets/quotas and a dry-run mode so contributors do not accidentally spend unbounded money.
- [ ] Add evaluation of cross-adapter switching/handoff quality: does a handoff artifact let another harness continue the task correctly?
- [ ] Track adapter reliability metrics from local traces (startup failures, rate limits, aborts, checkpoint restore failures) in an opt-in diagnostics report.
- [ ] Publish an honest benchmark methodology and limitations; do not market benchmarks without reproducibility notes.

## 13. Workstream L — Orchestration, workflows, multi-agent, memory, and context (P1/P2)

### Scope decision

- [ ] Decide whether HarnessDeck stays a single-harness control plane with optional orchestration, or ships a first-class workflow/team layer. Document the boundary in an ADR.
- [ ] Define a minimal workflow model if in scope: sequential/parallel steps, conditions, loops, retries, timeouts, approval gates, checkpoint/resume boundaries, cancellation propagation.
- [ ] Define multi-agent team support: subagent/team hierarchy, delegation, shared workspace rules, budget inheritance, cancellation, nested approvals, team-level observability.
- [ ] Decide whether cross-harness delegation (e.g., Codex or Claude as a tool/subagent inside another harness) is a supported feature or left to adapters; set recursion/depth limits.
- [ ] Ensure team/subagent checkpoints are durable and do not silently lose child sessions on resume.

### Deferred until all planned adapters are added

- [ ] **Team-agent capability audit (post-adapters):** only after `mock`, `openjiuwen`, Claude, Codex, DeepSeek Harness, and the generic ACP adapter are implemented, inspect each adapter and its native SDK for multi-agent/team/subagent support (hierarchy, delegation, shared workspace, cancellation, nested approvals, checkpoint durability, team-level observability). Produce a per-harness support matrix, then decide whether a unified team-agent contract/API can be added across adapters without emulating missing capabilities; if yes, add the core contract, conformance checks, and generic examples, otherwise document team support as adapter-native/out of scope.
- [ ] **DeepAgent sibling-adapter evaluation (post-adapters):** alongside the team-agent audit, evaluate adding `openjiuwen-deepagent` as a separate sibling adapter for DeepAgent-only features (templates, workspace tools, native teams) instead of rewriting the current lightweight `openjiuwen` ReActAgent adapter; see Workstream C8 for the rationale and entry criteria.

### Memory, context, and instructions

- [ ] Define session context/history ownership: what is native harness state vs HarnessDeck state; avoid duplicating transcripts as source of truth.
- [ ] Define compaction policy and observability (compaction happened, tokens before/after) across adapters that support it.
- [ ] Define long-term memory provider abstraction if in scope, including privacy, retention, deletion, and per-agent scoping.
- [ ] Define portable instructions/skills discovery and precedence across `CLAUDE.md`, `AGENTS.md`, openJiuwen manifests, DSH profiles, and HarnessDeck context; make precedence visible to users.
- [ ] Define skill bundle installation, versioning, conflict handling, and cleanup per adapter.
- [ ] Define plan mode/goals/background jobs semantics if exposed through the common contract.
- [ ] Add tests for instruction precedence and skill installation in at least two adapters.

## 14. Workstream M — Interoperability, migration, and ecosystem protocols (P1/P2)

- [ ] **Imports/exporters:** define conversions for Claude (`CLAUDE.md`, skills, settings), Codex (`AGENTS.md`, skills, config), openJiuwen agent templates/manifests, DSH profiles/patches; report lossy or unsupported fields instead of silently dropping them.
- [ ] **Handoff artifact:** versioned JSON bundle (summary, decisions, changed files, artifacts, open tasks, verification commands) with export/import and validation; include tests for cross-harness continuation.
- [ ] **A2A:** decide whether to expose HarnessDeck harnesses as A2A agents (Agent Card, tasks, streaming) and/or call remote A2A agents as tools.
- [ ] **AG-UI / UI streaming:** optional event projection for web frontends; keep core event model independent.
- [ ] **OpenAI-compatible protocols:** decide explicitly whether HarnessDeck serves OpenAI Responses/Chat Completions or only drives harnesses; avoid accidentally becoming a model gateway.
- [ ] **MCP ecosystems:** consider MCP Registry/installed-server discovery, OAuth flows for remote MCP, and resource/prompt support beyond tools.
- [ ] **ACP ecosystem:** track ACP v1/v2, registry entries, and client/agent compatibility; feed findings into Workstream G1.
- [ ] **Editor/IDE integration:** decide whether to offer an ACP server/editor bridge, VS Code tasks, JetBrains/Zed integration, or leave editors to external ACP clients.
- [ ] **Session migration:** explicitly document that native sessions cannot be migrated; provide handoff instead; never silently import a foreign transcript as native state.
- [ ] **Third-party adapter catalog:** list community adapters with verified capability cards and version compatibility; include an “unverified/experimental” label.

## 15. Workstream N — Reliability, performance, operations, and SLOs (P1/P2)

### Failure injection and recovery

- [ ] Add fault-injection fixtures: connection reset mid-stream, malformed JSON/SSE/JSON-RPC frames, 401/403/429/5xx responses, slow/hanging requests, duplicate or out-of-order notifications, server crash, missing final frame.
- [ ] Define retry/backoff policy: which errors are retryable, max attempts, jitter, Retry-After handling, idempotency requirements, and no automatic retry after non-idempotent side effects.
- [x] Implement rate-limit awareness and clear quota/rate-limit error categories across adapters. (2026-12-26: openjiuwen, Claude, Codex, DeepSeek, and ACP classify 429/rate-limit failures with rate-limit codes/categories and tests; mock has no provider calls.)
- [ ] Test crash/restart recovery for runtime + adapters: in-flight turns, queued turns, pending approvals, MCP servers, checkpoints, orphaned child processes.
- [ ] Add resource cleanup on `KeyboardInterrupt`/SIGINT/SIGTERM/Windows Ctrl+Break; kill subprocess trees/job objects; remove temp homes/worktrees/checkpoints if configured.
- [ ] Test disk-full, read-only workspace, locked SQLite DB, corrupted checkpoint DB, missing logs directory, and unwritable default paths.
- [ ] Add dead-letter/quarantine handling for failed scheduled/background jobs (once scheduling exists).

### Performance and capacity

- [ ] Define performance budgets: startup latency, time-to-first-token overhead, event mapping CPU, memory per session, max concurrent sessions, SSE/WebSocket throughput.
- [ ] Benchmark and profile the event codec, BaseHarness queue, and each adapter’s mapping path; optimize large tool outputs and streaming chunks.
- [ ] Limit/truncate large tool results, raw payloads, and diagnostic data with configurable caps; never hold unbounded memory per turn.
- [ ] Soak-test long-running sessions, hundreds of turns, repeated checkpoint saves, and concurrent sessions; watch for leaks in SQLite engines, subprocesses, and event queues.
- [ ] Define backpressure behavior when clients are slow or disconnected (pause/resume streams, spill to disk, or fail cleanly).

### Operations (once a service exists)

- [ ] Define SLOs (availability, turn success rate, p95 latency, approval latency) and alerting.
- [ ] Add health/readiness endpoints, metrics, structured logs, trace correlation, and admin diagnostics.
- [ ] Backup/restore and disaster recovery for session/checkpoint/event stores; upgrade/rollback procedure; schema migration jobs.
- [ ] Capacity planning, queue limits, tenant quotas, and graceful degradation under provider outages.
- [ ] Runbooks for common incidents: auth expiry, provider outage, stuck sessions, orphaned sandboxes, bad plugin rollout.
- [ ] Data retention/cleanup jobs and storage reclamation.

## 16. Workstream O — Legal, compliance, security governance, and community (P1)

### Legal and compliance

- [ ] Choose license and add `LICENSE`; verify compatibility with optional dependencies and any future copied/adapted code.
- [ ] Review terms for each harness: Claude Agent SDK / Claude Code commercial terms and login constraints, Codex CLI/SDK terms, openJiuwen Apache-2.0, DeepSeek Harness MIT, model providers, MCP servers.
- [ ] Add `THIRD_PARTY_NOTICES` / SBOM generation and dependency-license scanning in CI.
- [ ] Confirm naming/trademark usage is descriptive only (no implied affiliation with Anthropic/OpenAI/DeepSeek/Huawei/openJiuwen).
- [ ] Define privacy/data-processing documentation: what is stored locally, retention/deletion, telemetry opt-in, checkpoint/log contents, data residency for hosted deployments.
- [ ] Check export-control/sanctions and enterprise security-questionnaire requirements if distributing commercially.
- [ ] Define contributor licensing (CLA/DCO) and copyright headers if required.

### Security governance

- [ ] Maintain a threat model and security policy with a responsible-disclosure channel.
- [ ] Add dependency scanning, secret scanning, SAST, and release artifact signing/provenance (e.g., SLSA/Sigstore) before public releases.
- [ ] Plugin trust model: decide whether third-party adapters are trusted code, add optional allowlist/signature verification, protect against namespace squatting, and document that loading an entry point executes code.
- [ ] Security review before 1.0 covering authN/Z, localhost binding/CORS/TLS, sandbox boundaries, injection paths, checkpoint integrity, MCP OAuth, and plugin supply chain.
- [ ] Publish a security checklist for adapter authors (secrets, child processes, path handling, permission modes).

### Community, docs governance, and product

- [ ] Add `CONTRIBUTING.md`, code of conduct, issue/PR templates, good-first-issue list, and support policy.
- [ ] Define release cadence and semantic versioning/deprecation policy; add `CHANGELOG.md` and release notes template.
- [ ] Generate API reference docs (mkdocstrings/Sphinx/TypeDoc for future TS), add docs link checker + tested code snippets in CI.
- [ ] Version the docs; archive release-specific docs; keep upgrade guides for breaking changes.
- [ ] Decide documentation languages (English first; Russian/Hebrew/Chinese only with maintenance owners).
- [ ] Build a docs site/landing page with clear “what HarnessDeck is / is not”; include architecture diagram and capability matrix per adapter/version.
- [ ] Run design-partner feedback loops, publish roadmap and benchmark reports responsibly.
- [ ] Decide commercial model/support tiers if the product is commercial; do not bake business logic into core.

### ADR backlog (write before/with implementation)

- [ ] ADR: protocol version negotiation and compatibility policy.
- [ ] ADR: event and checkpoint schema versioning/evolution (including trust boundaries for checkpoint-provided paths).
- [ ] ADR: plugin packaging, discovery, trust, and namespacing.
- [ ] ADR: authentication/secrets handling and subscription vs API-key harnesses.
- [ ] ADR: HITL approval/interaction semantics across adapters.
- [ ] ADR: budgets, cost accounting, and structured output contract.
- [ ] ADR: transport/wire protocol and multi-tenancy model.
- [ ] ADR: workflow/team/memory scope (what stays out of core).
- [ ] ADR: cross-harness handoff and import/export semantics.
- [ ] ADR: error taxonomy and retry/rate-limit policy.

## 17. Workstream P — Product discovery, users, requirements, and competitive positioning (P0/P1)

### Users, jobs, and use cases

- [ ] Define target personas and anti-personas: solo developers switching coding agents, platform/DevEx teams standardizing agent runtimes, agent-framework authors needing an adapter layer, CI/automation engineers, security/governance teams, evaluators/researchers, product teams embedding agents.
- [ ] Run structured interviews/design-partner sessions (target 5–10 per priority segment); capture jobs-to-be-done, current workarounds, buying/approval criteria, blockers.
- [ ] Write user journeys with acceptance criteria: install → choose harness → configure auth/model → first turn → tool approval → abort/retry → resume → switch/handoff → team/service deployment.
- [ ] Create a use-case catalog with explicit requirements and acceptance tests: local coding-agent switching, CI/batch automation, multi-harness evaluation, human-in-loop review, long-running/background tasks, sandboxed team execution, editor integration, offline/local-model use.
- [ ] Interview at least two non-openJiuwen adapter users (Claude/Codex) before committing to adapter roadmap order; validate which native features are truly required.
- [ ] Define usability-test scenarios for CLI first-run, error recovery, approvals, resume, and missing-dependency installation; test with people outside the project.
- [ ] Identify accessibility/localization expectations for CLI/docs (screen readers, non-English docs); decide minimum scope.

### Requirements and traceability

- [ ] Maintain a numbered requirements register: functional (FR-xxx) and non-functional (NFR-xxx: performance, reliability, security, privacy, portability, compatibility, usability, cost).
- [ ] Give each requirement a priority (must/should/could/won’t), acceptance criteria, owner, milestone, linked tests, and linked ADRs.
- [ ] Review requirements traceability at every milestone; no release with untested must-have requirements.
- [ ] Define measurable success metrics/KPIs: install-to-first-turn success rate, time to add a new adapter, contract-conformance pass rate, task success rate, resume success rate, abort latency, p95 overhead vs native harness, crash-free sessions, cost per task, retention/adoption, issue response time, docs success rate.
- [ ] Define explicit out-of-scope/non-goals and revisit only by ADR.

### Competitive and standards landscape

- [ ] Maintain a comparison matrix against Vercel AI SDK Harnesses, Coder Agents/AgentAPI legacy, OpenHands, OpenClaw, native Claude/Codex SDKs, openJiuwen/DSH native tooling, ACP registries, and general agent frameworks (OpenAI Agents SDK, Google ADK, PydanticAI, Microsoft Agent Framework, LangGraph, Mastra).
- [ ] Answer in writing: why HarnessDeck instead of Vercel AI SDK Harnesses or just using one vendor SDK? Identify differentiation (Python-first, openJiuwen/DSH coverage, durable checkpoint/resume, HITL, approvals, handoff, local/enterprise deployment, evaluation).
- [ ] Decide where to adopt existing standards instead of building (ACP, MCP, JSON Schema, OpenTelemetry GenAI, A2A, AG-UI) and where HarnessDeck needs its own contract.
- [ ] Track competitor releases/standards changes quarterly; record build-vs-adopt triggers and deprecation risks.
- [ ] Define positioning/messaging and, if commercial, packaging/pricing/billing hypotheses; validate with users before building metering.
- [ ] Analyze make-vs-adopt for every major feature (e.g., use existing sandbox providers, OTel exporters, JSON-RPC libs) to avoid reinventing commodity infrastructure.

---

## 18. Workstream Q — Execution environments, sandboxes, workspaces, and artifacts (P1/P2)

### Execution backend abstraction

- [ ] Decide whether a portable execution-backend abstraction is in scope: local process (today), Docker/container, microVM, remote sandbox (E2B/Vercel Sandbox/Modal/Fly/SSH devbox), CI runner.
- [ ] Map how each adapter uses its native sandbox/permission settings (Claude sandbox, Codex sandbox/approval policy, openJiuwen local execution, DSH permission presets) vs host-provided execution environments.
- [ ] Define capability negotiation for execution environments: network policy, writable roots, snapshot/restore, max runtime, image/build support, GPU availability.
- [ ] Require fail-closed behavior if a requested isolation level (e.g., read-only, no-network, container) is unavailable; never silently run with weaker isolation.
- [ ] Add sandbox provider plugin interface and test harness; include local no-isolation mode labeled clearly as unsafe for untrusted code.
- [ ] Evaluate existing sandbox abstractions from Vercel AI SDK / E2B / Docker before building a custom one.

### Workspaces and artifacts

- [ ] Define workspace model: repo URL + base commit, dirty state policy, per-session Git worktree/branch, shared vs isolated workspace, cleanup rules.
- [ ] Handle parallel tasks on one repo without collisions; document branch/PR integration and merge conflict handling.
- [ ] Define artifact model: file diffs/patches, generated files, logs, test reports, images/binary artifacts, metadata, checksums, retention/export/download.
- [ ] Standardize file upload/attachment APIs (images, PDFs, binaries) with size limits and MIME validation.
- [ ] Test Windows/Linux/macOS path rules, case sensitivity, symlinks, long paths, Unicode names, permissions/ownership, CRLF/LF, read-only mounts.
- [ ] Handle secrets injection into sandboxes without writing them into workspace files, snapshots, events, or artifacts.
- [ ] Enforce sandbox resource limits (CPU, memory, disk, PIDs, wall-clock, output size) and network egress policies where the backend supports them.
- [ ] Add snapshot/restore and orphan cleanup (containers, VMs, worktrees, temp homes, remote sandboxes); test crash cleanup and TTL reclamation.
- [ ] Document sandbox threat model and prompt-injection exposure for untrusted repos/MCP servers.

---

## 19. Workstream R — Routing, failover, triggers, and background execution (P1/P2)

### Routing and failover

- [ ] Decide whether HarnessDeck routes a task to a harness/model (static choice, capability-based, cost/latency/quality policy, fallback chain) or leaves routing to callers initially.
- [ ] Define safe failover rules: retry vs switch harness; never switch silently after side effects; require explicit handoff bundle if switching mid-task; never relax approvals/sandbox to make fallback succeed.
- [ ] Support model fallback within a harness where the SDK allows it (e.g., Claude fallback models) and distinguish it from harness failover.
- [ ] Define capability-based routing requirements (e.g., needs checkpoint, MCP, vision, approval support) and validation errors when no harness satisfies them.
- [ ] Add deterministic router mode for evaluations/replays; log route decisions and reasons in diagnostics.
- [ ] Consider canary/A-B experiments, per-tenant routing policies, and cost caps per route; expose estimated vs actual cost.
- [ ] Test outage scenarios (provider 429/5xx, auth expiry) and verify loops/cost are bounded.

### Triggers and long-running work

- [ ] Decide scope for host-owned scheduling/triggers: cron, webhooks, queue/event-bus consumers (Kafka/Pulsar/SQS), CI/GitHub events, file watchers, manual start.
- [ ] Define background/detached sessions: run beyond client disconnect, resume on approval, send completion notifications (signed webhooks/email/Slack optional).
- [ ] Specify at-least-once vs exactly-once semantics, idempotency keys, dedupe windows, poison-message handling, DLQ, retry policy, and max attempts for scheduled/queued runs.
- [ ] Handle time zones/DST for schedules, clock changes, overlapping runs, missed fires, pause/resume/delete schedule.
- [ ] Define ownership boundary between host scheduler and native harness background tasks/subagents/schedules; avoid double execution and conflicting retries.
- [ ] Add concurrency/rate limits per trigger/tenant and burst protection.
- [ ] Test long approval waits, restart during scheduled run, cancellation of background jobs, and notification delivery failures.

---

## 20. Workstream S — Domain data model, identifiers, and API information architecture (P1)

- [ ] Write a domain model/glossary covering User, Tenant, Workspace, Harness registration, AgentSpec, Session, Turn, Event, Interaction/Approval, Checkpoint, Artifact, Tool/McpServer, RoutePolicy, Schedule/Trigger, EvalRun, AuditEvent, HandoffBundle.
- [ ] Define entity ownership/lifecycle and relationships; identify what is host-owned vs adapter-owned vs native-harness-owned.
- [ ] Choose ID strategy (UUIDv4 vs UUIDv7/ULID), scoping/uniqueness rules, and mapping between HarnessDeck IDs and native session/thread IDs.
- [ ] Define idempotency key and command-deduplication semantics for send/approve/cancel/schedule.
- [ ] Define timestamp rules: UTC epoch vs timezone fields, monotonic durations, event sequence vs wall-clock time, repeated ID scope across processes.
- [ ] Define state machines and allowed transitions for Session, Turn, Approval/Interaction, BackgroundJob, Schedule, EvalRun; test invalid transitions.
- [ ] Define canonical JSON Schema/TypeScript types (or generated types) for AgentSpec, config, events, checkpoints, wire API, and handoff bundle; version them.
- [ ] Define API information architecture: endpoint/method naming, pagination/filtering, error envelope, idempotency, cancellation, streaming/reconnect, field deprecation.
- [ ] Define persistence schema/migrations and encryption-at-rest fields if hosted; test forward/backward schema migration.
- [ ] Define retention/export/delete and audit-log immutability semantics; document GDPR-style data-subject workflows.
- [ ] Add ADR for the domain model before implementing the service layer (Workstream H).

---

## 21. Testing and QA strategy (P0/P1 across all workstreams)

### Test pyramid

- [ ] Unit tests for every module with pure logic (config validation, codec, result normalization, registry, policy).
- [x] Contract suite executed against every adapter (mock, openjiuwen, Claude, Codex, DeepSeek, ACP, future). (2026-12-26: all six current adapters run the packaged 28-check `ALL_CHECKS` suite through their conformance profiles; future adapters use `harnessdeck.testing`.)
- [x] Deterministic protocol fixtures: fake OpenAI server, fake MCP server, fake app-server (Codex), fake ACP agent, fake Claude CLI/SDK, fake DSH JSON-RPC. (2026-12-26: fake OpenAI server + stdio/HTTP MCP fixtures, fake Claude SDK, fake Codex app-server, fake DSH JSON-RPC runtime, and fake ACP agent live under `tests/integration/fixtures/`.)
- [x] Opt-in live tests per real harness with env-based credentials; skip cleanly when absent; never store secrets. (2026-12-26: openjiuwen, Claude, Codex, DeepSeek, and ACP live modules are env-gated and skip cleanly; DeepSeek and OpenCode ACP live runs passed; Claude/Codex successful model turns still await authentication.)
- [ ] Real package/entry-point installation tests in clean venvs.
- [ ] CI matrix: Python 3.11/3.12/3.13 × Windows/Linux (and macOS where runners exist); optional dependencies installed selectively; live job separate/gated.
- [ ] Coverage target and reporting; tests for docs code blocks where possible.

### Specific missing tests to add now

- [x] `checkpoint_db_path` missing file with `REQUIRE` → `CheckpointError` (code path exists; add explicit test). (2026-12-26: covered by `test_require_missing_checkpoint_store_fails_before_startup`.)
- [x] openJiuwen checkpoint engine cleanup/resource leak check. (2026-12-26: checkpointer pool + `dispose_checkpointer`; unit `test_dispose_checkpointer_disposes_engine` and integration `test_checkpointer_is_disposed_when_harness_stops` / shared-store tests pass.)
- [x] `RunnerLease` concurrent harnesses, failure, separate loops. (2026-12-26: unit tests cover start/release, start=false, start failure, acquire cancellation, shared external runner, stop failure, event-loop reset, and atexit stop; `test_multiple_harnesses_share_runner_and_sqlite_store` covers concurrency.)
- [x] MCP failure/unmount/process cleanup; Streamable HTTP. (2026-12-26: `test_openjiuwen_mcp.py` covers stdio termination on close, partial-mount cleanup, handshake-timeout cleanup, duplicate names, Streamable HTTP round trip with auth, wrong auth, and unreachable endpoints.)
- [ ] Backpressure with `event_buffer_capacity=1` and slow consumer, including stop behavior.
- [ ] Approval handler exception/mismatch/timeout/cancel during abort/stop.
- [ ] Direct `Harness` implementation validation through `Runtime.open`.
- [ ] Entry point real-wheel discovery + name mismatch behavior.
- [ ] Stale docs/terminology scan (optional CI grep for `driver` outside ADR/history).
- [ ] Flakiness policy for live tests (retry policy, timeouts, token budget, model pin).
- [x] Untrusted `checkpoint.data` tests: arbitrary `checkpoint_db_path`, path traversal, malformed checkpoint JSON, mismatched ownership. (2026-12-26: openjiuwen legacy path never-followed/fingerprint/malformed-metadata tests plus ownership/identity validation and malformed checkpoint tests across conformance and Claude/Codex/DeepSeek/ACP/OpenJiuwen.)
- [ ] Auth/TLS/proxy tests: invalid key, expired token, custom CA, HTTP(S)_PROXY, NO_PROXY, non-ASCII credentials failure paths (without logging secrets).
- [ ] Fault-injection tests for every transport: truncated SSE/NDJSON/JSON-RPC, duplicate terminal, unknown event types, out-of-order updates, slow consumer, dropped connection.
- [ ] Process-cleanup tests: MCP stdio child termination, openJiuwen Runner stop, orphan detection, Ctrl+C/SIGTERM/Windows interrupt behavior.
- [ ] Filesystem edge tests: long Windows paths, spaces/Unicode paths, read-only workspace, missing cwd, disk-full simulation, locked SQLite.
- [ ] Rate-limit/retry tests: 429 with Retry-After, 5xx transient, no retry after non-idempotent side effects, exhaustion behavior.
- [ ] Cross-version tests: Python 3.11/3.12/3.13; adapter SDK lower/upper supported versions; old checkpoint/event JSON fixtures.
- [ ] Benchmark and budget guard tests: live suite refuses to run without explicit spend cap/consent.
- [ ] Tests that every adapter stops/cleans up even if its SDK ignores cancellation or raises in `_abort`/`_close`.

---

## 22. Release milestones (suggested)

### Milestone 0.1 — Discovery and feasibility spikes (next)

- [ ] Workstream P: 5–10 user interviews, personas, use-case catalog, requirements register v0, competitive matrix and written differentiation.
- [x] Time-boxed SDK feasibility spikes for Claude (`claude_agent_sdk`), Codex (`codex app-server`), DeepSeek Harness (`deepseek-harness-sdk`), and one ACP agent; record auth/approval/streaming/resume gaps. (2026-12-26: completed through Workstreams D/E/F/G1; auth, capabilities, and gaps are documented in `docs/harnesses/{claude,codex,deepseek,acp}.md` and plan notes.)
- [ ] Workstream S: first domain model/glossary, ID and state-machine decisions; ADR for domain model.
- [ ] Lock scope decisions: hosted service (H) yes/no/later, workflow/teams/memory (L), sandbox abstraction (Q), routing/triggers (R), first release target, license.
- [ ] Add risk-register owners and estimates; select next adapter from evidence, not assumption.
- [ ] Exit criteria: requirements register v0 with acceptance criteria, risk register reviewed, spike reports merged, milestone plan re-baselined.

### Milestone 0.2 — Contract hardening + plugin kit

- [ ] Finish A1 (timeouts/stop semantics), A2 decisions, A7 error/retry/version policy, B conformance kit + template + packaging test, C4 checkpoint resource/edge tests, C5 Runner lifecycle, C7 untrusted-checkpoint fix and redaction tests, C1 investigation/implementation if feasible.
- [ ] Add CI, license decision, README/docs sync, plugin trust model.
- [ ] Exit criteria: every adapter can run reusable conformance checks; clean install wheel test; no known P0 correctness gaps.

### Milestone 0.3 — Claude harness adapter

- [x] Complete Workstream D, including approvals, resume/fork, live tests, docs. (2026-12-26: all Workstream D items are checked; opt-in live tests are in place; a real bounded Claude CLI smoke reached provider 403 and was safely classified; a successful authenticated live model turn still awaits Claude auth.)
- [x] Exit criteria: same contract suite passes for `mock`, `openjiuwen`, `claude`; live smoke documented. (2026-12-26: contract suite passes for all six current adapters; bounded real Claude CLI smoke reached provider 403 and was safely classified; an authenticated live model turn remains pending.)

### Milestone 0.4 — Codex harness adapter

- [x] Complete Workstream E with app-server transport, approvals, dynamic tools, resume. (2026-12-26: all Workstream E items are checked; fake-app-server conformance/integration and opt-in live tests are in place; a successful authenticated live Codex model turn still awaits Codex auth.)
- [ ] Exit criteria: three real adapters + mock; CI matrix green.

### Milestone 0.5 — DeepSeek Harness adapter + generic ACP

- [ ] Complete Workstream F (capabilities honestly limited by SDK) and Workstream G1.
- [ ] Exit criteria: at least two real ACP agents pass basic live smoke; adapter capability matrix published.

### Milestone 0.6 — Execution environments, workspaces, and interoperability

- [ ] Workstream Q essentials: execution-backend abstraction (local + at least one isolated backend such as Docker), per-session workspace/worktree isolation, artifact capture, resource limits, orphan cleanup.
- [ ] Workstream M essentials: `HandoffBundle` export/import validated across at least two harnesses; instruction/skill/settings import-export with lossy-field reporting; versioned JSON schemas for AgentSpec, events, checkpoints, handoff, and wire API (with S).
- [ ] Decide A2A/AG-UI/OpenAI-compatible surfaces in/out; prototype only what is chosen.
- [ ] Exit criteria: parallel tasks on one repo do not collide; untrusted repo runs in isolated mode by default when requested; cross-harness handoff passes acceptance tests.

### Milestone 0.7 — Service/runtime layer + observability

- [ ] Workstreams H/I essentials, built on the S domain model: daemon, JSON-RPC/HTTP, event replay, persistent session store, OTel, approval service, budgets, audit logs, local-service security.
- [ ] Workstream R (only if 0.1 validated it): background/detached sessions, schedules/webhooks/queue triggers, idempotency/dedupe, notifications.
- [ ] Exit criteria: remote client can run/resume/approve sessions across process restart; load/backpressure tests pass; no unbounded spend or orphaned work.

### Milestone 0.8 — Evaluation, interoperability, reliability, and compliance

- [ ] Workstreams K–O essentials: benchmark suite and quality baseline, A2A/AG-UI or other chosen interop surfaces, fault-injection/soak tests, fuzz tests for codecs/transports, SLOs if hosted, legal/license/ToS review, SBOM/scanning, security review, privacy/retention policy, docs site, release policy.
- [ ] Exit criteria: reproducible benchmark report, third-party adapter conformance badge, documented security/privacy posture, no open P0 audit findings, support/maintenance owners named.

### Milestone 0.9 — Scope-gated extensions and public beta

- [ ] Deliver Workstream L (workflows, teams/subagents, memory, compaction, skills) only for the parts validated in 0.1; explicitly document the rest as adapter-native/out of scope.
- [ ] Deliver remaining R items (capability/cost/quality routing, safe failover) and process/worker isolation if risk review requires it.
- [ ] Offline/air-gapped install, local OpenAI-compatible models, corporate proxy/custom CA, config precedence/profiles, accessibility/localization basics.
- [ ] Run external beta with design partners; usability tests for CLI approval/resume/recovery; publish known limitations and compatibility matrix.
- [ ] Exit criteria: no open P1 correctness/security gaps; at least two external users complete real tasks with two different harnesses; upgrade/migration guide tested.

### Milestone 1.0 — Stable public release

- [ ] Freeze protocol v1/v0.x policy, plugin API stability, docs, security review, performance baselines, support matrix, license, release process, support/maintenance plan.
- [ ] Exit criteria: independent third-party adapter built outside the repo passes conformance tests and is installable via entry point.

---

## 23. Assumptions, constraints, and risk register

### Assumptions to validate

- [ ] Primary users are developers/teams who already use or want to switch between multiple agent harnesses, not people needing a new model or a complete autonomous SaaS product.
- [ ] Local-first Python control plane is acceptable for the first releases; hosted service is optional later.
- [ ] At least one maintainer/team can own adapter compatibility as vendor SDKs change (Claude/Codex/DSH release frequently).
- [ ] Users can obtain their own model/harness credentials; HarnessDeck does not need to resell or proxy model access.
- [ ] Vendor SDKs/CLIs remain available and installable on the supported platforms/terms; if not, those adapters may be limited or removed.
- [ ] Network access to package registries and provider endpoints is available for installation/live tests; offline mode is a separate feature.
- [ ] A small-team/single-maintainer budget is assumed until resourcing is decided; estimates below reflect that and must be revisited.
- [ ] Users accept that native harness sessions are vendor-specific and only handoff artifacts (not native migration) are portable.
- [ ] Python ecosystem is acceptable for the core; a TypeScript client can be added over the wire daemon.

### Constraints

- [ ] `openjiuwen` requires Python `<3.14`; importing it is heavy and pulls a large dependency tree.
- [ ] Claude Agent SDK depends on the Claude Code binary/terms; subscription auth cannot be offered by third parties without approval.
- [ ] Codex app-server schema/API evolves with the Codex CLI; DSH is a developer preview that explicitly allows breaking changes.
- [ ] Core must stay dependency-light; vendor SDKs are optional extras.
- [ ] Windows is the current development/verification environment; cross-platform claims require CI evidence.
- [ ] Security-sensitive defaults must fail closed even if that breaks convenience (approvals, sandbox, checkpoints, plugins).

### Risk register

| ID | Risk | Likelihood | Impact | Mitigation / early warning | Owner |
|---|---|---|---|---|---|
| R-01 | Vercel AI SDK Harnesses, vendor SDKs, or ACP-native tooling commoditize the adapter layer | High | High | Keep differentiation (Python, openJiuwen/DSH, HITL, durable resume, handoff, local/enterprise), adopt standards, design-partner feedback, quarterly competitive review | Product |
| R-02 | Vendor SDK/CLI breaking changes break adapters | High | Medium | Pin versions, compatibility tests for min/max SDKs, adapter shims, changelog watch, optional capability degradation, separate packages | Adapter owners |
| R-03 | Security incident via malicious plugins, MCP servers, hooks, or untrusted repos | Medium | High | Threat model, plugin trust/allowlist, fail-closed approvals, sandbox, redaction, security review, disclosure process | Security |
| R-04 | Dependency conflicts across extras or package bloat | Medium | Medium | Core dependency-light, separate adapter distributions, clean-venv matrix, conflict audit, document per-adapter env | Platform |
| R-05 | Runaway model/API spend in dev, live tests, or production | Medium | Medium | Budgets/caps, opt-in live tests, spend guard, usage/cost accounting, retry limits, per-tenant quotas | Product/Platform |
| R-06 | Auth/ToS constraints or subscription login restrictions block users | Medium | High | Native auth delegation, documented auth matrix, API-key path, legal review, design partners | Product/Legal |
| R-07 | DeepSeek Harness preview churn stalls the adapter | High | Medium | Isolate version-specific code, pin versions, capability honesty, treat as optional preview adapter, upstream feedback | Adapter owner |
| R-08 | Performance/backpressure/resource leaks under long sessions/concurrency | Medium | Medium | Soak/load tests, bounded buffers, cleanup tests, benchmarks, process isolation option, SLOs | Engineering |
| R-09 | Scope creep across adapters, workflows, service, UI, memory, eval | High | Medium | Lock non-goals, milestone gates, requirement register, ADRs, say no / park ideas | Product |
| R-10 | Single-maintainer/bus-factor and support overload | Medium | High | Documentation, reusable conformance kit, templates, contributors, limit supported adapter matrix, support policy | Owner |
| R-11 | License/third-party terms or privacy non-compliance | Medium | High | License/ToS review before release, SBOM/notices, privacy policy, retention/delete workflows | Legal/Product |
| R-12 | Hosted service operations, multi-tenancy, and incident burden exceed capacity | Medium | High | Keep local-first; only build hosted features after validated demand; use managed stores/sandboxes; SLOs/runbooks | Owner |
| R-13 | Live tests are flaky/expensive or blocked by missing credentials | High | Low | Mock/fake-transport tests first, opt-in live suite, pinned model/endpoint, retries, budgets, clear skip behavior | QE |
| R-14 | Windows/Linux/macOS/filesystem edge cases cause failures | Medium | Medium | CI matrix, path/permission/Unicode tests, process-cleanup tests, document platform limits | QE |
| R-15 | Checkpoint/telemetry leakage exposes prompts, paths, or secrets | Medium | High | Treat checkpoints as untrusted, redaction tests, encryption/retention policy, audit logs, no secrets in events | Security |

- [ ] Review the risk register at every milestone; assign owners and update likelihood/impact.

---

## 24. Effort model, dependencies, and sequencing

Rough relative sizes assume a small team/single strong generalist; validate with spikes and update after discovery.

| Workstream | Rough size | Depends on | Notes / critical path |
|---|---|---|---|
| 0 / P — Product decisions, users, requirements, competitive analysis | S–M | — | Do first; drives adapter and scope choices |
| A — Core contract/runtime hardening | M | P decisions | Blocks stable plugin API/service |
| B — Plugin SDK/packaging/CI/release | L | A | Conformance kit + real wheel test are P0 |
| C — openJiuwen completion/hardening | L | A, B | HITL and checkpoint security are key |
| D — Claude adapter | XL | A, B, D1 discovery | First new real adapter; likely critical path |
| E — Codex adapter | XL | A, B, D learnings | App-server transport + approvals |
| F — DeepSeek Harness adapter | L | A, B | Preview churn; keep scope honest |
| G — ACP adapter + harnesses | L | A, B, G discovery | High leverage for long tail |
| H — Service/transport/persistence/tenancy | XL | A, B, S (data model) | After adapters validated or in parallel |
| I — Tools/policy/security/observability | L | A, H | Security work is continuous, not a phase |
| J — CLI/UX/docs/DX | M | All adapter work | Incremental; docs site late |
| K — Evaluation/benchmarks | M | D/E/F/G available | Needs at least 2 real adapters for comparison |
| L — Orchestration/workflows/memory/context | L | A, P scope decision | Explicitly decide in/out before building |
| M — Interoperability/migration/ecosystem protocols | L | A, stable data model | Handoff/import-export + protocol decisions |
| N — Reliability/perf/ops/SLOs | L | H if hosted; A/C otherwise | Continuous; fault injection before beta |
| O — Legal/compliance/security governance/community | M | P/license decisions | Start legal/license early, not before 1.0 |
| Q — Execution environments/sandboxes/workspaces/artifacts | L | A, P scope decision | Needed for untrusted/parallel/remote use; can adopt existing sandbox layer |
| R — Routing/failover/triggers/background | L | A, H/L decisions | After basic adapters stable |
| S — Domain model/identifiers/API IA | M | P, A | Must precede service/DB work |

### Suggested critical path

1. **Spikes/discovery:** P (users/requirements/competitive), D/E/F SDK feasibility spikes, S domain model.
2. **Foundation:** A + B (conformance kit, packaging/CI) in parallel with C4/C5 openJiuwen hardening.
3. **First new adapter:** D Claude; then E Codex; then F DSH + G ACP.
4. **Platform:** H service + I security/observability + Q execution environments + S data model.
5. **Quality/product:** K evals + N reliability + M interop + O legal/community; release 1.0.
6. L orchestration/memory and R routing/triggers are scope-gated; do not let them delay the first four adapters unless users prove demand.

### Roles/capacity checklist

- [ ] Product/owner: prioritization, requirements, design partners, risk register, release decisions.
- [ ] Core/platform engineer(s): contracts, runtime, registry, service, security, performance.
- [ ] Adapter owners per harness: vendor SDK tracking, tests, docs, on-call for regressions.
- [ ] QE/test automation: conformance kit, fake transports, CI matrix, live-test guard, flake triage.
- [ ] Security/legal reviewers (part-time or fractional): threat model, ToS/license, privacy.
- [ ] Docs/DevRel: quickstarts, API reference, tutorials, changelog, community.
- [ ] Estimate and assign each milestone with the actual team; review at each milestone gate.

---

## 25. Forgotten-item audit and self-critique

### What went well so far

- The core abstraction is validated by a real openJiuwen adapter and live model runs, not only by mock tests.
- Naming and structure are now coherent: harness adapters, one class per module, folder domains, public re-exports preserved.
- Contract tests caught real semantics issues (single terminal, stop races, single-consumer lease, checkpoint validation).
- Live tests cover real provider behavior, tool calls, memory, abort, and durable resume.

### Honest critique of the current implementation

- **Too much infrastructure vs adapter breadth:** four core layers, CLI, docs, and one real adapter exist, but only openJiuwen is implemented. The next highest-risk unknown is Claude/Codex/DSH integration, not more core abstractions.
- **`BaseHarness` is still large (~420 lines)** and owns many concerns: lifecycle, supervisor, approval helper, convenience event emitters, checkpoint publication. A stricter design would compose smaller collaborators; consider extracting approval and emission helpers after contract work.
- **Global state in openJiuwen adapter:** the process-global `Runner`, `LogManager`/logs, and per-harness checkpointer engines are not fully lifecycle-hardened; concurrency, failure, and interpreter-shutdown behavior need tests.
- **Claims vs tests:** the adapter claims `host_tools` and `mcp_tools`; stdio MCP is tested, Streamable HTTP is only parsed. `host_tools` means native in-process openJiuwen tools, not a portable host-tool gateway; docs should keep that distinction explicit.
- **Checkpoint durability is real but operationally incomplete:** no retention, disposal, cross-process test, corrupt DB test, or protection against exposing absolute local paths in checkpoint JSON sent to a remote host.
- **Security claims are early:** redaction and fail-closed behavior are designed but not exhaustively tested across adapters, logs, raw events, and tool arguments.
- **Plugin mechanism is proven in-process only:** real wheel/entry-point installation and third-party package lifecycle are untested; conformance is not packaged for adapter authors.
- **No CI, coverage, license, or release process:** the project is still a local dev scaffold from an engineering-process perspective.
- **API evolution risk:** event/checkpoint JSON fields changed during refactors (e.g., provider→harness, provider_session_id→native_session_id); no wire-version migration policy exists yet. Freeze before external release.
- **Test scope skew:** mock contract suite is broad; openJiuwen has scenario integration tests but does not run the full contract suite; future adapters need uniform conformance.
- **CLI is basic:** no interactive approvals, resume, config files, session listing, or adapter diagnostics; auto-approve flag is convenient for tests but must not become a dangerous default.
- **OpenJiuwen interrupt behavior is unresolved:** mapping interrupts to `FAILED` is safe but incomplete; HITL is a major openJiuwen capability gap.
- **Untrusted checkpoint path handling is a concrete security gap:** a supplied checkpoint can currently direct the openJiuwen adapter to an arbitrary SQLite `checkpoint_db_path` when none is configured; treat checkpoints as untrusted input and restrict this before remote/service use.
- **Error/retry/rate-limit policy is missing:** adapters map errors ad hoc; there is no shared taxonomy or retry/backoff/429 handling, so clients cannot reliably decide whether to retry or surface limits.
- **No auth UX/flow plan yet:** native subscription logins, token refresh, multi-account profiles, and OS keyring storage are not designed; only env-based API keys are documented.
- **Dependency-conflict risk is unmeasured:** openJiuwen’s large dependency tree may conflict with Claude/Codex/OpenAI SDKs in one environment; separate distributions/virtualenvs may be necessary.
- **No workflow/team/memory layer decision:** the core is single-agent; users asking for agent teams, workflows, shared memory, compaction, or background jobs currently depend entirely on one vendor harness.
- **No interoperability/import-export story yet:** CLAUDE.md/AGENTS.md/skills/config conversion, A2A/AG-UI surfaces, and handoff formats are not specified.
- **No evaluation or reliability baseline:** there are tests, but no benchmark suite, quality/cost/latency baseline, SLOs, or soak/fault-injection matrix; “works on my machine” is not yet measured.
- **Legal/ToS edge cases unexamined:** Claude Agent SDK subscription rules, vendor CLI redistribution, model ToS, MCP server terms, and trademark usage need review before commercial release.
- **Documentation is code-adjacent and can drift:** no generated API reference, docs tests, versioned docs, or capability-matrix automation yet.
- **Windows-first bias:** most testing happened on Windows with openJiuwen; shell behavior, signals, file permissions, and path edge cases on Linux/macOS are unproven.
- **No validated user requirements or competitive response:** the plan is engineering-led; no user interviews, personas, acceptance metrics, or written answer to “why not Vercel AI SDK Harnesses?” exist yet.
- **No execution-environment/sandbox abstraction:** local in-process execution is assumed everywhere; parallel tasks, worktrees, containers/microVMs/remote sandboxes, network policies, artifact capture, and crash-safe cleanup are not designed.
- **No routing/failover/trigger model:** multi-harness failover, capability/cost-based routing, schedules/webhooks/queues, background jobs, and notification semantics are undefined.
- **No formal domain model or requirements traceability:** IDs, ownership boundaries, state machines, idempotency, retention, and API naming live only in code/ADRs; no requirements register ties features to tests/milestones.
- **Process isolation is absent:** adapters/SDKs run in-process; a crashing SDK, leak, or hung native call can affect all sessions. Worker-process isolation and fault domains are not yet evaluated.
- **Configuration precedence/UX is under-specified:** programmatic vs config file vs env vs adapter-native precedence, profiles, hot reload, and validation diagnostics need a single documented model.
- **Local/offline/enterprise environment coverage is thin:** local OpenAI-compatible models, air-gapped installs, corporate proxies/custom CAs, SSO/RBAC/SCIM, and offline docs are not planned in detail.
- **Support/maintenance capacity is unaddressed:** adapter rot, issue triage, security backports, LTS branches, and deprecation notices need owners and budgets after release.
- **Tests lack fuzzing/property-based coverage** for event codecs, JSON-RPC/SSE framing, and config parsers, and no spike/prototype has yet been time-boxed for Claude/Codex/DSH.

### Breadth audit — second pass checklist

Use this checklist when reviewing whether the plan covers every dimension, not only code tasks:

- [ ] **Product:** positioning, non-goals, pricing/licensing, supported personas, design partners, support model.
- [ ] **Architecture:** contract versioning, schema evolution, transport, concurrency, global state, process/sandbox lifecycle, dependency isolation.
- [ ] **Adapters:** mock, openJiuwen, Claude, Codex, DeepSeek Harness, ACP, framework-style adapters (OpenAI Agents SDK, Google ADK, PydanticAI, Microsoft Agent Framework, LangGraph, Mastra).
- [ ] **Protocols:** MCP, ACP, A2A, AG-UI, OpenAI-compatible surfaces, JSON-RPC/SSE/WebSocket, NDJSON codecs, schema generation.
- [ ] **Capabilities:** streaming, tools, MCP, steering, abort, pause/resume, checkpoints/fork/resume, model controls, structured output, budgets, multimodal, skills, subagents, memory, compaction, plan/goal flows.
- [ ] **Reliability:** timeouts, retries, backoff, rate limits, idempotency, failure injection, crash recovery, orphan cleanup, soak/load tests, SLOs.
- [ ] **Security/privacy:** authN/Z, secrets/keyring, redaction, untrusted checkpoints/config, prompt injection, workspace trust, sandbox boundaries, audit logs, data retention, encryption, localhost/remote exposure.
- [ ] **Supply chain/legal:** license compatibility, third-party notices/SBOM, dependency and secret scanning, release signing, ToS, trademarks, contributor licensing, privacy policy.
- [ ] **Evaluation:** reproducible benchmarks, success/cost/latency metrics, regression thresholds, live-test spend guards, honest reporting.
- [ ] **Developer experience:** plugin template/conformance kit, sync + async ergonomics, CLI/UX, error catalog, docs site/API reference, tested examples, shell completion.
- [ ] **Community/release:** contributing guide, code of conduct, issue/PR templates, changelog, semantic versioning, deprecation policy, versioned docs, release cadence, roadmap communication.
- [ ] **Operations:** deployment, observability, backups/restore, upgrades/rollbacks, capacity, quotas, incident runbooks, multi-tenancy, data residency (if hosted).
- [ ] **Users/requirements:** personas, jobs-to-be-done, use-case acceptance criteria, requirements register, traceability, usability tests, KPIs.
- [ ] **Competitive/standards:** comparison with Vercel AI SDK Harnesses/Coder/OpenHands/native SDKs, differentiation, adopt-vs-build, quarterly watch.
- [ ] **Execution environments:** local/container/microVM/remote sandbox, worktrees, artifact capture, network/filesystem/resource policy, snapshots, orphan cleanup.
- [ ] **Routing/triggers/background:** capability/cost/quality routing, safe failover, schedules, webhooks, queues, detached sessions, idempotency, notifications.
- [ ] **Domain/API model:** entities, IDs, state machines, idempotency, UTC/time zones, schema/versioning, retention/export/delete, API naming.
- [ ] **Planning/resourcing:** assumptions, risk register, rough effort/dependencies, critical path, roles/owners, milestone exit criteria.
- [ ] **Offline/enterprise/config:** local models/air-gap, proxies/custom CAs, SSO/RBAC/SCIM, config precedence/profiles, process isolation/fault domains, support/maintenance plans.
- [ ] **Test depth:** property-based/fuzz tests, mutation testing (optional), spike prototypes for Claude/Codex/DSH, failure-injection/chaos/soak tests.

### Things easy to forget (explicitly check these in every milestone)

- [ ] Cancellation and timeout of remote calls, approvals, MCP handshakes, and subprocesses.
- [ ] Cleanup of child processes, MCP servers, SQLite engines, logs, temp homes, and worktrees.
- [ ] Quota/budget enforcement and cost accounting (tokens alone are not enough).
- [ ] Structured output, images/attachments, skills, subagents, plan/goal/compact flows.
- [ ] Session list/delete/fork, handoff artifacts, cross-framework switching.
- [ ] Credential isolation, secret redaction, sandbox/permission semantics, and fail-closed defaults.
- [ ] Windows-specific paths/permissions/signals and Linux/macOS behavior.
- [ ] Python version support (3.11/3.12/3.13) and optional dependency compatibility.
- [ ] Package installation with extras, wheel/sdist contents, and entry-point discovery in clean environments.
- [ ] Schema/versioning for events, checkpoints, wire transport, and adapter SDK compatibility.
- [ ] Observability, logging purity (especially CLI JSON stdout), and debugging ergonomics.
- [ ] Documentation accuracy after every rename/behavior change; stale links and old screenshots.
- [ ] License, third-party notices, security policy, contribution process, changelog, release notes.
- [ ] Real auth flows for subscription-based harnesses vs API keys; terms-of-service constraints.
- [ ] Multi-tenant isolation, audit trail, rate limits, and data retention if hosted.
- [ ] Adapter-specific native features (hooks, skills, subagents, profiles, plugin systems) without leaking native objects into the public contract.
- [ ] Test flakiness, live-cost budgets, timeouts, and graceful skip when credentials/harnesses are absent.
- [ ] Backward compatibility/deprecation plan once external users exist.
- [ ] Plugin trust model/signatures/allowlists and namespace squatting; loading an entry point executes third-party code.
- [ ] Dependency-conflict testing across extras and a lowest/highest supported adapter-SDK version matrix.
- [ ] Untrusted checkpoint/input path handling and checkpoint integrity for remote/hosted use.
- [ ] Auth UX (browser/device login, token refresh, keyring, multi-account) and rate-limit handling.
- [ ] Sync convenience API vs async-only ergonomics; interactive terminal/UI behavior on Windows/Linux.
- [ ] Documentation generations: API reference, versioned docs, tested snippets, link checks, capability matrix automation.
- [ ] Evaluation/benchmark and performance/soak baselines before marketing quality claims.
- [ ] Legal review of vendor terms, third-party notices, SBOM, trademarks, privacy/data-retention policy.
- [ ] Explicit non-goals/out-of-scope statement to prevent feature creep.

### Open questions for the product owner

- [x] Which adapter is next: **Claude or Codex**? (Recommendation: Claude first for personal/enterprise coding usage; Codex second.) — resolved by execution (2026-12-26): Claude, Codex, DeepSeek Harness, and generic ACP are implemented in that order.
- [ ] Should adapters be separate distributions immediately, or stay extras in one wheel until v0.4?
- [ ] License choice.
- [ ] First release target: local CLI + Python SDK, or hosted service/daemon?
- [ ] Must-have for v0.2: HITL approvals across all adapters, or more adapters without HITL?
- [ ] Acceptable live-test budget and which model/endpoint should CI use?
- [ ] Windows-only or cross-platform support commitment?
- [ ] Is a workflow/team/memory layer in scope for HarnessDeck, or should it stay adapter-native?
- [ ] Plugin trust policy: should third-party harness adapters be trusted by default, or require explicit allowlisting/signatures?
- [ ] Default budget/cost policy and whether HarnessDeck should enforce spend caps itself.
- [ ] Is A2A/AG-UI/OpenAI-compatible serving in scope, or explicitly out of scope?
- [ ] Do we need hosted/multi-tenant service at all, or is local-first the product?
- [ ] Is a portable sandbox/execution backend abstraction (Q) required for 1.0, or can adapters rely on native sandbox settings first?
- [ ] Should HarnessDeck route/fail over between harnesses or trigger scheduled/background runs itself (R), or leave that to callers?
- [ ] Which two-ish priority user segments and use cases should define 1.0 acceptance?

---

## 26. Definition of done for any harness adapter

- [x] Package under `harnesses/<name>/` with one primary class per module and meaningful file names. (2026-12-26: satisfied by all built-in adapters.)
- [x] `adapter.py` exposes `HarnessInfo` + `create(config)`; no vendor imports at module import time. (2026-12-26: satisfied by all built-in adapters; vendor SDKs load lazily/inside adapter runtime code.)
- [x] Config validation with clear `ConfigurationError`; secrets have `repr=False` and never enter events/checkpoints. (2026-12-26: satisfied by all built-in adapters with config/redaction tests.)
- [x] `Harness` implementation subclasses `BaseHarness` (or implements and tests the full protocol). (2026-12-26: all built-in harness implementations subclass `BaseHarness`.)
- [x] Capability card matches actual tested behavior; unsupported operations raise `UnsupportedCapabilityError`. (2026-12-26: capability assertions and conformance unsupported-operation checks pass for all built-in adapters.)
- [x] Lifecycle: `NEW → IDLE → RUNNING → IDLE → STOPPED`; idempotent/concurrent stop; startup failure cleanup. (2026-12-26: conformance lifecycle/stop checks and adapter startup-failure tests pass for all built-ins.)
- [x] Turns: normalized stream; exactly one terminal event; no adapter events after terminal; safe errors. (2026-12-26: conformance turn/invariant checks and adapter failure tests pass for all built-ins.)
- [x] Interactions: approval allow/deny/missing-handler/exception/cancel; fail closed. (2026-12-26: conformance and adapter interaction tests cover all built-ins.)
- [x] Steering/abort/model controls/checkpoints only if implemented and tested; otherwise absent from capabilities. (2026-12-26: capability cards, conformance capability-gated checks, and unit metadata tests cover all built-ins.)
- [x] Unit tests for config/logic without vendor SDK; deterministic integration tests; opt-in live tests. (2026-12-26: each built-in adapter has unit tests, deterministic fake/fixture integration tests, conformance profile, and env-gated live tests.)
- [x] Contract suite passes; reusable conformance checks updated if needed. (2026-12-26: all six built-in adapters pass the 28-check `ALL_CHECKS` suite; kit guards updated for adapters without abort/HostTools.)
- [ ] Adapter docs, README capability row, architecture table, changelog, and example updated. Progress (2026-12-26): docs, README capability rows, architecture table, plan notes, and example profiles are updated for openjiuwen/Claude/Codex/DeepSeek/ACP; `CHANGELOG.md` is still absent.
- [ ] `ruff`, `mypy --strict`, full pytest suite, and clean-install smoke test pass.
- [ ] Child processes, temp homes, checkpoints, logs, MCP servers, and resources are cleaned up.
- [ ] Auth failures, rate limits/429, 5xx, timeouts, TLS/proxy/custom-CA behavior are mapped and tested; no retries after unsafe side effects.
- [ ] Fault-injection tests pass (truncated streams, malformed frames, duplicate/out-of-order events, dropped connection, crash/restart).
- [ ] Large outputs, binary data, Unicode/long paths, read-only workspaces, and Windows/Linux differences are covered or explicitly documented.
- [ ] Security checklist complete: untrusted inputs/checkpoints, redaction tests, child env allowlist, workspace trust, plugin trust, log hygiene.
- [ ] Live tests are opt-in, spend-capped, documented, and never required for the basic offline test suite.
- [ ] Benchmark/performance numbers captured for the adapter; no unbounded buffering or obvious leak in soak tests.
- [ ] Capability matrix/docs generated or verified against `HarnessInfo`; examples/docs code blocks tested.
