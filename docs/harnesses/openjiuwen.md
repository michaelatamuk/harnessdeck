# openJiuwen harness adapter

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

| Capability | Status |
|---|---|
| `steer` | Yes — pushes onto openJiuwen's native `_steering_queue`; the agent injects queued text as `[STEERING]` before its next model call |
| `graceful_abort` | Yes — cancels the active agent stream and lets openJiuwen cancellation hooks persist context |
| `checkpoint` / `persistent_session` | Yes — durable SQLite store injected per openJiuwen agent session |
| `host_tools` | Yes — native openJiuwen tool objects via `config["tools"]` |
| `mcp_tools` | Yes — portable stdio/streamable-http declarations or native `McpServerConfig` objects via `config["mcp_servers"]` |
| `pause_resume` | No |
| `model_selection` / `model_discovery` | No — model is fixed when the agent is created |
| `structured_output` / `budgets` | No — not part of the current core contract |

Unsupported operations fail loudly through the common contract.

## Configuration

| Key | Required | Default / environment fallback |
|---|---|---|
| `model_name` | Yes | `OPENJIUWEN_MODEL_NAME`, then `MODEL_NAME` |
| `model_provider` | No | `OpenAI` (env `OPENJIUWEN_MODEL_PROVIDER`, `MODEL_PROVIDER`) |
| `api_key` | Yes | `OPENJIUWEN_API_KEY`, `OPENAI_API_KEY`, `API_KEY` |
| `api_base` | Yes | `OPENJIUWEN_API_BASE`, `OPENAI_BASE_URL`, `API_BASE` |
| `verify_ssl` | No | `true`; env `LLM_SSL_VERIFY` |
| `max_iterations` | No | `5`; integer `1..100` |
| `system_prompt` | No | Used only when the host supplies no `instructions` |
| `tools` | No | Sequence of native openJiuwen tool objects exposing `.card` |
| `mcp_servers` | No | Sequence of portable MCP declarations or native `McpServerConfig` objects |
| `checkpoint_db_path` | No | `OPENJIUWEN_CHECKPOINT_DB`, else `~/.harnessdeck/openjiuwen/checkpoints.db` |
| `session_id` | No | Generated per harness, or restored from the checkpoint (advanced override) |
| `event_buffer_capacity` | No | `1024` |

Unknown keys, malformed values, or tool objects without `.card` are rejected
with `ConfigurationError` before startup.

`instructions` on the harness context is the primary system prompt. If it is
empty, `config["system_prompt"]` is used, then `"You are a helpful assistant."`.

## Native tools

Pass openJiuwen tool objects (for example `LocalFunction`) through
`config["tools"]`:

```python
config = {
    "model_name": "deepseek-v4-flash",
    "api_key": "...",
    "api_base": "https://api.deepseek.com",
    "tools": [add_tool],
    "max_iterations": 4,
}
```

The adapter registers each tool through `agent.ability_manager.add_ability(...)`.

## MCP servers

`config["mcp_servers"]` accepts two forms.

### Portable mapping — stdio

```python
{
    "name": "fixture",
    "transport": "stdio",
    "command": [sys.executable, "path/to/server.py"],
    "args": [],              # optional extra arguments
    "env": {"TOKEN": "..."}, # optional
    "cwd": ".",              # optional
    "timeout_s": 30,         # optional
}
```

### Portable mapping — Streamable HTTP

```python
{
    "name": "remote",
    "transport": "streamable-http",  # "http" is accepted as an alias
    "url": "https://example.com/mcp",
    "headers": {"Authorization": "Bearer ..."},
    "timeout_s": 30,
}
```

### Native openJiuwen config

Pass an openJiuwen `McpServerConfig` object directly; it is registered without
translation. This is the escape hatch for transports or settings not covered by
the portable mapping.

Each server is registered in `Runner.resource_mgr` with a unique `server_id`
and then attached to the agent through `ability_manager.add(server_config)`.
On stop the adapter removes the servers it registered. Portable stdio is
covered end-to-end by the integration test (a local FastMCP stdio server
invoked through a fake-model tool call); Streamable HTTP mapping is covered by
config-validation tests and uses openJiuwen's own HTTP client.

## Streaming mapping

Each turn creates an openJiuwen agent session:

```python
session = create_agent_session(
    session_id=session_id,
    card=agent.card,
    checkpointer=checkpointer,   # SQLite persistence checkpointer
)
await session.pre_run(inputs=inputs)
stream = agent.stream(inputs, session=session)
...
await session.post_run()
```

The streamed frames are mapped as follows:

| openJiuwen stream item | HarnessDeck event |
|---|---|
| `llm_output` with `content` | `OutputEvent(DELTA, ANSWER)` |
| `llm_output` with `tool_calls` only | Ignored here; tool lifecycle is emitted by the adapter rail |
| `llm_reasoning` with `content` | `OutputEvent(DELTA, REASONING)` |
| `llm_usage` | Accumulated into `UsageEvent` and the terminal `TurnResult.usage` |
| `harnessdeck.tool_call` | `ToolEvent(STARTED)` with tool name and parsed arguments |
| `harnessdeck.tool_result` | `ToolEvent(COMPLETED)` with the tool result |
| `harnessdeck.tool_error` | `ToolEvent(FAILED)` with a bounded error message |
| `answer` | Authoritative `output`, `result_type`, and `termination_reason` for the turn |
| `context.usage`, `tracer_*` | Ignored as SDK telemetry |
| Any other type | `RawEvent(harness="openjiuwen", name=type, data=json_safe(payload))` |

At the end of a successful turn the adapter emits one `OutputEvent(FINAL)` with
the authoritative answer and returns a `TurnResult` with `finish_reason` taken
from openJiuwen's `termination_reason` (usually `text_termination`).

### Tool lifecycle rail

`ReActAgent` streams model text and usage but not a complete tool lifecycle.
The adapter registers a small `AgentRail` that mirrors `before_tool_call`,
`after_tool_call`, and `on_tool_exception` into custom session frames using
`session.write_stream(OutputSchema(...))`. No openJiuwen source is modified.

## Checkpoint and resume

The adapter injects an openJiuwen persistence checkpointer into every agent
session:

- Store: SQLite via `CheckpointerConfig(type="persistence", conf={"db_type": "sqlite", "db_path": ...})`
- Default path: `~/.harnessdeck/openjiuwen/checkpoints.db`
- Override: `config["checkpoint_db_path"]` or `OPENJIUWEN_CHECKPOINT_DB`
- `:memory:` is accepted for deliberately ephemeral tests, but does not survive
  process restart.

A checkpoint carries the normal contract fields (`harness`, `harness_version`,
`agent_id`, `host_session_id`, `native_session_id`, `sequence`) plus:

```json
{
  "checkpoint_db_path": "C:\\Users\\...\\checkpoints.db",
  "checkpoint_store": "openjiuwen.persistence.sqlite"
}
```

Resume behavior:

- `ResumePolicy.NEW` ignores any supplied checkpoint and starts a new native
  session id.
- `ResumePolicy.REQUIRE` requires a checkpoint, validates harness/agent/host
  ownership, verifies the SQLite store exists, and reuses the native session
  id. A checkpoint created against a different explicit `checkpoint_db_path`
  is rejected with `CheckpointError`.
- `ResumePolicy.IF_AVAILABLE` resumes when a valid checkpoint is supplied and
  otherwise starts fresh.
- If no `checkpoint_db_path` is configured on resume, the adapter follows the
  path stored inside the checkpoint. This lets a new adapter instance or a
  new process resume from the same checkpoint JSON.
- The native agent card id is derived from the HarnessDeck `agent_id`, which is
  what lets openJiuwen's checkpointer key match across harness cycles.

On close the adapter does **not** call `agent.clear_session(...)`; the durable
checkpointer is the resume source for future cycles.

Integration coverage proves that a checkpoint created by one adapter instance
restores conversation history in a brand-new adapter instance. Live coverage
proves the same against a real model (`test_live_checkpoint_resume_across_harness_cycles`).

## Steering

`send(..., mode=STEER)` pushes the text onto the turn's `_steering_queue`.
openJiuwen drains that queue before its next model call, injecting the text as
a `[STEERING]` user message. If the current model call has already finished,
openJiuwen continues the ReAct loop while steering is pending. Steering text
that arrives after the final drain is discarded at turn finalization so it
cannot leak into the next turn.

## Result mapping and errors

| openJiuwen `result_type` | HarnessDeck outcome |
|---|---|
| `answer` or absent | `COMPLETED` |
| `cancelled` / `canceled` | `ABORTED` |
| `error` | `FAILED`, code `openjiuwen_turn_error` |
| `interrupt` / `interaction` / `external_tool_call_required` | `FAILED`, code `openjiuwen_interaction_required` |
| Unknown value | `FAILED`, code `openjiuwen_unexpected_result_type` |

Exceptions raised by the SDK during a turn are converted to `FAILED` with code
`openjiuwen_runtime_error`, a single-line message capped at 500 characters, and
the exception type in `error.details`. The session returns to `IDLE`.

## Known limitations

- **Host interactions are not wired.** OpenJiuwen can pause a ReAct turn for
  approvals, ask-user, external tool calls, or workflow interactions when a
  rail/tool triggers an interrupt. The adapter currently reports those as
  `openjiuwen_interaction_required` rather than blocking for a host response.
  Normal ReActAgent tool calls do not request approval by default.
- **No model discovery or switching mid-cycle.** The model is fixed when the
  `ReActAgent` is constructed.
- **openJiuwen writes runtime logs** under `./logs` relative to the process
  working directory. The repository ignores `logs/`.

## Runtime lifecycle and Runner leasing

openJiuwen's `Runner` is process-global and is used for tool/MCP resource
management. The adapter uses a reference-counted lease:

1. The first harness opened on the current event loop starts `Runner`.
2. Additional harnesses share that started Runner.
3. When the last harness closes, it stops the Runner if no other harness holds
   the lease.

Each harness gets its own generated `session_id`, `ReActAgent` instance, and
injected checkpointer object. Reusing one harness for multiple turns reuses its
session context, so follow-up turns see earlier conversation history.

## Testing

All tests use real openJiuwen code. No fake openJiuwen modules are used.

### Deterministic integration tests

`tests/integration/test_openjiuwen_harness.py` runs a real openJiuwen
`ReActAgent` against `tests/integration/fake_openai.py`, a local
OpenAI-compatible server, and `mcp_fixture_server.py`, a local FastMCP stdio
server. Covered:

- text streaming, final answer, usage, system prompt propagation
- native tool call and result lifecycle
- MCP stdio tool discovery/call/result lifecycle
- follow-up conversation context
- steering injected into an active turn
- graceful abort while a model stream is active, then follow-up
- durable checkpoint resume across a new adapter instance, wrong-store
  rejection, and REQUIRE-without-checkpoint failure
- harness HTTP error mapping to a structured failed turn

### Live tests (opt-in)

`tests/integration/test_openjiuwen_live.py` runs only when these are set:

```powershell
$env:OPENJIUWEN_MODEL_NAME = "deepseek-v4-flash"
$env:OPENJIUWEN_API_KEY = "sk-..."
$env:OPENJIUWEN_API_BASE = "https://api.deepseek.com"
python -m pytest tests\integration\test_openjiuwen_live.py -q
```

Covered live: plain turn, native tool turn, in-cycle follow-up memory, graceful
abort, and durable checkpoint resume across harness cycles. The suite was run
successfully against DeepSeek V4 Flash with both openJiuwen `0.1.19` and
`0.1.23.post1`. Credentials are never stored in the repository.
