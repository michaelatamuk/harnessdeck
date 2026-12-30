# openJiuwen harness adapter

> Related: [`openjiuwen-deep`](openjiuwen-deep.md) (DeepAgent variant) and [`openjiuwen-persistent`](openjiuwen-persistent.md) (PersistentAgent variant); see also the [harness variants plan](../plan-openjiuwen-harness-variants.md).

The `openjiuwen` harness adapter wraps one openJiuwen `ReActAgent` per HarnessDeck
harness cycle. It uses the public Python SDK and imports it lazily, so
HarnessDeck itself remains dependency-free.

Verified with openJiuwen `0.1.19` and `0.1.23.post1`, using both a deterministic
local fake OpenAI server and a live DeepSeek V4 Flash endpoint.

## Installation

```powershell
cd C:\workspace\openjiuwen-trc\harnessdeck
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[openjiuwen]"
```

The optional extra declares `openjiuwen>=0.1.19,<0.2` and `aiosqlite>=0.22`
(the latter backs the SQLite checkpoint store).

## Capabilities

| Capability / host service | Status |
|---|---|
| `steer` | Yes - pushes onto openJiuwen's native `_steering_queue`; the agent injects queued text as `[STEERING]` before its next model call |
| `graceful_abort` | Yes - cancels the active stream/turn; pending host interactions and streams are cancelled |
| `checkpoint` / `persistent_session` | Yes - durable SQLite store shared by harnesses on the same path, validated on resume |
| `delete_session` | Yes - clears the current session's openJiuwen context and persisted checkpoint state, then starts a fresh native session id on the next turn |
| `host_tools` | Yes - portable `HostTool`s via `HarnessContext.tools` / `Runtime.open(tools=...)` are bridged to native openJiuwen tools; native tool objects are also accepted via `config["tools"]` |
| `mcp_tools` | Yes - portable `McpServerSpec` declarations via `HarnessContext.mcp_servers` / `Runtime.open(mcp_servers=...)`, portable mappings/config in `config["mcp_servers"]`, or native `McpServerConfig` objects |
| `model_selection` / `model_discovery` | Yes for models listed in `config["models"]` (defaults to the configured `model_name`), including configured reasoning efforts via `set_model(effort=...)` |
| Agent Skills | Yes - local `config["skills"]` and GitHub `config["remote_skills"]`; registers skills with openJiuwen and exposes the skill prompt plus `read_file` |
| `pause_resume` | No - the adapter wraps single-agent `ReActAgent` turns, which have no pause/resume; openJiuwen's team runtime pause is outside this adapter |
| `structured_output` | Yes - `config["output_schema"]` mounts a reserved native `structured_output` tool whose input schema is the requested JSON Schema, validates and captures the submitted arguments, and finishes the round on a valid call; `TurnResult.structured_output` carries the captured object |
| `budgets` | No - not advertised; the adapter exposes `max_iterations`, `max_tokens`, reasoning config, and token usage, not a per-turn cost/token budget |
| Host `tool_approval` (optional) | Yes - `require_tool_approval` gate plus native openJiuwen permission/confirm interrupts |
| Host `user_input` (optional) | Yes - native openJiuwen `ask_user` interrupts |

Unsupported operations fail loudly through the common contract.

## Configuration

All environment fallbacks are `OPENJIUWEN_*` only. Generic names such as
`API_KEY`, `MODEL_NAME`, `OPENAI_API_KEY` or `LLM_SSL_VERIFY` are deliberately
ignored so one adapter cannot accidentally consume another harness's settings.
Precedence is: explicit config value, then the `OPENJIUWEN_*` environment
variable, then the default.

| Key | Required | Default / environment fallback |
|---|---|---|
| `model_name` | Yes | `OPENJIUWEN_MODEL_NAME` |
| `model_provider` | No | `OpenAI` (`OPENJIUWEN_MODEL_PROVIDER`) |
| `api_key` | Yes | `OPENJIUWEN_API_KEY` |
| `api_base` | Yes | `OPENJIUWEN_API_BASE` |
| `verify_ssl` | No | `true` (`OPENJIUWEN_VERIFY_SSL`) |
| `ssl_cert` | No | Custom CA file. Uses openJiuwen's confined CA loader; rejected at config time where openJiuwen cannot load it (Windows, see limitations) |
| `max_iterations` | No | `5`; integer `1..100` |
| `system_prompt` | No | Used only when the host supplies no `instructions` |
| `temperature` | No | Optional `0.0..2.0` model request setting |
| `top_p` | No | Optional `(0.0..1.0]` model request setting |
| `max_tokens` | No | Optional positive per-response token limit |
| `reasoning` | No | Optional mapping `{"mode": "auto"\|"enabled"\|"disabled", "effort": str, "budget_tokens": int>=0}` forwarded to `ModelRequestConfig.reasoning` (`ReasoningConfig`); provider-specific wire mapping is done by openJiuwen |
| `output_schema` | No | Optional JSON Schema mapping describing an object (`type: "object"` when `type` is present). Enables structured output: a reserved native `structured_output` tool is mounted, validated against the schema, and force-finishes the round; `TurnResult.structured_output` carries the captured object. The name `structured_output` is reserved and cannot also be supplied as a native/HostTool name |
| `custom_headers` | No | Optional string-to-string HTTP headers (redacted from `repr`) |
| `models` | No | Sequence of model ids or `{"id", "display_name", "efforts"}` mappings; defaults to `[model_name]`, must include `model_name`; `efforts` is an optional sequence of effort names enabled for `set_model(effort=...)` |
| `tools` | No | Sequence of native openJiuwen tool objects (portable `HostTool`s are passed through `Runtime.open(tools=...)` / `HarnessContext.tools`) |
| `mcp_servers` | No | Sequence of portable MCP declarations, `McpServerSpec`s, or native `McpServerConfig` objects; duplicate names are rejected. Prefer `Runtime.open(mcp_servers=[...])` for portable common usage |
| `rails` | No | Sequence of native `AgentRail`-like objects registered before custom tool rails |
| `skills` | No | Sequence of local skill directories, parent directories containing skill subdirectories, or `SKILL.md` files; paths are resolved at open time and must exist |
| `remote_skills` | No | Sequence of GitHub skill-tree mappings `{"repo_owner", "repo_name", "skills_dir", "tree_ref"?, "directory"?, "token"?}`; downloaded through openJiuwen's `register_remote_skills` into `skills_dir`, then registered like local skills. `token` is redacted from `repr` |
| `allowed_tools` | No | Allowlist of tool names for native and MCP tools; unlisted calls fail as `ToolEvent(FAILED)` |
| `require_tool_approval` | No | `false`; when true every tool call goes through the host `ApprovalHandler` and fails closed if unavailable |
| `checkpoint_db_path` | No | `OPENJIUWEN_CHECKPOINT_DB`, else `~/.harnessdeck/openjiuwen/checkpoints.db`; `.db` is appended when omitted |
| `session_id` | No | Generated per harness, or restored from the checkpoint (advanced override) |
| `event_buffer_capacity` | No | `1024` |
| `log_dir` | No | Optional directory for openJiuwen file logs; by default openJiuwen file and console logs are suppressed |
| `console_logs` | No | `false`; set `true` only when you want openJiuwen console logs |

Unknown keys, malformed values, invalid tools/rails/MCP declarations, `:memory:`
checkpoint paths, or inconsistent `models` are rejected with `ConfigurationError`
before startup.

Portable `HostTool`s and `McpServerSpec`s passed through `Runtime.open(...)`
(and stored on `HarnessContext`) are merged with adapter `config["tools"]` /
`config["mcp_servers"]`; duplicate tool or MCP server names across both sources
are rejected at startup.

`instructions` on the harness context is the primary system prompt. If it is
empty, `config["system_prompt"]` is used, then `"You are a helpful assistant."`.
`context.workspace` is currently not forwarded to openJiuwen; native tools and
rails must configure their own working directories.

## Native tools

Pass openJiuwen tool objects (for example `LocalFunction`, sync or async
functions) through `config["tools"]`:

```python
config = {
    "model_name": "deepseek-v4-flash",
    "api_key": "...",
    "api_base": "https://api.deepseek.com",
    "tools": [add_tool],
    "max_iterations": 4,
}
```

Each native tool must expose `.card` with a non-empty `name`, a string
description (if present), JSON-schema-like `input_params` (or a model schema
class), and a callable `invoke`. Duplicate names (case-insensitive) are rejected
at config time. The adapter registers tools through
`agent.ability_manager.add_ability`.

For harness-neutral code, pass a portable `HostTool` to
`Runtime.open(..., tools=[HostTool(...)])` (or `HarnessContext(tools=...)`).
The adapter wraps it as an openJiuwen `LocalFunction`/`ToolCard` and forwards
tool arguments as keyword arguments; sync and async handlers are supported.

A small `AgentRail` mirrors tool `before_tool_call`, `after_tool_call`, and
`on_tool_exception` into normalized `ToolEvent`s. Tool failures raise
`ToolEvent(FAILED)` with a bounded error; a tool that raises does not crash the
harness turn. Tool call IDs are de-duplicated across interrupt/resume rounds so
`STARTED` is emitted once per call.

## Host interactions and approvals

HarnessDeck has two host interaction handlers on `HarnessContext`:
`approvals` (`ApprovalHandler`) and `user_inputs` (`UserInputHandler`). The
adapter maps both openJiuwen's native interrupts and its own optional approval
gate onto them while keeping one HarnessDeck turn alive.

### Host approval gate

Set `require_tool_approval=True` to route every native/MCP tool call through
`context.approvals` before execution:

- approve -> the tool runs;
- deny -> a `ToolEvent(FAILED)` is emitted and the model receives the denial
  message;
- missing handler, handler exception, or mismatched response -> fail closed
  (deny), never silently allow;
- abort/stop while waiting -> the pending handler await is cancelled and the
  turn ends `ABORTED`.

`allowed_tools` is enforced by the same rail before the approval step. A
missing/empty approval handler never blocks ordinary tools when
`require_tool_approval` is false.

### Native openJiuwen interrupts

When a rail or tool raises an openJiuwen interrupt, the adapter reads the
`__interaction__` frames, keeps the same HarnessDeck turn running, asks the
host, and resumes openJiuwen with an `InteractiveInput` answer on the same
session and checkpointer:

| Interrupt kind | HarnessDeck request | Answer passed back |
|---|---|---|
| `permission`, `confirm`, `team_tool_approval`, `skill_authorization`, `skill_evolution_approval`, undeclared | `request_approval` | `interrupt_answer(kind, approved=..., feedback=...)` |
| `ask_user` | `request_user_input` with `prompt`, `questions`, and interrupt metadata | `{"answers": {question: text}}` or `{"answer": text}` |
| any other kind (for example `client_tool`) | none | `FAILED` with `openjiuwen_interaction_unsupported` |

If the host cannot answer (no handler) or the kind is unsupported, the turn
fails with a structured interaction error and the adapter clears the paused
SDK interruption state before the next turn, so a failed interaction cannot
poison later turns. Up to eight interaction rounds are supported per turn
(`openjiuwen_interaction_limit` beyond that).

## MCP servers

For harness-neutral code, pass a portable `McpServerSpec` (or mapping) via
`Runtime.open(..., mcp_servers=[...])`; `config["mcp_servers"]` also accepts
portable mappings, `McpServerSpec`s, and native objects. Both sources are
merged and duplicate names are rejected. `config["mcp_servers"]` accepts two
forms below.

### Portable mapping - stdio

```python
{
    "name": "fixture",
    "transport": "stdio",
    "command": [sys.executable, "path/to/server.py"],
    "args": [],              # optional extra arguments
    "env": {"TOKEN": "..."}, # optional
    "cwd": ".",              # optional
    "timeout_s": 30,         # optional connect/list-tools timeout
}
```

`command` may be a non-empty string or a sequence of non-empty strings; `args`
are appended to it. `url` and `headers` are rejected for stdio.

### Portable mapping - Streamable HTTP

```python
{
    "name": "remote",
    "transport": "streamable-http",  # "http" is accepted as an alias
    "url": "https://example.com/mcp",
    "headers": {"Authorization": "Bearer ..."},
    "timeout_s": 30,
}
```

`command`, `args`, and `cwd` are rejected for HTTP. Environment maps, headers,
and native config objects are redacted from `repr`.

### Native openJiuwen config

Pass an openJiuwen `McpServerConfig` object directly; it is registered without
translation. This is the escape hatch for transports or settings not covered by
the portable mapping.

### Mounting, cleanup, and failures

Each server gets a unique generated `server_id` and is registered in the global
`Runner.resource_mgr` with a `harnessdeck` tag, then attached to the agent
through `ability_manager.add(server_config)`. Duplicate server names are
rejected during config validation. On stop or startup failure the adapter
unmounts every server it mounted; integration tests verify that stdio child
processes (including a handshake-timeout child) terminate and that a failure
while mounting a later server cleans up servers mounted earlier. Container and
process isolation are provided by each MCP server; multi-session isolation
relies on unique server ids plus the agent-scoped ability manager.

Covered end-to-end by deterministic tests:

- stdio listing/call/result through a real FastMCP server;
- stdio child termination on close and handshake-timeout cleanup;
- partial-mount failure cleanup and duplicate server names;
- Streamable HTTP with bearer auth headers against a local HTTP FastMCP fixture;
- wrong auth headers and unreachable HTTP endpoints failing cleanly.

## Streaming mapping

Each turn creates an openJiuwen agent session (and a fresh session object for
each interaction resume round) with the shared checkpointer:

```python
session = create_agent_session(
    session_id=session_id,
    card=agent.card,
    checkpointer=checkpointer,   # shared SQLite persistence checkpointer
)
await session.pre_run(inputs=inputs)
stream = agent.stream(inputs, session=session)
...
await session.post_run()
```

The streamed frames are mapped as follows:

| openJiuwen stream item | HarnessDeck event / handling |
|---|---|
| `llm_output` with `content` | `OutputEvent(DELTA, ANSWER)` |
| `llm_output` with `tool_calls` only | Ignored here; tool lifecycle is emitted by the adapter rail |
| `llm_reasoning` with `content` | `OutputEvent(DELTA, REASONING)` |
| `llm_usage` | Accumulated into `UsageEvent` and the terminal `TurnResult.usage` |
| `harnessdeck.tool_call` | `ToolEvent(STARTED)` with tool name and parsed arguments (once per call) |
| `harnessdeck.tool_result` | `ToolEvent(COMPLETED)` with the JSON-safe tool result |
| `harnessdeck.tool_error` | `ToolEvent(FAILED)` with a bounded error message |
| `__interaction__` | Parsed into a pending interaction request; turn stays alive for host answer/resume |
| `answer` | Authoritative `output`, `result_type`, and `termination_reason` for the round |
| `context.usage`, `tracer_*` | Ignored as SDK telemetry |
| Any other type | `RawEvent(harness="openjiuwen", name=type, data=json_safe(payload))` |

At the end of a successful turn the adapter emits one `OutputEvent(FINAL)` with
the authoritative answer and returns a `TurnResult` with `finish_reason` taken
from openJiuwen's `termination_reason` (usually `text_termination`). Usage is
summed across all rounds of a multi-round turn. Large tool outputs are passed
through as JSON-safe values; tests cover a 20,000-character result.

## Model controls

`config["models"]` declares the model ids, optional display names, and optional
reasoning efforts the adapter may report and switch to. It defaults to the single
configured `model_name` with no efforts.

```python
config = {
    # ... model config ...
    "reasoning": {"mode": "enabled", "effort": "high", "budget_tokens": 2048},
    "models": [
        {"id": "deepseek-chat", "efforts": ["low", "high"]},
        {"id": "deepseek-reasoner", "display_name": "Reasoner", "efforts": ["high"]},
    ],
}
```

- `list_models()` returns those `ModelOption`s, including their `efforts`.
- `set_model(ModelSelection(model=...))` rebuilds the openJiuwen `Model` from the
  current client configuration and request options, applies it with
  `agent.set_llm(...)`, and uses it for subsequent turns.
- `set_model(ModelSelection(effort=...))` validates the effort against the target
  model's configured `efforts`, updates the model's `reasoning` request config
  (`mode="enabled"`, selected `effort`, preserving other reasoning fields), and
  rebuilds the model. The generic `reasoning` config sets the initial reasoning
  request for the first model.
- `config["reasoning"]` is passed to openJiuwen as `ModelRequestConfig.reasoning`
  (`ReasoningConfig`); openJiuwen maps `mode`/`effort`/`budget_tokens` to the
  provider's wire format (for example `reasoning_effort`, `thinking`, or
  Anthropic thinking budgets).
- Unknown models or efforts not listed for the model raise `ConfigurationError`
  and do not mutate the current selection.
- The selected model and, when set, `reasoning_effort` are recorded in checkpoint
  data and restored when a new harness cycle resumes from that checkpoint.

The adapter does not query a provider model catalog; discovery is limited to the
configured list.

The generic `examples/basics/model_control.py` uses this configured list. Its
openJiuwen example profile reads `OPENJIUWEN_MODEL_NAME` plus optional
`OPENJIUWEN_ALT_MODEL`: with only the primary model the example lists one option
and skips `set_model`; with the alternate set it switches to it. Switching
reuses the same provider, base URL, and API key, and an alternate id the
provider does not serve fails on the next model call.

## Structured output

openJiuwen's single-agent `ReActAgent` has no first-class `response_format`
parameter. This adapter uses the same pattern as openJiuwen's own team/tiny-agent
layers: it mounts a native `structured_output` tool whose `input_params` is the
requested JSON Schema, appends a short structured-output reminder to the turn
query, and adds a finish rail that ends the round as soon as a valid submission
is captured.

```python
schema = {
    "type": "object",
    "properties": {
        "answer": {"type": "integer"},
        "confidence": {"type": "number"},
    },
    "required": ["answer", "confidence"],
    "additionalProperties": False,
}

async with await runtime.open(
    "openjiuwen",
    config={"output_schema": schema, **model_config},
) as session:
    result = await session.run("Return the answer and confidence as JSON.")
    print(result.structured_output)  # {"answer": 42, "confidence": 0.9}
    print(result.final_text)         # canonical JSON text of structured_output
```

Behavior:

- The tool name `structured_output` is reserved. Supplying a native or portable
  tool with that name raises `ConfigurationError` at startup.
- The tool is adapter-owned, so it bypasses `allowed_tools` and
  `require_tool_approval`; user tools remain subject to both.
- Tool arguments are validated against `output_schema` before capture. Invalid
  submissions become tool errors, letting the model correct and resubmit within
  the same turn (bounded by `max_iterations`).
- A successful call sets `TurnResult.structured_output` to a plain mapping,
  sets `final_text` (and the final answer event) to canonical JSON, and ends
  the round with `finish_reason="force_finish"`.
- If the round ends without a valid submission, the turn fails with
  `openjiuwen_structured_output_missing` instead of returning free text.
- `output_schema` is fixed for the harness cycle and is not written into
  checkpoints.

## Agent Skills

`config["skills"]` registers local openJiuwen Agent Skills and
`config["remote_skills"]` downloads GitHub skill trees before registration:

```python
config = {
    # ... model config ...
    "skills": [r"C:\agents\skills\release-guide"],
    "remote_skills": [
        {
            "repo_owner": "acme",
            "repo_name": "agent-skills",
            "skills_dir": r"C:\agents\skills\downloaded",
            "directory": "skills",
            # "tree_ref": "HEAD",
            # "token": os.environ["GITHUB_TOKEN"],
        }
    ],
}
async with await runtime.open("openjiuwen", config=config) as session:
    ...
```

- Each entry may be a skill directory containing `SKILL.md`, a parent directory
  whose immediate subdirectories contain `SKILL.md`, or a direct `SKILL.md`
  file. Paths are resolved relative to the process working directory (use
  absolute paths when unsure).
- Missing paths, directories without `SKILL.md`, or files not named `SKILL.md`
  raise `ConfigurationError` during open, before the first turn.
- The adapter registers one uniquely named local `SysOperation` for the harness,
  sets `ReActAgentConfig.sys_operation_id`, calls `agent.register_skill(...)`,
  and adds the system-operation `fs.read_file` tool so the model can read
  `SKILL.md` files. The system operation is removed when the harness closes or
  open fails.
- Registered skills are injected into the model system prompt by openJiuwen,
  even when the host supplies no custom instructions.
- `allowed_tools`, when set, still applies to `read_file`; include it if the
  model should be able to open skill files.
- Remote skill entries use openJiuwen's `GitHubTree` / `register_remote_skills`
  with the configured `repo_owner`, `repo_name`, `tree_ref` (default `HEAD`),
  `directory`, and optional GitHub `token`. The adapter creates `skills_dir` if
  needed, downloads the matching `SKILL.md` bundles into it, then registers
  that directory like a local skill. Network/HTTP/download failures raise
  `ConfigurationError` without exposing the token. Remote downloading needs
  network access to `api.github.com`; on Windows openJiuwen builds content URLs
  with platform separators, so verify remote downloads against the real GitHub
  endpoint before relying on them in production.
- Agent templates are not exposed: openJiuwen's `AgentTemplateSpec` belongs to
  the separate `DeepAgent`/`harness_providers` layer, not the `ReActAgent` used
  by this adapter.

## Checkpoint and resume

The adapter shares one openJiuwen persistence checkpointer per SQLite store path
on the current event loop (reference-counted pool, WAL enabled, 30-second lock
timeout), so concurrent harnesses using the same DB do not race engine creation:

- Default path: `~/.harnessdeck/openjiuwen/checkpoints.db`
- Override: `config["checkpoint_db_path"]` or `OPENJIUWEN_CHECKPOINT_DB`
- Missing `.db` suffix is appended during normalization.
- `:memory:` is rejected: openJiuwen's async SQLite checkpointer cannot share an
  in-memory database across connections; use a temporary file for ephemeral
  tests instead.

A checkpoint carries the normal contract fields (`harness`, `harness_version`,
`agent_id`, `host_session_id`, `native_session_id`, `sequence`) plus:

```json
{
  "checkpoint_store": "openjiuwen.persistence.sqlite",
  "checkpoint_store_fingerprint": "<sha256 of the resolved store path>",
  "model": "deepseek-v4-flash"
}
```

No absolute store path is written to checkpoint data. On resume the adapter
never opens a path read from the checkpoint:

- An explicitly configured `checkpoint_db_path` wins; if the checkpoint's
  fingerprint does not match it, startup fails with `CheckpointError`.
- Without an explicit path, the default location is used. A checkpoint created
  against another store fails with `CheckpointError` telling the caller to
  configure `checkpoint_db_path` explicitly.
- Legacy checkpoints containing `checkpoint_db_path` are compared, never
  followed.

Resume behavior:

- `ResumePolicy.NEW` ignores any supplied checkpoint and starts a new native
  session id.
- `ResumePolicy.REQUIRE` requires a checkpoint, validates harness/agent/host
  ownership, requires a native session id, and validates the SQLite store before
  any Runner/SDK work: the file must exist, be non-empty, be readable SQLite
  with a `kv_store` table, and contain the expected
  `{session_id}:agent:{agent_id}:agent_state_blobs` row. Missing, empty,
  corrupt, or wrong-session stores raise `CheckpointError`.
- `ResumePolicy.IF_AVAILABLE` resumes when the store/session validates and
  otherwise starts a fresh native session id on the configured store.
- The native agent card id is derived from the HarnessDeck `agent_id`, which is
  what lets openJiuwen's checkpointer key match across harness cycles.

On close the adapter does **not** call `agent.clear_session(...)`; the durable
checkpointer is the resume source for future cycles. It releases its pool
reference and, when the last harness using a store closes, disposes the
SQLAlchemy engine best-effort (openJiuwen exposes no public checkpointer close
method). The parent directory is created on startup with `0700` permissions on
POSIX; SQLite file ACLs follow the process umask.

Coverage includes:

- resume across a new adapter instance with an explicit store path, wrong-store
  rejection, and REQUIRE-without-checkpoint failure;
- missing/empty/corrupt/wrong-session store failures before startup;
- cross-process resume (create in subprocess A, resume in subprocess B);
- multiple concurrent harnesses sharing one SQLite store;
- Unicode/non-ASCII checkpoint paths and long Windows checkpoint paths
  (length > 260 characters);
- read-only checkpoint store behavior (a write attempt becomes a structured
  failed turn instead of crashing) and read-only/missing `context.workspace`
  (workspace is not forwarded, created, or written);
- engine disposal on stop.

Retention: `DELETE_SESSION` is supported. `await harness.delete_session()` (or
`await session.delete_session()`) requires an `IDLE` started harness, clears the
openJiuwen context for the current session id, removes the session's persisted
checkpoint rows via the checkpointer's `release(session_id)`, clears the latest
HarnessDeck checkpoint (`export_checkpoint()` returns `None`), and allocates a
fresh native session id for subsequent turns. Old checkpoints for the deleted
session remain stale and fail `ResumePolicy.REQUIRE` validation. The harness
remains open and usable after deletion; `stop()` still releases resources as
usual. Deleting the whole SQLite file offline remains an option for retention
outside a live harness.

Schema/versioning: the HarnessDeck checkpoint envelope uses `schema_version`
`"1"`; the adapter reads only its own data keys and tolerates unknown extra keys
in checkpoint data. openJiuwen's SQLite state format is internal to the SDK, so
keep one database with one compatible openJiuwen minor line (`>=0.1.19,<0.2`);
migrating a store across incompatible SDK formats means starting a fresh
native session rather than reusing the old rows.

## Logging and stdout hygiene

openJiuwen logs through a process-global logging configuration whose default
routes INFO records to stdout and `./logs`. The adapter applies its own routing
on the first harness open and restores the previous snapshot after the last one
closes:

- default (`console_logs=False`, `log_dir=None`): console and file sinks are
  suppressed, so `hd run --json` and example output stay clean and no `./logs`
  directory is created;
- `log_dir=<dir>`: file logs are written under that directory;
- `console_logs=True`: openJiuwen console logs are kept.

Caveat: if application code imports openJiuwen modules **before** opening a
HarnessDeck harness, openJiuwen can emit import-time INFO registration logs to
stdout and create `./logs` before the adapter takes control. Call
`OpenJiuwenLogging.apply(console_logs=False)` (exported from
`harnessdeck.harnesses.openjiuwen`) before importing openJiuwen tool/module code
when clean stdout matters; `harnesses/openjiuwen/example_profile.py` does this before creating the native ask-user rail used by the generic user-input example.
The adapter's own lazy import path applies routing before importing heavy SDK
modules, so it is clean by default.

Tests assert file logs go only to `log_dir`, no cwd `logs/` directory is created
by the adapter, and the API key and custom header values never appear in log
files, events, checkpoints, config `repr`, or error messages.

## Result mapping and errors

| openJiuwen outcome | HarnessDeck outcome |
|---|---|
| `answer` or absent | `COMPLETED` |
| `cancelled` / `canceled` | `ABORTED` |
| `error` | `FAILED`; classified safely (see below) |
| `interrupt` with handled interaction | same turn resumes; `COMPLETED`/`FAILED`/`ABORTED` on the final round |
| `interrupt` / `interaction` / `external_tool_call_required` without a handleable request | `FAILED`, code `openjiuwen_interaction_required` |
| Unknown value | `FAILED`, code `openjiuwen_unexpected_result_type` |

Provider/SDK errors are classified from bounded, single-line messages (max 500
characters) without leaking credentials:

| Class | Code | Category | Retryable |
|---|---|---|---|
| 401 / invalid API key / authentication | `openjiuwen_auth_error` | `authentication` | no |
| 403 / access denied / forbidden | `openjiuwen_auth_error` | `authorization` | no |
| 429 / rate limit | `openjiuwen_rate_limited` | `rate_limit` | yes |
| 5xx / timeout / connection failure | `openjiuwen_provider_unavailable` | `provider` | yes |
| Generic SDK failure | `openjiuwen_turn_error` (model error) or `openjiuwen_runtime_error` (exception) | `harness` | no |

The session returns to `IDLE` after a failed turn. Tests cover 401, 403, 429,
500, and generic 400 rejection against the fake provider.

## TLS, proxies, and custom certificates

- `verify_ssl=True` (default) uses openJiuwen's strict TLS context with the
  system trust store; `verify_ssl=False` disables verification (use only for
  local tests).
- `ssl_cert=<pem>` selects a custom CA through openJiuwen's `ModelClientConfig`.
  openJiuwen 0.1.x requires `SAFE_CERT_DIR` to confine the certificate path and
  its loader uses `os.O_NOFOLLOW`, which is unavailable on Windows. The adapter
  therefore rejects `ssl_cert` at config time on such platforms with a clear
  message suggesting the standard `SSL_CERT_FILE` environment variable instead;
  that workaround is covered by the TLS test. On POSIX, `SAFE_CERT_DIR` must
  contain the certificate.
- HTTP(S) proxy variables are honoured by the underlying HTTP client; the TLS
  test covers trusted custom CA, disabled verification, and rejection of an
  untrusted self-signed endpoint.

## Runtime lifecycle, Runner leasing, and checkpointer pooling

openJiuwen's `Runner` is process-global and is used for tool/MCP resource
management. The adapter uses a reference-counted lease per event loop:

1. The first harness opened on the current event loop applies log routing and
   starts `Runner` (unless another library already started it).
2. Additional harnesses share that started Runner.
3. When the last harness closes, the Runner is stopped only if this lease owned
   it; an externally started Runner is left running. Log routing is restored.
4. A failed start restores log routing and raises
   `openjiuwen_runner_start_failed`; an interpreter-shutdown hook makes a
   best-effort stop attempt for a leaked owned Runner.

Checkpointers are pooled separately by effective SQLite path and event loop:
concurrent harnesses share one engine/checkpointer, and the last release
disposes it. No database lock races were observed in the concurrent
shared-store test.

## Performance snapshot

Measured on 2026-12-26 on Windows, Python 3.13, openJiuwen `0.1.19`, against the
local fake OpenAI server (so provider latency is near zero):

- first harness open (includes lazy openJiuwen import and Runner/checkpointer
  start): about 10 s;
- first turn: about 380 ms; follow-up turns: median about 44 ms (range 41-53 ms
  over 11 follow-ups);
- token usage equals provider-reported usage exactly (8 tokens per plain fake
  turn); the rail and stream-mapping layers add no model calls or token usage.

These numbers are environment-specific; first-open cost is dominated by
openJiuwen's own import graph.

## Known limitations

- **Pause/resume** is not supported for the adapter's single-agent `ReActAgent`
  turns. openJiuwen 0.1.23 has pause support in `TeamRunner` for team runtimes,
  not for `ReActAgent` turns.
- **Budgets** are not advertised. `ReActAgent` has `max_iterations` and token
  usage, and the adapter exposes `max_tokens`, reasoning, and token usage, but
  there is no per-turn cost/token or USD budget contract.
- **Agent Skills**: local and GitHub-downloaded skills are supported via
  `config["skills"]` / `config["remote_skills"]`; openJiuwen `DeepAgent`
  `AgentTemplateSpec` templates remain not exposed because they target
  `DeepAgent`, not the adapter's `ReActAgent`.
- **Reasoning selection** is supported via `config["reasoning"]` and configured
  model `efforts` / `set_model(effort=...)`; the adapter forwards openJiuwen's
  `ReasoningConfig` and does not reimplement provider-specific wire mapping.
- **`context.workspace` is not forwarded** to openJiuwen; native tools/rails own
  their working directories. Read-only or missing workspace paths are neither
  created nor written and do not prevent a session from opening.
- **A read-only checkpoint store** can open SQLite read-only during startup;
  the first persistence write then surfaces as a structured
  `openjiuwen_runtime_error` failed turn instead of a crash (and `REQUIRE`
  validation still raises `CheckpointError` before startup).
- **Windows custom CA via `ssl_cert`** is unavailable in openJiuwen 0.1.x due to
  its `os.O_NOFOLLOW` loader; use `SSL_CERT_FILE`.
- **MCP servers use the global `Runner.resource_mgr`** with unique ids and tags;
  true per-session MCP isolation is not provided by the SDK.
- **Remote skill downloads** depend on `api.github.com` and openJiuwen's
  GitHub helper; on Windows its content URLs use backslash separators, so live
  remote downloads should be verified against GitHub. Tokens are redacted and
  never written to errors or config `repr`.
- **Session deletion** clears the current session's context/checkpoint rows and
  switches to a fresh native session id; it does not delete other sessions or
  the SQLite store file.
- **Normal tools are not approval-gated by default**; set
  `require_tool_approval=True` or add native rails to enforce approvals.
- **openJiuwen import-time logs** can appear if the application imports the SDK
  before opening a harness; call `OpenJiuwenLogging.apply(...)` first.
- **Agent templates** are not exposed; openJiuwen `AgentTemplateSpec` belongs to
  `DeepAgent` rather than the `ReActAgent` wrapped here.
- **`.db` suffix normalization** changes configured paths without a `.db`
  extension; use explicit `.db` paths if that matters.

## Testing

All tests use real openJiuwen code. No fake openJiuwen modules are used.

Test layout:

- `tests/integration/openjiuwen/test_openjiuwen_conformance.py` - the packaged
  `harnessdeck.testing.ALL_CHECKS` conformance suite run through
  `conformance_profile.py`;
- `tests/integration/openjiuwen/test_openjiuwen_harness.py` - core lifecycle,
  tools, MCP stdio, steering, abort, checkpoint resume, HTTP error mapping;
- `tests/integration/openjiuwen/controls/test_openjiuwen_features.py` - model
  switching/restore, configured efforts/reasoning forwarding and checkpoint
  restore, session deletion, request options and headers, approval gate
  allow/deny/fail-closed/exception/abort, allowlist, custom rails, async tools,
  tool exceptions, large results;
- `.../controls/test_openjiuwen_skills.py` - local skill directory/parent/SKILL.md
  registration, prompt injection, `read_file` exposure, cleanup, invalid paths;
  remote GitHub skill download (mocked GitHub API), token redaction, safe
  network failure;
- `.../controls/test_openjiuwen_interactions.py` - native permission allow/deny,
  fail-closed missing handler, ask-user handler/missing/abort, unsupported
  interrupts, follow-up recovery after interaction failure;
- `tests/integration/openjiuwen/hardening/test_openjiuwen_hardening.py` -
  provider error classification, checkpoint store trust/validation, Unicode
  paths, concurrent shared DB, proxy bypass, log routing and secret redaction,
  TLS modes, checkpointer disposal, cross-process resume;
- `.../hardening/test_openjiuwen_filesystem.py` - long Windows checkpoint paths,
  read-only/missing workspace behavior, read-only checkpoint store failures;
- `.../hardening/test_openjiuwen_mcp.py` - stdio process termination,
  partial-mount cleanup, handshake timeout, duplicate-name rejection, Streamable
  HTTP with bearer auth, wrong auth, unreachable server;
- `tests/integration/openjiuwen/test_openjiuwen_live.py` - opt-in live DeepSeek
  tests (including a tool-approval gate);
- `tests/unit/openjiuwen/test_openjiuwen_*.py` - config validation/redaction,
  checkpoint path/store helpers, Runner lease, logging rewrites.

The full offline suite passes on both openJiuwen `0.1.19` and `0.1.23.post1`;
mock, openJiuwen, the Claude fake-SDK profile, and the Codex fake app-server
profile all run the same 28 packaged conformance checks.

### Live tests (opt-in)

`tests/integration/openjiuwen/test_openjiuwen_live.py` runs only when these are
set:

```powershell
$env:OPENJIUWEN_MODEL_NAME = "deepseek-v4-flash"
$env:OPENJIUWEN_API_KEY = "sk-..."
$env:OPENJIUWEN_API_BASE = "https://api.deepseek.com"
python -m pytest tests\integration\openjiuwen\test_openjiuwen_live.py -q
```

Covered live: plain turn, native tool turn, tool approval gate, in-cycle
follow-up memory, graceful abort, and durable checkpoint resume across harness
cycles. Six live tests passed on both openJiuwen `0.1.19` and `0.1.23.post1`
with DeepSeek V4 Flash. Credentials are never stored in the repository.
