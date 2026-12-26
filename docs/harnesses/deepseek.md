# DeepSeek Harness adapter

The `deepseek` harness adapter wraps one DeepSeek Harness (DSH) runtime
subprocess and one native DSH session per HarnessDeck harness cycle. It uses the
official `deepseek-harness-sdk` Python package lazily; the SDK launches the
bundled DSH runtime (`deepseek-harness-runtime-bin`) and speaks the DSH JSON-RPC
protocol over stdio. HarnessDeck never imports or vendors vendor code into
`src` and does not reimplement the DSH runtime.

Deterministic tests run against a fake DSH JSON-RPC runtime subprocess that
implements the same wire protocol. Live tests against a real DeepSeek endpoint
are opt-in.

> **Developer preview:** DSH and `deepseek-harness-sdk` are a pinned preview
> (`0.3.0rc2`). The adapter checks the installed SDK version at load time and
> fails with `ConfigurationError` instead of guessing when the version differs.

## Requirements and versions

| Item | Value |
|---|---|
| Python SDK | `deepseek-harness-sdk==0.3.0rc2` (optional extra `.[deepseek]`) |
| Runtime binary | `deepseek-harness-runtime-bin==0.3.0rc2` (installed by the SDK); Windows x64 wheel exercised, SDK also supports Linux x64/arm64 and macOS 14+ arm64 |
| Python version | SDK requires Python >= 3.10 (HarnessDeck requires >= 3.11) |
| DSH home | explicit `dsh_home` or non-empty `DSH_HOME`; the adapter and SDK never use `~/.dsh` implicitly |
| Profiles | `sdk` (default), `sdk-minimal`, or a custom profile shipped in the DSH home |
| Optional binary | `dsh_bin` to use a specific `dsh` executable instead of the bundled runtime |

Install the optional extra:

```powershell
python -m pip install -e ".[deepseek]"
```

The adapter is isolated behind `harnesses/deepseek/support/sdk.py`: it verifies
the package version, imports only the public SDK symbols plus the SDK error
classes, and caches the mapping. Missing or mismatched installations raise
`ConfigurationError` before any process starts.

## Authentication

The adapter relies on native DeepSeek/DSH credentials and implements no login
flow:

- `DEEPSEEK_API_KEY` and optional `DEEPSEEK_BASE_URL` inherited from the parent
  environment;
- explicit `config["api_key"]` / `config["base_url"]` (mapped by the SDK to
  `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL` in the runtime subprocess), or values
  in `config["env"]`;
- any credential/profile state configured in the selected `dsh_home`.

The built-in `deepseek-official` provider speaks the DeepSeek **Messages API**.
When `DEEPSEEK_BASE_URL` / `config["base_url"]` is unset, the runtime uses the
official endpoint and the default model alias (`deepseek-v4-flash`, accepted by
the official endpoint alongside the current catalog ids `deepseek-flash` and
`deepseek-v4-pro`). When overriding the official provider's base URL, point it
at the Messages API base (`https://api.deepseek.com/anthropic`), **not** the
OpenAI-compatible root (`https://api.deepseek.com` or `/v1`), which returns
HTTP 404 for DSH Messages requests.

Secrets are never written to checkpoints, events, logs, or config `repr`
(`api_key` and `env` are `repr=False`). Checkpoint data never includes `env`,
`api_key`, `base_url`, or patch contents.

Failures are classified safely:

| Condition | `TurnError.code` | Category | Retryable |
|---|---|---|---|
| session missing on resume (`session not found`, `missing, unreadable, incompatible, or occupied`, ...) | `deepseek_session_unavailable` | `checkpoint` | no |
| 401/403, `unauthorized`, `invalid api key`, `authentication` | `deepseek_auth_error` | `authentication` | no |
| 429, `rate limit`, `too many requests` | `deepseek_rate_limited` | `rate_limit` | yes |
| 5xx, `provider failure`, `overloaded`, `unavailable`, `server error` | `deepseek_provider_unavailable` | `provider` | yes |
| timeout | `deepseek_timeout` | `harness` | yes |
| `turn/end` reason `max-tokens` | `deepseek_max_tokens` | `harness` | no |
| `turn/end` reason `blocked` | `deepseek_blocked` | `harness` | no |
| SDK protocol error / transport closed | `deepseek_protocol_error` / `deepseek_transport_error` | `protocol` / `harness` | no |
| anything else | `deepseek_error` | `harness` | no |

Error text is bounded and redacts common key/token patterns. JSON-RPC error
codes and JSON-safe error data are retained in `TurnError.details`.

## Capabilities

| Capability / host service | Status |
|---|---|
| `checkpoint` / `persistent_session` | Yes - native DSH session id persisted under the DSH home/profile; checkpoint data records `dsh_home`, `profile`, route (`provider`, `model`, optional `reasoning_effort`, `max_tokens`), and `cwd` |
| `mcp_tools` | Yes - portable `McpServerSpec`s from config and context generate a per-cycle DSH patch targeting the `mcp-manager` row; temporary file removed on close |
| `steer` | No - the DSH SDK/wire protocol has no mid-turn steer API; `send(..., mode=STEER)` raises `UnsupportedCapabilityError` |
| `graceful_abort` / `force_abort` | No - there is no prompt-cancel or per-session close method. `stop()` cancels the HarnessDeck turn and shuts down the runtime process; that is process teardown, not a graceful abort, so abort capabilities are not advertised and `abort()` raises `UnsupportedCapabilityError` |
| `pause_resume` | No - not advertised |
| `delete_session` | No - no protocol or SDK API to delete a persisted DSH session |
| `host_tools` | No - DSH HostTools have no dynamic registration API. Passing `context.tools` raises `ConfigurationError`; configure native DSH tools through the DSH profile/patches or portable MCP servers |
| `model_selection` / `model_discovery` | No - provider/model/effort/max tokens are startup route configuration for the runtime; there is no per-turn model-selection or discovery API |
| `structured_output` | No - not advertised |
| `budgets` | No - not advertised |
| `hooks` | No adapter hook callbacks - not advertised |
| Host `tool_approval` (optional) | Yes - `approval/request` server requests map to `ApprovalHandler`; `allowed-once` is the only grant; missing/failing/cancelled handlers fail closed with `rejected`; applies to native DSH tools configured in the profile/patches (portable HostTools are unsupported) |
| Host `user_input` (optional) | Yes - SDK `on_user_question` / `user-question/ask` maps to `UserInputHandler`; answers are matched by question id, question text, or first free-text fallback; missing handler fails the turn with `user_input_unavailable`; handler exception fails with `user_input_handler_failed`; cancellation answers `{"cancelled": true}` |

Unsupported contract operations fail loudly with `UnsupportedCapabilityError`
through `BaseHarness`. `stop()` during an active turn still terminates the
turn as `ABORTED` (supervisor cancellation plus runtime shutdown), drops queued
follow-ups, and closes the event stream.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `dsh_home` | none | Explicit DSH home directory (created if missing). Required unless a non-empty `DSH_HOME` is supplied through `config["env"]`, `context.env`, or the parent environment. Never defaults to `~/.dsh` |
| `cwd` | context workspace or `.` | Session working directory passed to initialize and used for relative image attachments; must exist |
| `runtime_cwd` | `cwd` | Working directory for the DSH runtime subprocess |
| `dsh_bin` | none | Optional explicit `dsh` executable; omitted uses the SDK's bundled runtime |
| `profile` | `sdk` | DSH profile name passed to the runtime (`sdk`, `sdk-minimal`, or a profile present in the home) |
| `patches` | `()` | Ordered DSH patch file paths passed as `--patch`; a generated MCP patch is appended last |
| `env` | none | Extra runtime environment variables (redacted from `repr`); merged with `context.env` (context wins) |
| `provider` | `deepseek-official` | Startup route provider (checkpoint fills it when config leaves it unset) |
| `model` | `deepseek-v4-flash` | Startup route model (checkpoint fills it when config leaves it unset) |
| `reasoning_effort` | none | Optional adapter-owned effort identifier passed on initialize |
| `max_tokens` | none | Optional positive per-response output cap passed on initialize |
| `base_url` | none | Optional DSH Messages-API base URL passed to the runtime as `DEEPSEEK_BASE_URL` (official endpoint: `https://api.deepseek.com/anthropic`; omitted uses the runtime default) |
| `api_key` | none | Optional API key passed to the runtime as `DEEPSEEK_API_KEY`; hidden from `repr` |
| `approval_requests` | `true` | Advertise `approvalRequests: true` and answer `approval/request` server requests through the host `ApprovalHandler` |
| `user_questions` | `true` | Register the SDK `on_user_question` handler and advertise `capabilities.userQuestions` |
| `mcp_servers` | `[]` | Portable `McpServerSpec` declarations merged with `context.mcp_servers`; duplicate names (case-insensitive) are rejected |
| `initialize_timeout_s` | `30.0` | Timeout for the SDK `initialize` handshake |
| `request_timeout_s` | none | Optional timeout for SDK JSON-RPC requests (none lets the SDK wait indefinitely) |
| `shutdown_timeout_s` | `1.0` | Graceful `shutdown`/process-close timeout |
| `event_buffer_capacity` | `1024` | Shared `BaseHarness` event buffer capacity |

Unknown keys and malformed values raise `ConfigurationError` before any
subprocess starts. `provider`, `model`, `reasoning_effort`, `max_tokens` are
resolved with config precedence over checkpoint data, then defaults; explicit
config values win on resume.

### Portable MCP server mapping

Portable `McpServerSpec`s from `config["mcp_servers"]` and
`HarnessContext.mcp_servers` are converted into one temporary JSON patch file
passed as `--patch`:

```json
[
  {
    "id": "mcp-manager",
    "config": {
      "servers": {
        "local": {
          "transport": "stdio",
          "command": "python",
          "args": ["server.py"],
          "env": {"K": "V"},
          "cwd": "/workspace",
          "startupTimeoutMs": 2500,
          "toolCallTimeoutMs": 2500
        },
        "remote": {
          "transport": "streamable-http",
          "url": "https://example.test/mcp",
          "headers": {"X-Test": "yes"}
        }
      }
    }
  }
]
```

- The patch replaces the complete `mcp-manager.config.servers` map, so it
  includes every portable MCP server declared for the cycle (config + context).
- Server names must match `[A-Za-z0-9_-]{1,32}`.
- `timeout_s` maps to both `startupTimeoutMs` and `toolCallTimeoutMs` (minimum
  1 ms).
- The generated patch is appended after user `patches` and deleted when the
  harness closes, so no global/DSH-home configuration is modified.
- `profile="sdk-minimal"` does not include an `mcp-manager` row; combining it
  with portable MCP servers raises `ConfigurationError`. Use `profile="sdk"`
  or supply MCP servers through a profile patch.
- If no portable MCP servers are declared, no patch is generated.

### Turn input and attachments

`HarnessInput.content` is converted into DSH `contentBlocks` for
`session/query`:

- a string becomes one `{"type": "text", "text": ...}` block;
- a sequence of strings and block mappings becomes ordered blocks;
- a mapping with `type` in `text`, `image`, `local_image`/`localImage` is
  normalized as one block;
- a mapping `{"text": "...", "images": [...]}` (or `attachments`) builds a text
  block plus attachments; attachments can be paths (relative paths resolve
  against `cwd`), `{"type": "image", "data": ..., "mimeType": ...}` encoded
  blocks, or mappings with `data` + `mimeType`/`mime_type`;
- local images must be PNG, JPEG, WebP, or GIF and are read and base64-encoded
  as `{"type": "image", "data": ..., "mimeType": ...}`;
- other JSON content falls back to a compact JSON text block;
- `context.instructions`, when non-empty, is prepended as the first text block.

Invalid blocks, empty sequences, unsupported image types, unreadable files, or
unsupported MIME types fail the turn with `deepseek_invalid_input` instead of
being silently dropped.

## Protocol mapping

### Sessions and checkpoints

- The adapter wraps `DeepSeekHarness` / `DeepSeekHarnessConfig`. The SDK starts
  the runtime lazily and initializes it with `cwd`, `provider`, `model`,
  optional `reasoningEffort` / `maxTokens`, `approvalRequests`, and
  `capabilities.userQuestions` (when a user-question handler is registered).
- A new cycle generates a `session-<uuid>` id; the native session is created by
  the first `session/query`. `session_id` becomes `native_session_id`.
- Resuming a checkpoint calls `session/resume` with the saved session id after
  initialize. The checkpoint is only valid with the same `dsh_home` and
  `profile`; a mismatch raises `ConfigurationError` before starting the runtime.
- `resume_policy=require` with a missing native session raises `CheckpointError`;
  `if_available` starts a fresh session; `new` ignores the checkpoint and
  starts fresh.
- DSH persists its session log under the DSH home; resume therefore requires
  the same home/profile/session id. The adapter never stores a copy of session
  history.
- Checkpoint data (never secrets): `dsh_home`, `profile`, `provider`, `model`,
  optional `reasoning_effort`, optional `max_tokens`, and `cwd`.

### Notifications and events

The SDK delivers session-tree notifications in wire order; the adapter maps
them on the event loop while the blocking `Session.run` executes in a worker
thread.

| DSH notification / session event | HarnessDeck effect |
|---|---|
| `session.event` `agent/inbox/spliced`, `user/message`, `system/message`, `developer/message`, `step/start`, `step/end`, `request/header`, `request/context`, `session/end-seed` | ignored (internal lifecycle) |
| `assistant/message` | answer/reasoning `OutputEvent` DELTA from `stream` (`text-chunks`, `reasoning-chunks`, or raw `chunk` with `text-delta` / `reasoning-delta`); when no text chunks exist, text blocks become deltas; records the message text and `source.provider` / `source.model`; `usage` is accumulated |
| `tool/call` | `ToolEvent` STARTED with JSON-decoded arguments (non-object JSON becomes `{"value": ...}`) |
| `tool/result` | `ToolEvent` COMPLETED with JSON-decoded content text when possible (otherwise the text), or FAILED when `message.isError` / `error` is present; a synthetic STARTED is emitted first if needed; duplicate completions are ignored |
| `turn/start` | records the turn number in result metadata |
| `turn/end` | terminal reason: `completed` -> `FINISHED`; `error` -> `FAILED` with classified `TurnError`; `aborted`/`interrupted` -> `ABORTED`; `blocked` -> `deepseek_blocked`; `max-tokens` -> `deepseek_max_tokens` |
| `session.status` | ignored (whole-agent `running`/`idle` lifecycle) |
| `session.query.completed` / `user-question.cancelled` | ignored |
| `subagent.started` / `subagent.finished` | `RawEvent(harness="deepseek", name="subagent.started" | "subagent.finished")` with JSON-safe payload |
| `session.event` for a descendant session id | `RawEvent(harness="deepseek", name="subagent.event")` with `session_id`, `event_type`, `seq`, `data` |
| any other root session event type | `RawEvent(harness="deepseek", name="deepseek.<event type>")` with JSON-safe data |
| any other notification method | `RawEvent(harness="deepseek", name="deepseek.<method>")` |

`TurnResult` metadata includes `harness`, `provider`, `model`, optional
`effort`, `session_id`, `sdk_version` (for example `0.3.0rc2`),
`turn_number`, and `finish_reason`. Usage is summed from
`assistant/message.usage` (`inputTokens` including cache read/write tokens,
`outputTokens`, `totalTokens`); `Usage.cost_micros` stays zero because DSH
reports tokens, not USD cost.

Finalization emits a `FINAL` answer `OutputEvent` for completed turns with
text, after the streamed deltas and a `UsageEvent` when usage is non-zero. If
no deltas arrived, the final assistant text is emitted once as a delta before
the `FINAL` event.

### Approvals (`approval/request`)

When `approval_requests=true` (default) the adapter starts a single worker
thread that drains `HarnessClient.next_request()` for the life of the runtime:

- `approval/request` parameters `{sessionId, toolName, callId?, reason?}` become
  `ApprovalHandler.request_approval(tool_call_id=callId or generated id,
  tool_name, arguments={"session_id": ..., optionally "reason": ...},
  reason=...)`.
- An approved response (`ApprovalResponse.approved=true`) answers
  `{"outcome": "allowed-once"}`; anything else answers `{"outcome": "rejected"}`.
  `allowed-once` is the only grant the protocol accepts.
- Missing handler, handler exception, or aborted turn fails closed with
  `rejected`.
- Unknown server requests receive JSON-RPC error `-32601`.
- `approval_requests=false` omits the initialize opt-in; the runtime keeps its
  own composed approval answerers and no server requests reach the host.

Because portable HostTools are not supported, approvals apply to native DSH
tools configured by the DSH profile/patches, not to HarnessDeck `HostTool`s.

### Native user questions (`on_user_question`)

When `user_questions=true` (default) the adapter passes an `on_user_question`
callback to the SDK and advertises `capabilities.userQuestions: true`. The SDK
runs this callback on a dedicated question thread:

- `user-question/ask` `{requestId, sessionId, questions}` is converted to a
  `UserInputRequest` whose `prompt` is the first question text, `questions` is
  the full question list (ids, options, detail, multiSelect preserved), and
  `metadata` carries `request_id`, `session_id`, and `source="deepseek"`.
- Host answers are matched by question id, then question text; for a single
  question, `UserInputResponse.text` is used as a fallback. A value equal to an
  option label becomes `selected: [label]`; anything else becomes
  `custom: "<text>"`. `multiSelect` splits comma-separated values into matching
  labels plus optional custom text.
- The wire answer is `{"answers": [{"id", "selected", "custom"?}, ...]}` or
  `{"cancelled": true}`. Cancellation or handler failure answers cancelled.
- No `UserInputHandler` is configured in the context: the host call raises
  `HarnessTurnError(code="user_input_unavailable")`, which is recorded as the
  turn's fatal error; the runtime receives `{"cancelled": true}` and the turn
  fails with `user_input_unavailable`.
- Handler exception fails the turn with `user_input_handler_failed` without
  leaking the exception text.
- `user_questions=false` registers no callback, omits `capabilities`, and the
  runtime falls back to its own answerers (`NO_PROVIDER` when none exist).

### Runtime lifecycle and shutdown

Each HarnessDeck harness cycle owns one SDK runtime subprocess. `start()` runs
the synchronous SDK handshake in a worker thread, starts the approval thread,
and prepares the session; `stop()` cancels the active turn when needed, calls
`DeepSeekHarness.close()` in a worker thread (SDK sends `shutdown`, closes
stdin, and bounds process termination with `shutdown_timeout_s`), stops the
approval thread, and removes the temporary MCP patch directory.

If the runtime fails during `initialize` (unsupported model/effort, missing
provider, missing binary), the error is classified into a `HarnessTurnError`
and the partially started runtime is closed before the failure is returned.

## Examples

The generic examples work with `--harness deepseek` after installing the
optional extra and setting an explicit `DSH_HOME` plus DeepSeek credentials:

```powershell
python -m pip install -e ".[deepseek]"
$env:DSH_HOME = "C:\work\dsh-home"
$env:DEEPSEEK_API_KEY = "sk-..."
# optional: $env:DEEPSEEK_BASE_URL, $env:DEEPSEEK_MODEL, $env:DEEPSEEK_PROVIDER,
#           $env:DEEPSEEK_REASONING_EFFORT, $env:DSH_BIN

python examples/basics/quickstart.py --harness deepseek
python examples/basics/checkpoint_resume.py --harness deepseek
python examples/interactions/turn_control.py --harness deepseek  # all sections skipped (no steer/abort/pause)
python examples/mcp/mcp_tools.py --harness deepseek
```

`checkpoint_resume.py` uses a temporary `dsh_home` created by the adapter's
`example_profile.py`; other examples require `DSH_HOME` to be set explicitly.

The adapter-owned `example_profile.py` reads `DEEPSEEK_PROVIDER`,
`DEEPSEEK_MODEL`, `DEEPSEEK_REASONING_EFFORT`, and `DSH_BIN` from the
environment. The following generic examples are intentionally not wired:

- `host_tools.py`: `deepseek` does not support portable `HostTool`s (use the MCP
  example or configure native DSH tools in a profile patch);
- `model_control.py`: model/provider/effort are startup-only; there is no
  runtime discovery or selection API;
- `approvals.py` / `user_input.py`: the generic examples drive portable tools
  (`deploy`, `record_color`). DSH approvals and user questions are raised by
  native DSH tools configured in the profile, not by portable `HostTool`s. The
  host services themselves work and are covered by the fake-runtime tests.

## Limitations

- No steer, graceful/force abort, pause/resume, or session delete; these raise
  `UnsupportedCapabilityError`. Closing the runtime process cannot cancel one
  turn while continuing the session, and is therefore not exposed as abort.
- No portable `HostTool`s; `context.tools` raises `ConfigurationError`.
- No per-turn model/provider/effort changes, model discovery, structured
  output, budgets, or hook callbacks.
- Portable MCP configuration requires a profile that includes the
  `mcp-manager` row (the default `sdk` profile does); `sdk-minimal` rejects
  portable MCP servers.
- Checkpoints are only resumable while the same `dsh_home`, `profile`, and DSH
  session storage are available; deleting or changing the home invalidates
  saved checkpoints.
- Native DSH slash commands, plan review, and permission commands are not
  routed by this adapter; `Session.run` input is sent as ordinary content
  blocks.
- The pinned SDK/runtime version is `0.3.0rc2`; upgrading requires updating the
  compatibility shim and re-running the fake-runtime and conformance suites.
- Live model turns are opt-in and require valid DeepSeek credentials
  (`DEEPSEEK_API_KEY`); automated offline tests run against the fake DSH
  JSON-RPC runtime. The opt-in live suite passed on 2026-12-26 against the
  official DeepSeek endpoint (plain turn + checkpoint resume; model
  `deepseek-flash`, with the default `deepseek-v4-flash` alias also resolving).

## Tests

- `tests/unit/deepseek/` - config validation, prompt/MCP/route helpers, session
  planning and checkpoint identity, redaction/error classification, SDK loader,
  and user-question answer mapping without importing the SDK (except the loader
  happy-path test).
- `tests/integration/fixtures/deepseek_fake/` - deterministic fake DSH JSON-RPC
  runtime subprocess (ndjson JSON-RPC 2.0): `initialize`, `session/query`,
  `session/prompt`, `session/resume`, `session/wait`, working-directory get/set,
  `shutdown`, `approval/request` and `user-question/ask` server requests,
  `session.event` / `session.status` / `subagent.*` notifications, persisted
  sessions, request/response/launch logs, and scripted plain/reasoning/tool/
  failure/approval/question/subagent/slow turns.
- `tests/integration/deepseek/conftest.py` patches only the adapter's SDK loader
  and injects the SDK's private `_launch_args` so the real `DeepSeekHarness`
  client, `HarnessClient` JSON-RPC transport, and `Session.run` run unchanged
  against the fake runtime.
- `tests/integration/deepseek/test_deepseek_conformance.py` runs all 28
  packaged conformance checks against the DeepSeek profile.
- `test_deepseek_features.py`, `test_deepseek_sessions.py`,
  `test_deepseek_interactions.py`, and `test_deepseek_process.py` cover
  initialize/launch parameters, metadata, reasoning, tools, raw/subagent
  events, error classification, MCP patches and cleanup, host-tool rejection,
  checkpoint resume/route precedence/policy fallbacks, home isolation,
  approvals, user questions, toggles, stop behavior, and unsupported
  operations.
- `test_deepseek_live.py` is opt-in: set `HARNESSDECK_DEEPSEEK_LIVE=1` and
  provide `DEEPSEEK_API_KEY` (or `HARNESSDECK_DEEPSEEK_LIVE_DSH_HOME`).
  Optional env: `HARNESSDECK_DEEPSEEK_LIVE_MODEL`,
  `HARNESSDECK_DEEPSEEK_LIVE_PROVIDER`, `HARNESSDECK_DEEPSEEK_LIVE_EFFORT`,
  `HARNESSDECK_DEEPSEEK_LIVE_PROFILE`, `HARNESSDECK_DEEPSEEK_LIVE_BIN`,
  `HARNESSDECK_DEEPSEEK_LIVE_BASE_URL` (use the Messages API base for
  `deepseek-official`). The live run on 2026-12-26 executed both tests
  successfully with credentials loaded at runtime from the local provider
  configuration; credentials are never stored in the repository.
