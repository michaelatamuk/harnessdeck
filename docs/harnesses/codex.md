# Codex harness adapter

The `codex` harness adapter wraps one `codex app-server --listen stdio://`
subprocess and one Codex thread per HarnessDeck harness cycle. It speaks the
Codex app-server JSON-RPC protocol directly over newline-delimited JSON on
stdio, so HarnessDeck core has no Python dependency on Codex or Node.

Deterministic tests run against a fake app-server subprocess that implements
the same JSONL JSON-RPC protocol. Live tests against a real authenticated Codex
CLI are opt-in.

## Requirements and versions

| Item | Value |
|---|---|
| Codex CLI | `codex` on `PATH`, or an explicit `codex_bin` path |
| Supported CLI line | pinned/tested against `codex-cli` **0.180.0** app-server protocol |
| Minimum enforced version | `0.180.0` (parsed from the initialize `userAgent`; older versions fail with `codex_version_unsupported`) |
| Protocol features | `initialize` sends `capabilities.experimentalApi = true` because dynamic tools (`thread/start.dynamicTools`) and some thread fields are gated behind it |
| Transports | stdio only (`--listen stdio://`) |
| Wire format | JSON-RPC 2.0 without the `jsonrpc` header on the wire; one JSON object per line; adapter accepts either form on input; 16 MiB line limit |

Install/manage the Codex CLI separately (for example with the official npm
package or a released binary). The adapter does not vendor Codex, does not
bundle a CLI, and needs no Python optional extra. `codex_bin` is resolved with
`PATH` lookup including Windows `.cmd` shims; a missing executable raises
`ConfigurationError`.

## Authentication

The adapter relies on native Codex authentication and implements no login flow:

- existing ChatGPT login / Codex credentials in the effective `CODEX_HOME`
  (default `~/.codex`); or
- provider API keys supplied through the parent environment, `config["env"]`,
  or a Codex config override; or
- host-managed external ChatGPT tokens through `config["chatgpt_auth_provider"]`:
  the adapter exchanges initial tokens with `account/login/start` (`type:
  chatgptAuthTokens`) after initialize and answers
  `account/chatgptAuthTokens/refresh` requests by calling the provider again.
  The sync/async callable receives keyword args `reason` and
  `previous_account_id` (`None` for initial login) and returns
  `accessToken`/`chatgptAccountId`/optional `chatgptPlanType` (snake_case keys
  accepted too). Without a provider, refresh requests fail with JSON-RPC error
  `-32601`.

Secrets are never written to checkpoints, events, or config `repr`. For an
isolated Codex state directory set `config["codex_home"]` (created if missing
and passed as `CODEX_HOME`, overriding any inherited value). An isolated home
may need its own Codex login/API key.

Failures are classified safely: untrusted/expired credentials become
`codex_auth_error` (`authentication`), rate limits become `codex_rate_limited`
or `codex_usage_limit`, and unknown provider failures become
`codex_provider_unavailable` (retryable). No credentials are echoed in error
messages.

## Capabilities

| Capability / host service | Status |
|---|---|
| `steer` | Yes - `turn/steer` with `expectedTurnId`; input is appended to the active turn |
| `graceful_abort` | Yes - `turn/interrupt`; reconciled to one `ABORTED` terminal event. If the server cannot interrupt or does not finish within a bounded grace period, the adapter tears down the process tree so the turn cannot hang |
| `force_abort` | Yes - kills the app-server process tree immediately; the next turn lazily restarts, re-handshakes, and resumes the same thread with `thread/resume` |
| `pause_resume` | No - not advertised (no native app-server pause) |
| `checkpoint` / `persistent_session` | Yes - Codex thread id via `thread/start`, `thread/resume`, `thread/fork`; checkpoint data stores selected model/effort, model provider, sandbox, approval policy, cwd, and fork parent |
| `delete_session` | Yes - `thread/delete` for persistent threads, then immediately starts a fresh thread so the active cycle keeps working; for `ephemeral` threads (which reject `thread/delete`) the adapter restarts the single-thread app-server process to drop in-memory state and starts a fresh thread |
| `host_tools` | Yes - portable `HostTool`s become Codex `dynamicTools` on `thread/start`; `item/tool/call` invokes the handler and returns `contentItems` |
| `mcp_tools` | Yes - portable stdio / Streamable HTTP `McpServerSpec`s plus config/context servers map into the thread `config.mcp_servers` table |
| `model_selection` / `model_discovery` | Yes - `model/list` pagination drives `list_models()`; `set_model(model=..., effort=...)` validates against the live catalog and applies overrides on `turn/start` (model + effort) |
| `structured_output` | Yes - `config["output_schema"]` is passed as `turn/start.outputSchema`; a JSON object final answer populates `TurnResult.structured_output` |
| `budgets` | No - not advertised (no budget fields in app-server protocol) |
| `hooks` | No adapter hook callbacks - not advertised; Codex `hook/*` notifications, if any, surface as `RawEvent` |
| Host `tool_approval` (optional) | Yes - `item/commandExecution/requestApproval`, `item/fileChange/requestApproval`, legacy `execCommandApproval`/`applyPatchApproval`, `item/permissions/requestApproval` (grants only the requested permissions when approved), URL-mode MCP elicitation confirmation, and `require_tool_approval` on dynamic `HostTool`s; fails closed without a handler; abort answers `cancel`/`abort` |
| Host `user_input` (optional) | Yes - `item/tool/requestUserInput` maps to `UserInputRequest`/`UserInputResponse`; answers may be keyed by question id or question text; missing handler fails the turn with `user_input_unavailable`; abort cancels the pending handler. Form-mode `mcpServer/elicitation/request` also maps to user input: schema properties become questions and host answers are coerced back to schema types (`string`, `number`, `integer`, `boolean`, `array`); unsupported modes or missing/invalid answers decline without failing the turn |

Unsupported operations fail loudly through the common contract. MCP
elicitation in URL mode asks the host `ApprovalHandler`; form modes ask
`UserInputHandler`; unsupported elicitation modes decline. External ChatGPT token
refresh uses `chatgpt_auth_provider` when configured; otherwise it returns a
JSON-RPC `-32601` error, as do all unknown server requests.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `codex_bin` | `codex` | Codex executable (PATH lookup including `.cmd` shims, or explicit path) |
| `codex_home` | none | Directory passed as `CODEX_HOME` (created if missing) for isolated Codex config/sessions |
| `cwd` | context workspace or `.` | Working directory for the app-server process and `thread/start.cwd`; must exist |
| `env` | none | Extra subprocess environment variables (redacted from `repr`); merged between parent env and `context.env` |
| `sandbox` | `read-only` | `read-only`, `workspace-write`, or `danger-full-access` (alias `full-access`) |
| `approval_policy` | `on-request` | `untrusted`, `on-request`, `never`, or `{"granular": {...}}` with required booleans `mcp_elicitations`, `rules`, `sandbox_approval` and optional `request_permissions`, `skill_approval` |
| `model` | none | Initial model id; sent on thread start/resume and overridden per turn |
| `model_provider` | none | Codex model provider id for `thread/*` and `model/list` |
| `effort` | none | Initial reasoning effort; sent as `turn/start.effort` and validated by `set_model` against advertised efforts |
| `thread_name` | none | Optional thread title applied with `thread/name/set` after start/resume/fork; visible through `thread_metadata()` |
| `thread_source` | none | Optional `threadSource` tag sent on `thread/start` and `thread/fork`; readable through `thread_metadata()` |
| `base_instructions` | none | Replaces Codex base instructions (`thread.baseInstructions`) |
| `developer_instructions` | none | Combined with `context.instructions` (config first, then host) into `thread.developerInstructions` |
| `config_overrides` | none | JSON object merged into `thread.config` (Codex config overrides); portable MCP servers are merged into `config.mcp_servers` |
| `mcp_servers` | `[]` | Portable `McpServerSpec` declarations merged with `context.mcp_servers`; duplicate names (case-insensitive) are rejected |
| `fork_session` | `false` | Resume a checkpoint with `thread/fork` into a new thread instead of `thread/resume`; requires a checkpoint with a native thread id |
| `ephemeral` | `false` | Pass `ephemeral: true` to `thread/start`/`thread/fork`; Codex does not persist ephemeral threads. `delete_session()` restarts the app-server process to drop them; resume after process loss is impossible (see limitations) |
| `require_tool_approval` | `false` | When true, dynamic `HostTool` calls go through the host `ApprovalHandler`; denied calls emit a `FAILED` tool event with `approval denied: <reason>` |
| `output_schema` | none | JSON Schema passed as `turn/start.outputSchema`; JSON-object final answers become `TurnResult.structured_output` |
| `chatgpt_auth_provider` | none | Optional sync/async callable supplying external ChatGPT tokens (`reason`, `previous_account_id`) for initial login and refresh; hidden from `repr` |
| `request_timeout_s` | `30.0` | Timeout for JSON-RPC requests and startup/steer waits |
| `close_timeout_s` | `5.0` | Graceful stdin-close wait before killing the process tree |
| `event_buffer_capacity` | `1024` | Shared `BaseHarness` event buffer capacity |

Unknown keys and malformed values raise `ConfigurationError` before any
subprocess starts.

### Portable MCP server mapping

`McpServerSpec` entries from config and `HarnessContext.mcp_servers` map to
Codex `config.mcp_servers.<name>` entries in `thread/start`, `thread/resume`,
and `thread/fork` params:

- stdio: `command`, `args`, optional `env`, optional `cwd`
- Streamable HTTP: `url`, optional `http_headers` from portable `headers`
- `timeout_s` maps to both `startup_timeout_sec` and `tool_timeout_sec`

### Turn input and attachments

`HarnessInput.content` is converted to Codex `turn/start.input` items:

- a string becomes one `{"type": "text", "text": ...}` item;
- a mapping with `type` in `text`, `image`, `localImage`, `local_image`,
  `localAudio`, `local_audio`, `audio`, `skill`, or `mention` is normalized as
  one Codex input item (snake_case `local_image` and `file_id` are accepted);
- a mapping `{"text": "...", "images": [...]}` (or `attachments`) builds a text
  item plus attachments; attachments can be paths (resolved against `cwd`),
  `{"url": ...}`, `{"file_id"/"fileId": ...}`, `{"path": ...}`, or input-item
  mappings;
- a sequence of strings and item mappings becomes multiple input items;
- other JSON content falls back to a compact JSON text item.

Invalid item shapes fail the turn with `codex_invalid_input` instead of being
silently dropped.

## Protocol mapping

### Threads and sessions

- New cycle: `thread/start` with `cwd`, `approvalPolicy`, `sandbox`, optional
  `model`, `modelProvider`, `baseInstructions`, `developerInstructions`,
  `config`, `ephemeral`, and `dynamicTools` (built from `context.tools`).
- Resume (`resume_policy=require` or `if_available` with a checkpoint): validates
  checkpoint ownership through `BaseHarness`, then calls `thread/resume` with
  the checkpoint thread id. Dynamic tools are persisted by Codex in thread
  rollout metadata and restored by the server; they are intentionally not
  supplied on resume/fork params (the protocol rejects/ignores them there).
- If the checkpoint thread is missing: `require` raises `CheckpointError`;
  `if_available` falls back to a fresh `thread/start`; a mismatched
  `model_provider` raises `ConfigurationError` (use the saved provider or
  `fork_session=True`).
- Fork: `fork_session=True` resumes a checkpoint via `thread/fork`; the new
  thread id becomes the native session id, checkpoint data records
  `forked_from`, and Codex copies rollout metadata including dynamic tools.
- Checkpoints store only safe metadata: selected `model`, `effort`,
  `model_provider`, `sandbox`, `approval_policy`, `cwd`, and `forked_from`. On
  resume, a checkpoint model/effort is restored only when config leaves it
  unset; explicit config wins.
- Delete: `thread/delete` removes the persisted thread; stale checkpoints then
  fail resume validation. A fresh thread is started immediately for the active
  cycle and model/effort reset to config defaults.
- Thread metadata: the portable `ThreadMetadata` model (`Harness.thread_metadata()`
  / `RuntimeSession.thread_metadata()`) is populated from `thread/start`,
  `thread/resume`, `thread/fork`, `thread/name/updated`, and refreshed through
  `thread/read` (`includeTurns: false`). It exposes native id, title/name,
  source, `threadSource`, preview, cwd, model, model provider, fork parent, and
  selected raw fields (`gitInfo`, `environments`, `historyMode`) in `extra`.
  Config `thread_name` applies a title with `thread/name/set`. Adapters without
  a native metadata surface return `None`; the model still reflects Codex
  workspace isolation via `cwd` and checkpoint metadata.

### Turns and notifications

| Codex notification | HarnessDeck effect |
|---|---|
| `turn/started` / `thread/started` / `thread/status/changed` / `serverRequest/resolved` | ignored (internal lifecycle) |
| `item/agentMessage/delta` | answer `OutputEvent` DELTA (`output_id="answer"`) |
| `item/completed` `agentMessage` | records the authoritative message (prefers `phase="final_answer"`); if no deltas arrived, emits a fallback answer delta |
| `item/reasoning/summaryTextDelta`, `item/reasoning/textDelta` | reasoning `OutputEvent` DELTA (`output_id="reasoning"`) |
| `item/completed` `reasoning` | fallback reasoning delta when no streamed reasoning arrived |
| `item/started` / `item/completed` `commandExecution`, `fileChange`, `mcpToolCall`, `dynamicToolCall`, `webSearch` | normalized `ToolEvent` STARTED/COMPLETED/FAILED with arguments/results/errors; duplicate call ids are ignored |
| `item/*` for `plan`, subagents/collab calls, and unknown item types | `RawEvent(harness="codex", name="item.<type>.<phase>")` with a small summary |
| `thread/tokenUsage/updated` | usage mapped from cumulative `total` delta since turn start (turn baseline), falling back to the `last` call breakdown; emitted as `UsageEvent` |
| `error` | recorded as a last-error fallback for failed turns; retrying errors do not fail the turn by themselves |
| `turn/completed` | terminal status: `completed` → `FINISHED`; `interrupted` → `ABORTED`; `failed` → `FAILED` with classified `TurnError` |
| `model/rerouted` | updates turn metadata `model` to the rerouted model, records `rerouted_from`, emits a `RawEvent` |
| any other notification | `RawEvent(harness="codex", name=method with dots)` with JSON-safe params |

`TurnResult` metadata includes `harness`, `model`, `effort` (when selected),
`thread_id`, `turn_id`, `codex_version`, and `rerouted_from` when applicable.
Codex app-server does not report per-turn USD cost, so `Usage.cost_micros` is
zero and `currency` is `None`.

### Error classification

| Condition / `codexErrorInfo` | `TurnError.code` | Category | Retryable |
|---|---|---|---|
| thread missing (`threadNotFound` / "thread not found" / "no rollout found") | `codex_thread_unavailable` | `checkpoint` | no |
| `unauthorized`, HTTP 401/403, auth wording | `codex_auth_error` | `authentication` | no |
| `rateLimitExceeded`, HTTP 429, rate-limit wording | `codex_rate_limited` | `rate_limit` | yes |
| `usageLimitExceeded`, spend limits, `sessionBudgetExceeded`, `tooManyDenials` | `codex_usage_limit` | `rate_limit` | no |
| `contextWindowExceeded` | `codex_context_window_exceeded` | `provider` | no |
| `modelNotFound` | `codex_model_unavailable` | `provider` | no |
| `sandboxError` | `codex_sandbox_error` | `harness` | no |
| `serverOverloaded`, `internalServerError`, HTTP 5xx, JSON-RPC -32603 | `codex_provider_unavailable` | `provider` | yes |
| request timeout / JSON-RPC -32001 | `codex_timeout` | `harness` | yes |
| unsupported server request / -32601 | `codex_unsupported` | `protocol` | no |
| unexpected/missing turn status or thread id | `codex_protocol_error` | `protocol` | no |
| unknown provider "not configured" error | `codex_model_provider_unavailable` | `configuration` | no |
| anything else | `codex_error` | `harness` | no |

Codes retain safe `codexErrorInfo` / `additionalDetails` in `TurnError.details`.
Error text is bounded and redacts common key/token patterns; stderr is kept
only as a bounded tail used for exit diagnostics.

## Examples

The generic examples work with `--harness codex` once a Codex CLI is installed
and authenticated. Set `CODEX_MODEL` / `CODEX_BIN` only when you want to
override the account default or binary:

```powershell
python examples/basics/quickstart.py --harness codex
python examples/basics/host_tools.py --harness codex
python examples/basics/model_control.py --harness codex
python examples/basics/checkpoint_resume.py --harness codex
python examples/interactions/approvals.py --harness codex
python examples/interactions/turn_control.py --harness codex  # steer + graceful/force abort; pause skipped
python examples/mcp/mcp_tools.py --harness codex
```

`interactions/user_input.py` is not wired for the generic example: Codex host
user input is driven by Codex's own `request_user_input` tool (typically plan
mode), not by a portable `record_color` tool. The adapter still supports the
server request and the conformance suite covers it with the fake app-server.

The adapter-owned `example_profile.py` maps the generic scenarios to Codex
config (`developer_instructions`, `require_tool_approval`, portable MCP specs)
and accepts `CODEX_MODEL` / `CODEX_BIN`.

## Limitations

- No pause/resume, budgets, or adapter hook callbacks; these operations raise
  `UnsupportedCapabilityError` rather than being approximated.
- Ephemeral threads cannot be resumed after process loss (Codex persists
  nothing), so a `require` resume fails with `CheckpointError` and a reconnect
  under another policy falls back to a fresh thread. `delete_session()` works by
  restarting the app-server process (single-thread process) because
  `thread/delete` rejects ephemeral roots.
- A model/provider mismatch on resume is rejected with `ConfigurationError`
  instead of silently switching providers; use the saved provider or
  `fork_session=True`.
- `model/list` results are cached for the lifetime of the harness cycle;
  changing provider or account mid-cycle requires a new cycle.
- Cost is unavailable from app-server, so usage events carry tokens only.
- **Live model access is opt-in** and is not part of the offline suite; it
  requires native Codex auth (see [live-validation.md](../live-validation.md)).
  Real-CLI initialize/handshake, `thread/start`, `model/list`,
  `thread/resume`/`delete`, and `turn/start` error classification were
  exercised against Codex CLI 0.180.0 on Windows without auth; live model turns
  passed on macOS arm64 (see Testing).

## Testing

- Unit tests: `tests/unit/codex/` cover metadata, config defaults/validation and
  secret redaction, protocol parameter builders, MCP/dynamic-tool conversion,
  turn input attachments, answer mapping, error classification, usage mapping,
  versions, and launcher env precedence.
- Fake app-server: `tests/integration/fixtures/codex_fake/` is a deterministic
  JSONL JSON-RPC subprocess with a persistent state file. It implements
  `initialize`/`initialized`, `thread/start|resume|fork|read|delete`,
  `turn/start|steer|interrupt`, `model/list` pagination and provider errors,
  server requests (`item/tool/call`, `item/tool/requestUserInput`, command/file
  approvals, permissions approval, MCP URL/form elicitation), `thread/read` and
  `thread/name/set`, scripted turns (text, reasoning, plan items, structured
  JSON, large unicode lines, failures, slow/steer, crash), and cumulative token
  usage.
- Conformance: all 28 packaged `ALL_CHECKS` run against
  `tests/integration/codex/conformance_profile.py`.
- Integration tests: `tests/integration/codex/` cover thread params/env/tools,
  thread metadata and title/source settings, streaming metadata, failures,
  pagination/model selection, command/file approvals
  allow/deny/fail-closed/abort, permissions approval, MCP form/URL elicitation,
  user input ids/metadata, immediate and delayed force abort, crash recovery and
  thread-loss fallback, checkpoint model/effort restore, dynamic tools across
  resume/fork, provider mismatch, ephemeral process-restart delete, external
  ChatGPT token login/refresh provider handling, secret-free checkpoints, and
  version/missing-binary errors.
- Live tests (opt-in): `test_codex_live.py` (plain turn, checkpoint
  resume/delete, model discovery/selection) and `test_codex_live_controls.py`
  (host tool approval allow/deny, graceful + force abort recovery) run only when
  `HARNESSDECK_CODEX_LIVE=1`. Optional live env vars:
  `HARNESSDECK_CODEX_BIN`, `HARNESSDECK_CODEX_LIVE_HOME`,
  `HARNESSDECK_CODEX_LIVE_MODEL`.

**Live validation passed (2026-12-26):** all 6 Codex live tests passed on macOS
arm64 (Python 3.12.2, Codex CLI 0.180.0) using a native Codex ChatGPT login
through `scripts/live_validate.py --harness all`.
