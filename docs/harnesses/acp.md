# Generic ACP harness adapter

The `acp` harness adapter is a generic Agent Client Protocol client over stdio.
It launches one configured ACP agent subprocess per HarnessDeck harness cycle,
speaks newline-delimited JSON-RPC 2.0 directly, and owns one ACP session per
cycle. It has no Python SDK dependency and no optional extra, and it does not
import or vendor any agent implementation.

ACP is the long-tail path: any coding agent that implements ACP can be used
without a dedicated adapter. Native adapters (Claude, Codex, DeepSeek Harness,
openJiuwen) remain the primary path when their richer native features matter.

Deterministic tests run against a fake ACP agent subprocess that implements the
pinned ACP v1 protocol. The opt-in live suite was validated against OpenCode
`2.1.4` (`opencode acp`) and Goose ACP `1.64.0` (`goose-acp`) on Windows.

## Requirements and protocol pin

| Item | Value |
|---|---|
| Protocol | ACP **v1** (`protocolVersion: 1`) |
| Wire format | JSON-RPC 2.0, one JSON object per line over stdio; 16 MiB line limit |
| Agent executable | explicit `acp_command` argv, or `acp_bin` (+ optional `acp_args`); no default binary |
| Baseline agent methods | `initialize`, `session/new`, `session/prompt`, `session/cancel`, `session/update` |
| Baseline client method | `session/request_permission` |
| Optional negotiated features | `loadSession`, `sessionCapabilities.resume/delete/systemPrompt/additionalDirectories`, `promptCapabilities.image/audio/embeddedContext`, `mcpCapabilities.http`, `authMethods` |
| ACP v2 preview | not implemented; an agent responding with `protocolVersion != 1` fails at start with `acp_protocol_version_unsupported` |
| Runtime | Python standard library only; Linux/macOS/Windows via `asyncio.create_subprocess_exec` |

Install/manage the agent CLI separately and keep its native authentication.
The adapter is strict about the negotiated version and capabilities rather than
guessing: unsupported protocol versions, unadvertised prompt content, HTTP MCP
servers on agents without `mcpCapabilities.http`, unadvertised `systemPrompt` /
`additionalDirectories` / resume/load/delete requests all fail explicitly.

## Authentication

The adapter implements no login flow and stores no tokens. The agent keeps its
own native credentials and environment.

- Parent environment, `config["env"]`, and `context.env` are merged (context
  wins) and passed to the agent process; `env` is hidden from config `repr`.
- If the agent advertises `authMethods` and the manifest requires protocol
  authentication, set `config["auth_method_id"]` to an **agent-handled**
  method id: the adapter calls `authenticate` with `{"methodId": ...}` after
  initialize. `terminal` authentication methods are rejected with
  `ConfigurationError` because this client does not advertise
  `clientCapabilities.auth.terminal`; use the agent's own CLI login flow.
- Without `auth_method_id`, a `session/new` authentication-required error
  (`-32000` / "Authentication required") fails start with
  `HarnessTurnError(code="acp_auth_required")` whose message lists the
  advertised auth method ids.
- Checkpoints never contain `env`, tokens, or MCP server env/header values.

## Capabilities

| Capability / host service | Status |
|---|---|
| `graceful_abort` | Yes - sends `session/cancel` and waits up to `cancel_grace_s` for the `session/prompt` response (normally `stopReason: "cancelled"`), returning `ABORTED`. If the agent ignores cancel past the grace period, the local prompt request is cancelled and the turn still ends `ABORTED`; a cooperative agent is expected to stop. No `force_abort` |
| `checkpoint` / `persistent_session` | Static capability, agent-dependent - requires the agent to advertise `sessionCapabilities.resume` (preferred) or `loadSession`. `resume` calls `session/resume`; otherwise `session/load` (history replay updates are ignored). Without either, `require` raises `CheckpointError` and `if_available` starts a new session. Checkpoint data stores only `protocol_version`, `cwd`, and agent name/title/version |
| `delete_session` | Static capability, agent-dependent - requires `sessionCapabilities.delete`; calls `session/delete` for the old session then `session/new` for a fresh native session id. Without the agent capability, `delete_session()` raises `UnsupportedCapabilityError` and leaves the session intact |
| `mcp_tools` | Yes - portable `McpServerSpec`s from config + context are sent as ACP `mcpServers` on `session/new`/`load`/`resume`. stdio is baseline; Streamable HTTP requires `mcpCapabilities.http` |
| `steer` | No - ACP has no baseline mid-turn steering; not advertised |
| `force_abort` | No - not advertised |
| `pause_resume` | No - not advertised |
| `host_tools` | No - `context.tools` raises `ConfigurationError`; ACP agents execute their own tools. Bridge host tools via an MCP server instead |
| `model_discovery` / `model_selection` | No - session `configOptions`/`modes` are exposed through `thread_metadata().extra` but not wired to `list_models()`/`set_model()` |
| `structured_output` / `budgets` / `hooks` | No - not advertised |
| Host `tool_approval` (optional) | Yes - `session/request_permission` maps to `ApprovalHandler`. Approved selects an `allow_once` option only (if none exists, the response is `cancelled` rather than granting a remembered approval); denied prefers `reject_once` then `reject_always`, else `cancelled`. Missing handler, handler exception, or aborted turn fail closed |
| Host `user_input` (optional) | Yes - `elicitation/create` form mode maps to `UserInputHandler`; advertised as `clientCapabilities.elicitation.form` only when the context supplies a handler. URL-mode elicitation is rejected with `-32602`. Missing handler fails the turn with `user_input_unavailable`; handler exception fails with `user_input_handler_failed` |
| Client `fs/*` callbacks | Yes - advertises `fs.readTextFile` and `fs.writeTextFile`; paths must be absolute and inside the session root set (`cwd` + `additionalDirectories`); outside paths are rejected |
| Client `terminal/*` callbacks | No - not advertised; requests receive `-32601` |
| Client `plan` / `notices` / `compaction` / `subagents` capabilities | No - not advertised; agents should not send those capability-gated updates; if they do, unknown updates surface as `RawEvent`s |

Unsupported contract operations fail loudly through `BaseHarness`.
Other server-to-client requests, including `terminal/*`, receive JSON-RPC
`-32601`; session-scoped client requests for a different session id receive
`-32002`.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `acp_bin` | none | Agent executable (absolute/relative path or `PATH` lookup, including Windows `.cmd`/`.bat` shims) |
| `acp_args` | `()` | Extra argv entries appended to `acp_bin` |
| `acp_command` | `()` | Full argv override; mutually exclusive with `acp_bin`/`acp_args`. One of `acp_bin` or `acp_command` is required at start |
| `cwd` | context workspace or `.` | Session working directory (`cwd` sent to session setup) and agent process working directory; must exist |
| `env` | none | Extra agent process environment variables (redacted from `repr`); merged between parent env and `context.env` |
| `mcp_servers` | `[]` | Portable `McpServerSpec` declarations merged with `context.mcp_servers`; duplicate names (case-insensitive) rejected |
| `protocol_version` | `1` | Pinned ACP major version; only `1` is accepted |
| `auth_method_id` | none | Optional advertised agent-handled auth method id to call with `authenticate` after initialize |
| `additional_directories` | `()` | Extra workspace roots; requires `sessionCapabilities.additionalDirectories`. Also expands the client `fs` root set |
| `system_prompt_mode` | none (auto) | `append` or `override`. With no setting, instructions use ACP `systemPrompt` append when advertised, otherwise are prepended to prompt text. An explicit mode requires agent `sessionCapabilities.systemPrompt` (`override` also requires the advertised override mode) |
| `request_timeout_s` | `30.0` | Timeout for setup and control JSON-RPC requests (`initialize`, `session/new`, `load/resume/delete`, etc.). `session/prompt` has no fixed RPC timeout |
| `cancel_grace_s` | `10.0` | Wait after `session/cancel` for the `session/prompt` response before cancelling it locally |
| `close_timeout_s` | `5.0` | Graceful stdin-close wait before killing the agent process tree |
| `event_buffer_capacity` | `1024` | Shared `BaseHarness` event buffer capacity |

Unknown keys and malformed values raise `ConfigurationError` before any
subprocess starts.

### Portable MCP server mapping

- **stdio** maps to `{"name", "command", "args", "env": [{"name", "value"}...]}`.
  ACP requires an absolute command path: absolute paths are kept (must exist),
  bare names are resolved through `PATH`. `cwd` is rejected because ACP stdio
  entries have no `cwd` field; `timeout_s` is ignored (no ACP field).
- **Streamable HTTP** maps to
  `{"type": "http", "name", "url", "headers": [{"name", "value"}...]}` and
  requires the agent to advertise `mcpCapabilities.http: true`.
- MCP `env` and `headers` are not written to checkpoints, events, or logs.

### Prompt content blocks

`HarnessInput.content` becomes ACP `ContentBlock[]` for `session/prompt`:

- strings become text blocks; sequences of strings/mappings become ordered
  blocks; mappings with `text`/`prompt` and `images`/`attachments` become a
  text block plus attachments;
- block types: `text`, `image`, `audio`, `resource` (text or base64 blob), and
  `resource_link`; `local_image`/`localImage` paths and image attachments are
  read as PNG/JPEG/WebP/GIF and sent as base64 `image` blocks (relative paths
  resolve against the session `cwd`);
- other JSON content falls back to a compact JSON text block;
- each block type is checked against the agent's advertised
  `promptCapabilities` before sending (`image`, `audio`, `embeddedContext` for
  `resource`); missing capabilities fail the turn with `acp_unsupported_content`;
- malformed blocks, empty sequences, unreadable/unsupported images, or
  unsupported types fail the turn with `acp_invalid_input`.

When instructions are not sent as ACP `systemPrompt`, they are prepended as the
first text block.

## Protocol mapping

### Initialization and sessions

- `initialize`: `protocolVersion: 1`, `clientCapabilities` with
  `fs: {readTextFile: true, writeTextFile: true}` and, when the context has a
  `UserInputHandler`, `elicitation: {form: {}}`; `clientInfo` is
  `harnessdeck` / `HarnessDeck` / adapter version.
- Agent response: protocol version must be `1`; `agentCapabilities`,
  `agentInfo`, and `authMethods` are stored for negotiation and metadata.
- `session/new`: `cwd`, `mcpServers`, optional `additionalDirectories` and
  `systemPrompt` (only when advertised and configured/supported). Returns the
  session id and optional `modes` / `configOptions`, recorded for thread
  metadata.
- Checkpoint resume: identity validates `cwd`, `protocol_version`, and agent
  name (mismatch raises `ConfigurationError`). `session/resume` is preferred
  when advertised; `session/load` is used otherwise (its replayed
  `session/update` notifications are swallowed outside a turn). Unknown session
  errors map to `CheckpointError` for `require` and fall back to a fresh
  `session/new` for `if_available`; `new` ignores the checkpoint.
- Delete: `session/delete` on the old id, then `session/new`; the new session id
  becomes `native_session_id` and new checkpoints use it.
- Thread metadata (`Harness.thread_metadata()`): `native_id`, `title` (from
  `session_info_update`), `source="acp"`, `cwd`, and `extra` containing
  `protocol_version`, `agent` (`name`/`title`/`version` when present), current
  `mode`, and the latest `config_options` list.

### Prompt turns and session updates

`session/prompt` is sent with `{sessionId, prompt: ContentBlock[]}` and awaited
while `session/update` notifications are mapped on the event loop.

| ACP `sessionUpdate` | HarnessDeck effect |
|---|---|
| `agent_message_chunk` | text content becomes an answer `OutputEvent` DELTA (`output_id="answer"`); non-text content becomes `RawEvent("acp.agent_message_chunk")` |
| `agent_thought_chunk` | text content becomes a reasoning `OutputEvent` DELTA (`output_id="reasoning"`); non-text content becomes `RawEvent("acp.agent_thought_chunk")` |
| `user_message_chunk` | `RawEvent("acp.user_message_chunk")` while a turn is active; ignored during load replay / idle |
| `tool_call` | `ToolEvent` STARTED (`name` from ACP `name`, else `title`; `arguments` from `rawInput`); if the initial status is already `completed`/`failed`, the terminal event is emitted too |
| `tool_call_update` | progress/partial updates become `RawEvent("acp.tool_call_update")`; `status: "completed"` emits `ToolEvent` COMPLETED with `rawOutput` when present, otherwise text content joined or normalized content/diff/terminal/session items; `status: "failed"` emits FAILED with content text (or title) as the error; duplicate terminals are ignored; a missing `tool_call` gets a synthetic STARTED |
| `usage_update` | stores `used` / `size` and cumulative `cost.amount` / `currency`; at finalization emits `UsageEvent` with `total_tokens=used`, `input_tokens=0`, `output_tokens=0`, `cost_micros` (amount × 1,000,000), `currency`; `TurnResult.metadata` gets `context_used` and `context_size` |
| `plan` | `RawEvent("acp.plan")` with `entries` |
| `session_info_update`, `current_mode_update`, `config_option_update` | metadata updates the thread metadata; while a turn is active also `RawEvent("acp.<sessionUpdate>")` |
| `available_commands_update` and any other update | `RawEvent("acp.<sessionUpdate>")` with JSON-safe payload |

Notifications outside an active turn (for example `session/load` history
replay or idle notices) do not emit turn events; session metadata updates are
still absorbed. Non-`session/update` notifications during an active turn become
`RawEvent("acp.<method>")`.

### Stop reasons and result

| `session/prompt` outcome | HarnessDeck terminal result |
|---|---|
| `stopReason: "end_turn"` | `COMPLETED` (`finish_reason="completed"`), final answer event emitted for non-empty text |
| `stopReason: "cancelled"` or an in-progress `session/cancel` | `ABORTED` (`finish_reason="cancelled"`) |
| `stopReason: "max_tokens"` | `FAILED`, `acp_max_tokens` |
| `stopReason: "max_turn_requests"` | `FAILED`, `acp_max_turn_requests` |
| `stopReason: "refusal"` | `FAILED`, `acp_refusal` |
| unknown/missing `stopReason` | `FAILED`, `acp_protocol_error` |
| JSON-RPC error response | `FAILED` with the classified error below |

`TurnResult.metadata` includes `harness="acp"`, `session_id`,
`protocol_version`, optional `agent` (`name`/`title`/`version`), `mode`,
`context_used`/`context_size` (when usage arrived), `stop_reason`, and
`duration_ms`. ACP reports context-window usage and cumulative session cost,
not per-turn input/output token counts; `input_tokens` and `output_tokens` stay
zero and `total_tokens` reflects the latest `usage_update.used`.

### Error classification

| Condition | `TurnError.code` | Category | Retryable |
|---|---|---|---|
| JSON-RPC `-32000` or "Authentication required" | `acp_auth_required` | `authentication` | no |
| HTTP 401/403, unauthorized, invalid API key | `acp_auth_error` | `authentication` | no |
| JSON-RPC `-32002`, "Resource not found", session missing | `acp_session_unavailable` | `checkpoint` | no |
| JSON-RPC `-32601`, method not found/not supported | `acp_unsupported` | `protocol` | no |
| JSON-RPC `-32602`, invalid params | `acp_invalid_params` | `protocol` | no |
| JSON-RPC `-32800`, request cancelled | `acp_cancelled` | `harness` | no |
| JSON-RPC `-32001`, timeouts | `acp_timeout` | `harness` | yes |
| 429 / rate-limit wording | `acp_rate_limited` | `rate_limit` | yes |
| HTTP 5xx, overloaded, provider failure, unavailable | `acp_provider_unavailable` | `provider` | yes |
| anything else | `acp_error` | `harness` | no |

Errors retain JSON-RPC `rpc_code` and JSON-safe `data` in
`TurnError.details`; messages are bounded and redact common key/token patterns.
Transport failures carry a bounded stderr tail (redacted) in the error text.

### Client requests

- `session/request_permission` -> host `ApprovalHandler` (see capabilities).
- `elicitation/create` (`mode: "form"`) -> host `UserInputHandler`:
  flat schema properties become questions (`title`/`description` as question
  text, `enum` as options, array-of-enum as `multiSelect`, boolean as
  `true`/`false` options); host answers are matched by property id then
  question text (first question also accepts free `text`), coerced to
  enum/string/boolean/integer/number/array values, and returned as
  `{"action": "accept", "content": {...}}`. Empty content or a missing
  `required` property returns `{"action": "decline"}`; abort returns
  `{"action": "cancel"}`. URL mode returns `-32602`.
- `fs/read_text_file` / `fs/write_text_file`: require an absolute path inside
  the session root set; `read` supports 1-based `line` and `limit` (returned
  with original line endings); missing files return `-32002`; writes create
  parent directories and replace content; missing/invalid params `-32602`.
  Filesystem writes do not trigger the host `ApprovalHandler`.
- Unknown client requests receive JSON-RPC `-32601`.

## Examples

ACP examples need an agent command. Set either `ACP_BIN` (optionally
`ACP_ARGS` as a JSON string array) or `ACP_COMMAND` as a JSON argv array; the
agent keeps its own auth.

```powershell
# Example: OpenCode ACP
$env:ACP_BIN = "opencode"
$env:ACP_ARGS = '["acp"]'
python examples/basics/quickstart.py --harness acp
python examples/basics/checkpoint_resume.py --harness acp   # when the agent supports resume/load
python examples/interactions/turn_control.py --harness acp  # graceful abort only; steer/pause/force skipped
python examples/mcp/mcp_tools.py --harness acp
```

`host_tools.py` and `model_control.py` are intentionally not wired: ACP has no
portable host-tool contract and this adapter does not expose runtime model
discovery/selection. `approvals.py` and `user_input.py` drive generic portable
`HostTool`s, which ACP agents do not call; ACP permissions and form elicitation
are raised by agent-native tools and are covered by the integration tests and
fake agent.

Note that an ACP agent chooses its own default model. For OpenCode, a temporary
`OPENCODE_CONFIG` file setting `{"model": "deepseek/deepseek-flash"}` selected a
usable stored provider during live validation without changing the repository.

A runnable minimal ACP agent template lives at `examples/acp/minimal_agent.py`
with usage notes in `examples/acp/README.md`; configure it with an absolute
`acp_command` such as `[sys.executable, "<repo>/examples/acp/minimal_agent.py"]`.
`tests/integration/acp/test_acp_example_agent.py` exercises it end to end.
The template is intentionally echo-only and does not persist sessions; use the
fake ACP agent fixture (`tests/integration/fixtures/acp_fake/`) as the richer
reference for resume/load, permissions, elicitation, filesystem callbacks, and
scripted turns.

## Limitations

- ACP v2 preview is not implemented; v1 is pinned. An agent that only returns
  `protocolVersion: 2` fails at start instead of being silently misread.
- No steer, force abort, pause/resume, portable HostTools, model
  discovery/selection, structured output, budgets, or hook callbacks.
- `session/close`, `session/list`, and `session/options` are not exposed
  through the HarnessDeck contract; only `session/delete` is wired when the
  agent advertises it.
- Checkpoint resume requires the agent's own persisted session storage and a
  matching `cwd`/agent name; changing the agent command or workspace invalidates
  checkpoints.
- Graceful abort relies on the agent honoring `session/cancel`; after
  `cancel_grace_s` the adapter stops waiting and ends the turn `ABORTED`, but
  it cannot force a misbehaving agent to stop without killing the process.
- `request_timeout_s` covers setup/control requests only; a turn that never ends
  requires `cancel`/`stop` (or an agent-side timeout).
- Terminal callbacks (`terminal/*`) and terminal authentication methods are not
  implemented and are not advertised; agents relying on the client for command
  execution or interactive terminal login need their own tools/auth.
- `elicitation/create` supports form mode only; URL mode is rejected. Plan
  operations, notices, compaction, and subagent session capabilities are not
  advertised (their updates, if sent, become `RawEvent`s).
- Portable MCP `timeout_s` is ignored and `cwd` is rejected (ACP stdio entries
  have no such fields).
- `fs/write_text_file` writes files inside the session workspace without
  asking the host `ApprovalHandler`; pair this adapter with trusted agents or
  an agent-side sandbox.

## Tests

- `tests/unit/acp/` - config validation, MCP/prompt/session-parameter builders,
  capability validation, session planning and checkpoint identity, error
  classification and redaction, tool result mapping, permission/elicitation
  helpers, and the example profile.
- `tests/integration/fixtures/acp_fake/` - deterministic fake ACP v1 agent
  subprocess: `initialize`, `authenticate`, `session/new|load|resume|prompt|
  cancel|delete|close|list`, `session/request_permission`,
  `elicitation/create`, `fs/read_text_file`/`fs/write_text_file`, `session/update`
  scripts (text/thought chunks, tool calls/updates, plan, usage, metadata,
  failures, slow cancel), persisted sessions, replay on load, and switchable
  capability profiles (`full`, `load`, `minimal`), auth requirement, and
  protocol version.
- `tests/integration/acp/test_acp_conformance.py` runs all 28 packaged
  conformance checks against the fake ACP profile.
- `test_acp_features.py`, `test_acp_sessions.py`,
  `test_acp_interactions.py`, and `test_acp_process.py` cover negotiation,
  content blocks, MCP mapping, errors/stop reasons, checkpoints/resume/load/
  delete/identity, permissions, elicitation, filesystem confinement, abort/stop,
  and unsupported operations.
- `test_acp_live.py` is opt-in: set `HARNESSDECK_ACP_LIVE=1` and
  `HARNESSDECK_ACP_LIVE_COMMAND` (JSON argv) or `HARNESSDECK_ACP_LIVE_BIN`
  (optionally `HARNESSDECK_ACP_LIVE_ARGS` JSON list). It runs a plain turn and,
  when the agent advertises resume/load, checkpoint resume with history recall.
  **Live validation passed (2026-12-26):** both tests passed against OpenCode
  `2.1.4` (`opencode acp`, Windows) using OpenCode's stored DeepSeek
  credentials and a temporary `OPENCODE_CONFIG` selecting
  `deepseek/deepseek-flash`. Both tests also passed against Goose ACP `1.64.0`
  (`goose-acp-x86_64-pc-windows-msvc.zip`) with an isolated `GOOSE_PATH_ROOT`
  and Goose's OpenAI-compatible provider pointed at DeepSeek
  (`GOOSE_PROVIDER=openai`, `GOOSE_MODEL=deepseek-v4-flash`,
  `OPENAI_HOST=https://api.deepseek.com`,
  `OPENAI_BASE_PATH=v1/chat/completions`, `OPENAI_API_KEY`). Credentials were
  not printed, stored, or committed. Other real ACP agents (Gemini CLI,
  OpenHands, Copilot CLI, etc.) remain environment-dependent follow-ups.
