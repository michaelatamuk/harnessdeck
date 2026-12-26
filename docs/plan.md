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
- [ ] **Adapter priority:** Claude vs Codex vs DeepSeek Harness vs generic ACP. Recommended order: Claude → Codex → DeepSeek Harness → ACP; validate with user demand.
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
- [x] “One primary class per module” refactor: 92 Python source files, zero files with more than one top-level class.
- [x] `HarnessProvider`/`ProviderInfo`/`ProviderRegistry`/`Driver*` naming replaced by harness/adapter vocabulary.

### 1.2 Mock adapter

- [x] Streaming text, tool events, approvals (allow/deny/fail-closed), follow-ups, steering, graceful abort, forced-stop path.
- [x] Checkpoint/resume, model discovery/selection, structured failed turns.
- [x] Reference contract tests (mock) covering event invariants, single-consumer lease, checkpoints, interactions, stop races.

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

### 1.4 CLI, docs, tests

- [x] `hd` / `hdeck`: `harnesses`, `capabilities [harness]`, `run --harness ... [--json] [--approve-tools]`.
- [x] Examples: mock run, checkpoint resume, openJiuwen tool agent.
- [x] Docs: README, architecture, adapter guide, openJiuwen adapter doc, ADR 0001 (core contract), ADR 0002 (naming).
- [x] Tests at baseline: **81 passed, 1 skipped** (live module skipped without env); live: 5 passed on openJiuwen 0.1.19 and 0.1.23.post1; 9 deterministic integration tests + 5 live passed on 0.1.23.post1.
- [x] `ruff` and `mypy --strict` clean.
- [x] Git history: initial scaffold → openJiuwen adapter → steering/MCP/checkpoints/live tests → naming refactor → registration validation/docs → module split.

### 1.5 Known limitations and debts at baseline

- [ ] `runtime/base_harness.py` is still ~420 lines (one class). Acceptable for a central state machine, but split further if a strict <300-line policy is desired.
- [ ] `core/events/codec.py` is 225 lines of functions; `cli/main.py` is 176 lines of functions. No multi-class issue, but could be split by command/rendering later.
- [ ] No fork/list/delete session operations, budgets, structured-output request, or durable event replay.
- [ ] `CHECKPOINT` semantics do not include adapter-side retention/cleanup; openJiuwen creates a SQLite engine per harness and does not explicitly dispose it.
- [ ] `checkpoint_db_path` is stored inside checkpoint data; assess privacy/path-leak implications before exposing checkpoints over a network.
- [ ] openJiuwen adapter still lacks host-interaction/approval wiring, model switching, pause/resume, multimodal input, and structured output/budgets.
- [ ] No CI, coverage, packaging test, or Python 3.11/3.12 run yet.
- [ ] No real external third-party adapter has been installed via an actual built wheel; entry-point loading is monkeypatch-tested only.
- [ ] No `LICENSE`, changelog, contribution guide, security policy, or release process.

---

## 2. Workstream A — Core contract and runtime hardening (P0/P1)

### A1. Turn timeouts, cancellation, and stop semantics (P0)

- [ ] Add per-turn timeout/deadline in `HarnessInput.metadata` or a typed `TurnOptions`; enforce in runtime and/or adapters.
- [ ] Define stop-with-active-turn timeout so a stuck adapter cannot hang `stop()` forever.
- [ ] Decide and document semantics for queued follow-up turns when `stop()` is called: currently they are dropped silently; either emit terminal `ABORTED` events per accepted queued turn or explicitly document/justify dropping.
- [ ] Ensure pending approvals/interactions are cancelled on abort/stop and add tests (approval handler blocked forever while abort/stop occurs).
- [ ] Add cancellation tests for all adapter hooks: `_run_turn` awaiting network, `_abort` raising, `_close` raising.
- [ ] Ensure `BaseHarness.stop()` can complete while a full event buffer has a slow/no consumer, or document/handle the backpressure limitation with a bounded shutdown path.
- [ ] Add test for `stop()` racing with natural turn completion, abort-request racing completion, and duplicate terminal prevention (some exist; add explicit timeout paths).
- [ ] Add deadline/timeout to `RunnerLease.acquire/release` and adapter startup.

### A2. Lifecycle gaps (P1)

- [ ] Decide whether `start()` after `STOPPED`/`FAILED` is forbidden forever (current: NEW→IDLE→STOPPED only) or supported by creating a new cycle; document and test.
- [ ] Decide if `HarnessState.PAUSED` and `FAILED` will be implemented or removed from the public state machine; at present pause/resume always raises unsupported and FAILED is not used as a resting state.
- [ ] Define pause/resume contract for adapters that can support it (state transitions, queued input, event semantics); mock should implement or contract should keep it explicitly optional.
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
- [ ] Add runtime-level `list_sessions` / `delete_session` backed by a session store, not by scraping adapter internals.
- [ ] Design cross-adapter handoff artifact (`HandoffBundle`: summary, decisions, artifacts, changed files, open tasks) and an explicit switch flow; do not migrate native sessions.
- [ ] Design a portable `AgentSpec` / compiler for instructions, tools/MCP, skills, model preferences, policy, limits; reject unsupported native fields explicitly.
- [ ] Decide whether agent teams/subagents are first-class in the contract or remain adapter-native `ItemEvent`s.

### A5. Event and checkpoint contract evolution (P1)

- [ ] Add schema/version metadata to event envelopes or codec; define compatibility policy for unknown payload types.
- [ ] Decide whether raw/telemetry frames should be filterable at runtime (openJiuwen ignores `context.usage`/`tracer_*`; mock has none).
- [ ] Add tests for `RawEvent` roundtrip, unknown raw fields, large payload truncation limits, and codec backward compatibility.
- [ ] Audit `EventChannel.turn_events()` wrong-turn-id behavior (currently consumes up to first STARTED then raises); document and test all variants.
- [ ] Add explicit error taxonomy/consistency check across adapters (codes/categories).
- [ ] Add platform/version compatibility policy for checkpoints and resume policy semantics.

### A6. Code quality and structure follow-ups (P1)

- [ ] Decide whether to extract `request_approval` and stop logic from `base_harness.py` into helper modules to reduce the file below ~350 lines.
- [ ] Review comments/docstrings for stale wording after the harness-adapter rename.
- [ ] Ensure all public exports are documented and covered by import smoke tests.
- [ ] Add a small test that walks `__all__` of core/runtime and imports each symbol.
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

- [ ] **Reusable conformance kit (P0):** move `tests/contract` into a packaged `harnessdeck.testing` (or `harnessdeck.conformance`) with a driver profile API (plain prompt, tool prompt, slow/abort prompt, steer prompt, approval prompt, checkpoint expectations), so any adapter author can run the same checks.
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

- [ ] Investigate and map openJiuwen ReActAgent interrupts (`result_type=interrupt`) to the HarnessDeck approval/user-input channel:
  - approval/permission interrupts → `ApprovalRequest` and fail-closed behavior;
  - ask-user interrupts → user-input interaction;
  - workflow/external-tool interrupts → typed interaction or explicit unsupported error.
- [ ] Resume the paused openJiuwen turn/session with the host response; keep the same HarnessDeck turn alive while waiting (no fake terminal failure).
- [ ] Cancel pending interactions on abort/stop; test handler exceptions, handler timeout, denied approvals, and missing handler.
- [ ] Verify whether approvals are available on plain `ReActAgent` or require rails/DeepAgent; document exact supported scope.
- [ ] Add deterministic tests and at least one live test if the SDK supports it.
- [ ] Add capability flags for interaction support if needed, or document host capability requirements.

### C2. Model and lifecycle controls (P1/P2)

- [ ] Model discovery/selection: check whether openJiuwen supports safe runtime model config changes or re-creation with preserved session; implement `MODEL_DISCOVERY`/`MODEL_SELECTION` only if behavior is reliable.
- [ ] Pause/resume: implement only if openJiuwen exposes a real pause mechanism; otherwise keep `UnsupportedCapabilityError` and document.
- [ ] Structured output and per-turn budgets: map if openJiuwen exposes them; otherwise keep unsupported.
- [ ] Expose config knobs for temperature/top_p/max_tokens/custom headers if supported by `ReActAgentConfig`; validate and document.

### C3. MCP hardening (P1)

- [ ] End-to-end test Streamable HTTP MCP against a local HTTP MCP fixture; test auth headers and timeout.
- [ ] Test MCP failure cleanup: unreachable server, handshake timeout, tool registration failure, duplicate server names; ensure no leaked subprocesses or `Runner` resources.
- [ ] Verify unmount actually terminates stdio child processes; add a process-leak test.
- [ ] Support tool allowlists/filtering (equivalent of `set_mcp_tool_allowlist`) if needed.
- [ ] Decide whether temporary Cordis overlays / profile patches are needed instead of global `Runner.resource_mgr` registration for multi-session isolation.
- [ ] Add docs for portable MCP JSON schema; validate HTTP fields; consider native-object-only for advanced transports.

### C4. Checkpoint hardening (P0/P1)

- [ ] Explicitly dispose/close the SQLite checkpointer/engine when a harness closes (investigate public API in openJiuwen; if none, document lifecycle and test resource cleanup).
- [ ] Add test for missing checkpoint DB file path, corrupt DB, empty DB, missing session inside existing DB; fail clearly when `REQUIRE`.
- [ ] Add **cross-process** resume test: create checkpoint in subprocess A, resume in subprocess B using the same DB path and checkpoint JSON.
- [ ] Stress test multiple concurrent harnesses sharing one DB (SQLite locking/timeouts) and different workspaces/homes.
- [ ] Decide default DB location; ensure parent directory permissions are appropriate; avoid leaking local absolute paths in checkpoints exposed remotely.
- [ ] Add retention/cleanup story for old sessions; document that `delete_session` is not yet available.
- [ ] Document checkpoint schema/version migration expectations and openJiuwen version compatibility limits.

### C5. Runner and process lifecycle (P1)

- [ ] Test multiple concurrently open openJiuwen harnesses on one event loop; verify Runner is started once and stopped only after the last closes.
- [ ] Test `Runner.start()` failure, `Runner.stop()` failure, cancellation during acquire/release, and `Runtime` created on different event loops in the same process.
- [ ] Decide behavior when another library in the process already configured openJiuwen's global Runner; avoid or explicitly guard global config assumptions.
- [ ] Add shutdown/atexit best-effort to stop the Runner.
- [ ] Verify openJiuwen log routing: its file logs and stdout/stderr behavior, especially `hd run --json` purity; add a test or route logs away from stdout.

### C6. Native tools, skills, and performance (P1/P2)

- [ ] Validate native tool objects more deeply (card fields, async functions, duplicate names) and surface clear `ConfigurationError`.
- [ ] Decide how openJiuwen skills/agent templates/rails are exposed in config; test at least one template/skill path.
- [ ] Measure latency/token overhead of the rail/streaming/turn creation and document.
- [ ] Add test for openJiuwen-native `on_tool_exception` path (tool raises) and confirm `ToolEvent(FAILED)`.
- [ ] Add conformance suite execution for openJiuwen beyond scenario tests.
- [ ] Track openJiuwen 0.2 changes; pin upper bound and add compatibility tests for each supported version (`0.1.19`, `0.1.23.post1`, future).
- [ ] Update README/docs whenever openJiuwen log/API behavior changes.

### C7. Security, auth, and environment hardening (P0/P1)

- [ ] **Untrusted checkpoint path risk:** when no `checkpoint_db_path` is configured, the adapter currently follows `checkpoint.data["checkpoint_db_path"]`. Restrict/validate this (explicit configured store wins; path allowlist/trusted checkpoints; never accept arbitrary paths from remote/untrusted checkpoint JSON).
- [ ] Add TLS/proxy/custom-CA configuration tests (`verify_ssl`, corporate proxy env, self-signed cert guidance) and redact errors safely.
- [ ] Validate auth failures (401/403/429) map to clear, safe error categories with retry hints where appropriate.
- [ ] Verify no API keys/headers appear in logs, events, checkpoints, or raised error messages with explicit redaction tests.
- [ ] Test SQLite store permissions/Windows ACL implications and cleanup behavior.
- [ ] Confirm openJiuwen logs do not leak prompts/secrets unexpectedly and can be routed/disabled via documented config.
- [ ] Add `OPENJIUWEN_*` env-var precedence tests and avoid accidental inheritance of unrelated `API_KEY`/`MODEL_NAME` values in multi-harness environments; document fallback order.
- [ ] Test large tool outputs, unicode/non-ASCII paths, long Windows paths, read-only workspaces, and missing cwd.

---

## 5. Workstream D — Claude Agent SDK harness adapter (P0)

Build under `src/harnessdeck/harnesses/claude/` with lazy `claude_agent_sdk` import and optional extra.

### D1. Contract and config

- [ ] Create `adapter.py` (`ClaudeAdapter`, `HarnessInfo`), `config.py`, `harness.py`, mapping/serialization modules.
- [ ] Config: `cwd`, `settings` isolation, `setting_sources`, system prompt mode (append vs replace), model/fallback model, permission mode, max turns, allowed/disallowed tools, MCP servers, hooks, subagents, skills, sandbox settings, `cli_path`, `env`, `add_dirs`, checkpoint/session options.
- [ ] Decide subscription vs API-key auth support and document constraints (Anthropic commercial terms; no third-party claude.ai login unless approved).
- [ ] Validate all config keys with clear `ConfigurationError`; never pass secrets through events/checkpoints.

### D2. Lifecycle and event mapping

- [ ] Map `query()` / `ClaudeSDKClient` messages: system init (model/tools/commands), assistant text/thinking/tool_use, user tool_result, result message (success/error, usage, cost, stop reason), partial/stream events if enabled.
- [ ] Map `TurnResult` and exact usage/cost fields; preserve structured output if requested.
- [ ] Sessions: generated ID vs provided, `resume`, `continue`, `fork_session`, resume policy validation.
- [ ] Permissions: `can_use_tool` → `ApprovalRequest`/`ApprovalResponse`; fail closed; permission mode and tool allow/deny mapping.
- [ ] Hooks: map relevant hook callbacks to policy/observation without blocking event stream; redact hook data.
- [ ] Steering: streaming-input mode if supported; otherwise capability not declared.
- [ ] Abort: `ClaudeSDKClient.interrupt()` / cancellation; reconcile terminal event exactly once.
- [ ] Model discovery/selection: map SDK/CLI model list and `set_model` where available.
- [ ] Checkpoints: opaque session ID + fork/resume rules; do not combine with unsupported features.

### D3. Tests and docs

- [ ] Unit tests for config validation without importing the SDK.
- [ ] Fake Claude CLI/SDK transport test if practical; otherwise mock at adapter SDK boundary plus live opt-in tests.
- [ ] Live tests (opt-in env) for plain turn, tool call, follow-up, abort, resume/fork, approval allow/deny.
- [ ] Settings isolation test (no accidental `~/.claude` reads in CI/deployed hosts).
- [ ] Windows and Unix process tests.
- [ ] Adapter docs with supported skills/subagents/MCP/hook fields, limitations, and auth options.

---

## 6. Workstream E — Codex harness adapter (P1)

Build under `src/harnessdeck/harnesses/codex/`.

### E1. Transport and config

- [ ] Decide transport: official `openai-codex` Python SDK (if it exposes needed controls) vs direct `codex app-server` JSON-RPC over stdio (likely needed for approvals/dynamic tools/history). Prefer direct JSON-RPC or thin wrapper around the SDK client.
- [ ] Pin supported Codex CLI/app-server versions; generate/pin JSON schemas from `codex app-server generate-json-schema` or TS schema for tests.
- [ ] Config: `codex_bin`, `cwd`, `sandbox` (read-only/workspace-write/full-access/legacy), approval policy, model, reasoning effort, MCP servers, dynamic tools, config/TOML overrides, `CODEX_HOME` isolation, env, images/input attachments.
- [ ] Handle native login (ChatGPT account, API key) and report auth/rate-limit errors clearly; never persist secrets in checkpoints.

### E2. Protocol mapping

- [ ] Thread lifecycle: `thread/start`, `thread/resume`, `thread/fork`, `thread/read`, title/source metadata.
- [ ] Turn lifecycle: `turn/start`, `turn/steer` if available, `turn/interrupt`, `turn/completed`/failed statuses.
- [ ] Event mapping: item started/updated/completed types (agent message, reasoning, command execution, file changes, MCP tool call, web search, plan, subagent, etc.) → normalized payloads + `RawEvent` for unknown items.
- [ ] Server-initiated requests: command/file approval, user input, dynamic tool calls → interaction channel with responses/denials, fail closed.
- [ ] Dynamic host tools if supported by app-server; preserve tool definitions across resume per Codex rules.
- [ ] Usage/rate-limit mapping; cost if available.
- [ ] Structured output and output schema per turn if supported.
- [ ] Model list and selection per turn/thread; model/provider switching semantics.
- [ ] Checkpoints: thread ID + saved provider/config; resume/fork; verify `threadSource` and workspace isolation.

### E3. Tests and docs

- [ ] Fake app-server JSON-RPC harness for deterministic protocol tests (no real Codex required): start, turn stream, approval requests, failure, interrupt, resume.
- [ ] Contract tests + live opt-in tests with real Codex auth.
- [ ] Subprocess cleanup, stderr containment, JSONL framing, large-message limits.
- [ ] Version compatibility matrix and docs.

---

## 7. Workstream F — DeepSeek Harness adapter (P1, preview-risk)

Build under `src/harnessdeck/harnesses/deepseek/`; treat DSH as a fast-moving developer preview.

- [ ] Pin DSH SDK/runtime version (`deepseek-harness-sdk` current line `0.3.0rc2`); expect breaking changes; add compatibility shim layer.
- [ ] Wrap `DeepSeekHarness` Python SDK: `dsh_home` (explicit isolated home, never implicit `~/.dsh`), `cwd`, profile (`sdk`/`sdk-minimal`/custom), patches, provider, model, reasoning effort, max tokens.
- [ ] Session create/resume (`resume_session`, session ID), working directory get/set.
- [ ] Notification mapping: `turn/start`, `step/start`, assistant text/reasoning chunks, tool call/result, subagent started/finished, usage, compaction/goal/plan events; unknown notifications → `RawEvent`.
- [ ] Approvals: low-level `HarnessClient.next_request()` / `approval/request` → `ApprovalRequest`/`ApprovalResponse`; concurrent request-handler thread design; fail closed.
- [ ] User questions (`on_user_question` / `ask_user_question`), plan review, permission commands; map if SDK exposes.
- [ ] Control capabilities: check SDK for abort/steer/cancel; if absent, do **not** claim them (current DSH Python SDK does not expose general mid-turn abort/steer; kill/restart is not equivalent).
- [ ] MCP plugin configuration via DSH patches/profiles; test mount and cleanup; avoid global resource conflicts.
- [ ] Checkpoint persistence: check DSH session resume semantics; store required home/profile identity; decide whether durable checkpoints are possible without DSH home or need host-managed state.
- [ ] Model/provider selection per runtime/profile; structured output/budget support if available.
- [ ] Tests: config/unit; fake JSON-RPC runtime harness if feasible; real DSH live tests (opt-in), Mac/Linux/Windows notes; Windows first since current environment is Windows.
- [ ] Docs: developer-preview warnings, capability matrix, plugin/native-extension limits, profile/patch examples.

---

## 8. Workstream G — Generic ACP adapter and additional harnesses (P1/P2)

### G1. Generic Agent Client Protocol adapter

- [ ] Implement an ACP client transport over stdio (JSON-RPC line-delimited), process spawn/cancel/close, stderr handling.
- [ ] Protocol surface: `initialize`, `session/new`, `session/load`/resume (where available), `session/prompt`, `session/cancel`, `session/update` notifications, permission requests, fs/terminal callbacks if required by agents, auth methods.
- [ ] Map ACP content blocks, tool calls/updates, plan updates, usage/cost when provided, permission options → HarnessDeck capabilities/interactions.
- [ ] Capability negotiation: ACP variants/versions and per-agent feature differences; unsupported features must fail loudly.
- [ ] Handle ACP v1 vs v2-preview differences and schema changes; pin schema/version.
- [ ] Build fake ACP agent for deterministic contract tests.
- [ ] Test with real ACP agents: Gemini CLI (`--acp`), OpenCode, OpenHands, Goose, GitHub Copilot CLI, Cursor CLI, Qwen Code, Cline (pick a representative subset per release).
- [ ] Document that ACP is the long-tail path; Claude/Codex native adapters remain primary for richer native capabilities.

### G2. Additional harnesses to add after the first four

- [ ] **Gemini CLI** (native ACP; lower effort).
- [ ] **OpenCode** (ACP; popular open-source coding agent).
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
- [ ] Do **not** add AutoGen/Semantic Kernel separately (superseded by Microsoft Agent Framework); do not add raw model SDKs as harness adapters.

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
- [ ] Ensure default-deny on missing/broken handlers for every adapter; test across adapters.
- [ ] Sandbox/workspace policy normalization (read-only, workspace-write, full-access, custom roots) with explicit capability mapping; never silently weaken a requested policy.
- [ ] Skill installation: portable skill bundles; adapter-specific target directories; conflict handling (`skip`/`replace`); cleanup semantics.

### Security and privacy

- [ ] Threat model: prompt injection via tools/MCP, malicious workspace files, credential exfiltration, path traversal, unsafe defaults.
- [ ] Secret redaction tests across errors/diagnostics/raw events/logs; never log config objects containing keys (`api_key` fields must stay `repr=False`).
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
- [ ] Human output: separate stderr for tool/approval logs, avoid mixed blank lines, color optional, Windows terminal compatibility.
- [ ] JSON output: stable NDJSON schema, no library logs on stdout, tested with openJiuwen.
- [ ] Adapter install helper (`hd install openjiuwen`? or docs only) and clear missing-dependency errors.
- [ ] Docs site or MkDocs; quickstarts per adapter; migration from other tools; FAQ; troubleshooting (optional dependency install, auth, logs, checkpoints).
- [ ] More examples: custom adapter template, checkpoint handoff, MCP stdio/HTTP, approval policy, live DeepSeek run, multi-turn CLI.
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
- [ ] Implement rate-limit awareness and clear quota/rate-limit error categories across adapters.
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

## 17. Testing and QA strategy (P0/P1 across all workstreams)

### Test pyramid

- [ ] Unit tests for every module with pure logic (config validation, codec, result normalization, registry, policy).
- [ ] Contract suite executed against every adapter (mock, openjiuwen, Claude, Codex, DeepSeek, ACP, future).
- [ ] Deterministic protocol fixtures: fake OpenAI server, fake MCP server, fake app-server (Codex), fake ACP agent, fake Claude CLI/SDK, fake DSH JSON-RPC.
- [ ] Opt-in live tests per real harness with env-based credentials; skip cleanly when absent; never store secrets.
- [ ] Real package/entry-point installation tests in clean venvs.
- [ ] CI matrix: Python 3.11/3.12/3.13 × Windows/Linux (and macOS where runners exist); optional dependencies installed selectively; live job separate/gated.
- [ ] Coverage target and reporting; tests for docs code blocks where possible.

### Specific missing tests to add now

- [ ] `checkpoint_db_path` missing file with `REQUIRE` → `CheckpointError` (code path exists; add explicit test).
- [ ] openJiuwen checkpoint engine cleanup/resource leak check.
- [ ] `RunnerLease` concurrent harnesses, failure, separate loops.
- [ ] MCP failure/unmount/process cleanup; Streamable HTTP.
- [ ] Backpressure with `event_buffer_capacity=1` and slow consumer, including stop behavior.
- [ ] Approval handler exception/mismatch/timeout/cancel during abort/stop.
- [ ] Direct `Harness` implementation validation through `Runtime.open`.
- [ ] Entry point real-wheel discovery + name mismatch behavior.
- [ ] Stale docs/terminology scan (optional CI grep for `driver` outside ADR/history).
- [ ] Flakiness policy for live tests (retry policy, timeouts, token budget, model pin).
- [ ] Untrusted `checkpoint.data` tests: arbitrary `checkpoint_db_path`, path traversal, malformed checkpoint JSON, mismatched ownership.
- [ ] Auth/TLS/proxy tests: invalid key, expired token, custom CA, HTTP(S)_PROXY, NO_PROXY, non-ASCII credentials failure paths (without logging secrets).
- [ ] Fault-injection tests for every transport: truncated SSE/NDJSON/JSON-RPC, duplicate terminal, unknown event types, out-of-order updates, slow consumer, dropped connection.
- [ ] Process-cleanup tests: MCP stdio child termination, openJiuwen Runner stop, orphan detection, Ctrl+C/SIGTERM/Windows interrupt behavior.
- [ ] Filesystem edge tests: long Windows paths, spaces/Unicode paths, read-only workspace, missing cwd, disk-full simulation, locked SQLite.
- [ ] Rate-limit/retry tests: 429 with Retry-After, 5xx transient, no retry after non-idempotent side effects, exhaustion behavior.
- [ ] Cross-version tests: Python 3.11/3.12/3.13; adapter SDK lower/upper supported versions; old checkpoint/event JSON fixtures.
- [ ] Benchmark and budget guard tests: live suite refuses to run without explicit spend cap/consent.
- [ ] Tests that every adapter stops/cleans up even if its SDK ignores cancellation or raises in `_abort`/`_close`.

---

## 18. Release milestones (suggested)

### Milestone 0.2 — Contract hardening + plugin kit (next)

- [ ] Finish A1 (timeouts/stop semantics), A2 decisions, B conformance kit + template + packaging test, C4 checkpoint resource/edge tests, C5 Runner lifecycle, C1 investigation/implementation if feasible.
- [ ] Add CI, license decision, README/docs sync.
- [ ] Exit criteria: every adapter can run reusable conformance checks; clean install wheel test; no known P0 correctness gaps.

### Milestone 0.3 — Claude harness adapter

- [ ] Complete Workstream D, including approvals, resume/fork, live tests, docs.
- [ ] Exit criteria: same contract suite passes for `mock`, `openjiuwen`, `claude`; live smoke documented.

### Milestone 0.4 — Codex harness adapter

- [ ] Complete Workstream E with app-server transport, approvals, dynamic tools, resume.
- [ ] Exit criteria: three real adapters + mock; CI matrix green.

### Milestone 0.5 — DeepSeek Harness adapter + generic ACP

- [ ] Complete Workstream F (capabilities honestly limited by SDK) and Workstream G1.
- [ ] Exit criteria: at least two real ACP agents pass basic live smoke; adapter capability matrix published.

### Milestone 0.7 — Service/runtime layer + observability

- [ ] Workstreams H/I essentials: daemon, JSON-RPC/HTTP, event replay, persistent session store, OTel, approval service, budgets.
- [ ] Exit criteria: remote client can run/resume/approve sessions across process restart; load/backpressure tests pass.

### Milestone 0.8 — Evaluation, interoperability, reliability, and compliance

- [ ] Workstreams K–O essentials: benchmark suite and quality baseline, handoff/import-export prototype, A2A/AG-UI decisions, fault-injection/soak tests, SLOs if hosted, legal/license review, security review, docs site/release policy.
- [ ] Exit criteria: reproducible benchmark report, third-party adapter conformance badge, documented security/privacy posture, no open P0 audit findings.

### Milestone 1.0 — Stable public release

- [ ] Freeze protocol v1/v0.x policy, plugin API stability, docs, security review, performance baselines, support matrix, license, release process.
- [ ] Exit criteria: independent third-party adapter built outside the repo passes conformance tests and is installable via entry point.

---

## 19. Forgotten-item audit and self-critique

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

- [ ] Which adapter is next: **Claude or Codex**? (Recommendation: Claude first for personal/enterprise coding usage; Codex second.)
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

---

## 20. Definition of done for any harness adapter

- [ ] Package under `harnesses/<name>/` with one primary class per module and meaningful file names.
- [ ] `adapter.py` exposes `HarnessInfo` + `create(config)`; no vendor imports at module import time.
- [ ] Config validation with clear `ConfigurationError`; secrets have `repr=False` and never enter events/checkpoints.
- [ ] `Harness` implementation subclasses `BaseHarness` (or implements and tests the full protocol).
- [ ] Capability card matches actual tested behavior; unsupported operations raise `UnsupportedCapabilityError`.
- [ ] Lifecycle: `NEW → IDLE → RUNNING → IDLE → STOPPED`; idempotent/concurrent stop; startup failure cleanup.
- [ ] Turns: normalized stream; exactly one terminal event; no adapter events after terminal; safe errors.
- [ ] Interactions: approval allow/deny/missing-handler/exception/cancel; fail closed.
- [ ] Steering/abort/model controls/checkpoints only if implemented and tested; otherwise absent from capabilities.
- [ ] Unit tests for config/logic without vendor SDK; deterministic integration tests; opt-in live tests.
- [ ] Contract suite passes; reusable conformance checks updated if needed.
- [ ] Adapter docs, README capability row, architecture table, changelog, and example updated.
- [ ] `ruff`, `mypy --strict`, full pytest suite, and clean-install smoke test pass.
- [ ] Child processes, temp homes, checkpoints, logs, MCP servers, and resources are cleaned up.
- [ ] Auth failures, rate limits/429, 5xx, timeouts, TLS/proxy/custom-CA behavior are mapped and tested; no retries after unsafe side effects.
- [ ] Fault-injection tests pass (truncated streams, malformed frames, duplicate/out-of-order events, dropped connection, crash/restart).
- [ ] Large outputs, binary data, Unicode/long paths, read-only workspaces, and Windows/Linux differences are covered or explicitly documented.
- [ ] Security checklist complete: untrusted inputs/checkpoints, redaction tests, child env allowlist, workspace trust, plugin trust, log hygiene.
- [ ] Live tests are opt-in, spend-capped, documented, and never required for the basic offline test suite.
- [ ] Benchmark/performance numbers captured for the adapter; no unbounded buffering or obvious leak in soak tests.
- [ ] Capability matrix/docs generated or verified against `HarnessInfo`; examples/docs code blocks tested.
