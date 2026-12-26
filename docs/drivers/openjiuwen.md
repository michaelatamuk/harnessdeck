# openJiuwen driver

The `openjiuwen` driver wraps one openJiuwen `ReActAgent` per HarnessDeck
harness cycle. It uses the public Python SDK and imports it lazily, so
HarnessDeck itself remains dependency-free.

Verified with openJiuwen `0.1.19` and `0.1.23.post1`.

## Installation

```powershell
cd C:\workspace\openjiuwen-trc\harnessdeck
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[openjiuwen]"
```

The optional extra declares `openjiuwen>=0.1.19,<0.2`.

## Capabilities advertised today

| Capability | Status |
|---|---|
| `graceful_abort` | Yes — cancels the active agent stream and lets openJiuwen's cancellation hooks save context |
| `host_tools` | Yes — pass native openJiuwen tool objects through `config["tools"]` |
| `steer` | No |
| `pause_resume` | No |
| `checkpoint` / `persistent_session` | No — resume across harness cycles is not implemented |
| `mcp_tools` | No — planned |
| `model_selection` / `model_discovery` | No |
| `structured_output` / `budgets` | No |

Unsupported operations fail loudly through the common contract. In particular,
`ResumePolicy.REQUIRE` raises `CheckpointError` before a session is opened.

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
| `session_id` | No | Generated per harness cycle |
| `event_buffer_capacity` | No | `1024` |

Unknown keys, malformed values, or tool objects without `.card` are rejected
with `ConfigurationError` before startup.

`instructions` on the harness context is the primary system prompt. If it is
empty, `config["system_prompt"]` is used, then `"You are a helpful assistant."`.

## Streaming mapping

The driver consumes `openjiuwen.core.runner.Runner.run_agent_streaming(...)`
for each turn.

| openJiuwen stream item | HarnessDeck event |
|---|---|
| `llm_output` with `content` | `OutputEvent(DELTA, ANSWER)` |
| `llm_output` with `tool_calls` only | Ignored here; tool lifecycle is emitted by the driver rail |
| `llm_reasoning` with `content` | `OutputEvent(DELTA, REASONING)` |
| `llm_usage` | Accumulated into `UsageEvent` and the terminal `TurnResult.usage` |
| `harnessdeck.tool_call` | `ToolEvent(STARTED)` with tool name and parsed arguments |
| `harnessdeck.tool_result` | `ToolEvent(COMPLETED)` with the tool result |
| `harnessdeck.tool_error` | `ToolEvent(FAILED)` with a bounded error message |
| `answer` | Authoritative `output`, `result_type`, and `termination_reason` for the turn |
| `context.usage`, `tracer_*` | Ignored as SDK telemetry |
| Any other type | `RawEvent(provider="openjiuwen", name=type, data=json_safe(payload))` |

At the end of a successful turn the driver emits one `OutputEvent(FINAL)` with
the authoritative answer and returns a `TurnResult` with `finish_reason` taken
from openJiuwen's `termination_reason` (falling back to `end_turn`).

### Tool lifecycle rail

`ReActAgent` streams model text and usage but not a complete tool lifecycle.
The driver registers a small `AgentRail` on the agent that mirrors
`before_tool_call`, `after_tool_call`, and `on_tool_exception` into custom
session stream frames. These use openJiuwen's public rail hooks and
`session.write_stream(OutputSchema(...))`; no openJiuwen source is modified.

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
the exception type in `error.details`. The session returns to `IDLE` so later
turns can proceed.

### Known limitations

- **Host interactions are not wired yet.** OpenJiuwen can pause a turn for
  approval, ask-user, external tool calls, or workflow interactions. The driver
  currently reports those as `openjiuwen_interaction_required` instead of
  blocking for a host response.
- **No checkpoint/resume.** Conversation context lives in openJiuwen's
  process-local session state for the current harness cycle. Stopping the
  harness clears that session.
- **No steering or model switching mid-cycle.**
- **MCP servers are not mounted yet.** Native openJiuwen tools passed in
  `config["tools"]` work today.

## Runtime lifecycle and Runner leasing

openJiuwen's `Runner` is process-global. The driver uses a reference-counted
lease:

1. The first harness opened on the current event loop starts `Runner`.
2. Additional harnesses share that started Runner.
3. When the last harness closes, it calls `clear_session(session_id)` on its
   agent and stops the Runner if no other harness holds the lease.

Each harness gets its own generated `session_id` and its own `ReActAgent`
instance. Reusing one harness for multiple turns reuses its session context, so
follow-up turns see earlier conversation history.

## Testing

`tests/integration/test_openjiuwen_driver.py` runs a real openJiuwen ReActAgent
against `tests/integration/fake_openai.py`, a tiny local OpenAI-compatible
server. It exercises:

- text streaming and final answer
- system prompt propagation
- tool call and tool result lifecycle
- follow-up conversation context
- graceful abort while a slow model stream is active
- provider HTTP error mapping to a structured failed turn

The integration module is skipped automatically when `openjiuwen` is not
installed. Config validation and provider metadata tests in
`tests/unit/test_openjiuwen_config.py` always run.
