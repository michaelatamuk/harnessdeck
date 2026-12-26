# Claude harness adapter

The `claude` harness adapter wraps one Claude Agent SDK session per HarnessDeck
harness cycle. It imports `claude-agent-sdk` lazily, so HarnessDeck core stays
dependency-free.

Tested deterministically against a fake SDK boundary that uses the real Claude
SDK option/message dataclasses. Live tests are opt-in.

## Installation

```powershell
cd C:\workspace\openjiuwen-trc\harnessdeck
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[claude]"
```

The optional extra pins `claude-agent-sdk>=0.2.205,<0.3`. The wheel bundles the
Claude Code CLI (`2.1.358` at time of writing), so no global npm CLI is required.
A custom CLI can be selected with `config["cli_path"]`.

## Authentication

The adapter does not implement its own login flow:

- Claude Code CLI login/credentials are used by default; or
- set `ANTHROPIC_API_KEY` in the parent environment or in `config["env"]`.

Secrets are never written to checkpoints, events, or config `repr`. For an
isolated session store, set `config["claude_config_dir"]` (passed as
`CLAUDE_CONFIG_DIR`); that directory may need its own Claude login or an
API-key environment.

## Capabilities

| Capability / host service | Status |
|---|---|
| `steer` | No - not advertised |
| `graceful_abort` | Yes - `ClaudeSDKClient.interrupt()`, reconciled to one `ABORTED` terminal event |
| `force_abort` | Yes - disconnects the Claude client/CLI immediately and reconnects lazily on the next turn, resuming the same native session |
| `pause_resume` | No - not advertised |
| `checkpoint` / `persistent_session` | Yes - Claude session UUID; resume via `options.resume`; optional fork via `fork_session` |
| `delete_session` | Yes - removes the Claude transcript/subagent files and starts a fresh native session UUID |
| `host_tools` | Yes - portable `HostTool`s become an in-process SDK MCP server named `harnessdeck` |
| `mcp_tools` | Yes - portable stdio/Streamable HTTP `McpServerSpec`s map to Claude MCP configs; `timeout_s` (minimum 1 second) maps to the CLI per-server tool-call timeout `toolTimeoutMs`; per-server `cwd` is rejected |
| `model_selection` / `model_discovery` | Yes - `list_models()` reads Claude's initialize `models` catalog (`resolvedModel`, `displayName`, `supportedEffortLevels`) when `get_server_info()` returns it and falls back to configured `models`; `set_model(model=...)` uses `client.set_model`; `set_model(effort=...)` validates the model's efforts and reconnects the Claude client with the new session-level effort while resuming the same session |
| `structured_output` | Yes - `config["output_format"]` is passed to Claude; `ResultMessage.structured_output` becomes `TurnResult.structured_output` |
| `budgets` | Yes at session level - `config["max_budget_usd"]` and `config["task_budget"]` are passed to Claude |
| `hooks` | Yes - `config["hooks"]` maps event names to host callbacks; callbacks run in Claude and emit redacted `RawEvent(harness="claude", name="hook")` observations |
| Host `tool_approval` (optional) | Yes - `can_use_tool` maps to `ApprovalRequest`/`ApprovalResponse` and fails closed without a handler |
| Host `user_input` (optional) | No - not advertised |

Unsupported operations fail loudly through the common contract.

## Configuration

| Key | Default | Meaning |
|---|---|---|
| `cwd` | context workspace or `.` | Claude working directory |
| `cli_path` | bundled CLI | Path to a `claude` executable (`.exe` on Windows; `.cmd`/`.bat` are rejected by the SDK) |
| `settings` | none | Extra settings JSON path or inline JSON string passed to Claude |
| `setting_sources` | `[]` | Filesystem settings sources to load (`user`, `project`, `local`); default empty = isolated, does not load `~/.claude/settings.json` or project settings |
| `claude_config_dir` | none | Directory passed as `CLAUDE_CONFIG_DIR` for isolated Claude config/session storage |
| `env` | none | Extra environment variables for the Claude subprocess (redacted from `repr`) |
| `add_dirs` | `[]` | Additional absolute directories Claude may access |
| `system_prompt` | none | Fallback instructions when the host supplies no `instructions` |
| `system_prompt_mode` | `append` | `append` keeps Claude Code preset prompt and appends instructions; `replace` sends only instructions as a custom prompt |
| `model` | none | Primary model id; if omitted Claude uses its default |
| `fallback_model` | none | Fallback model id |
| `models` | `[model]` when `model` set | Optional configured model allowlist/fallback (`id`, `display_name`, optional `efforts`); live Claude initialize models take precedence for `list_models()`/`set_model()` when available |
| `effort` | none | Initial reasoning effort (`low`, `medium`, `high`, `xhigh`, `max`); dynamic changes use `set_model(effort=...)` with advertised (or configured) model efforts |
| `thinking` | none | `adaptive`, `enabled` with `budget_tokens`, or `disabled`; optional `display` |
| `max_turns` | none | Claude turn limit |
| `max_budget_usd` | none | Session USD budget passed to Claude |
| `task_budget` | none | `{"total": <positive int>}` task budget |
| `include_partial_messages` | `true` | Enables streamed text/reasoning delta events from Claude |
| `permission_mode` | `default` | Claude permission mode (`default`, `acceptEdits`, `plan`, `bypassPermissions`, `dontAsk`, `auto`) |
| `allowed_tools` | `[]` | Claude tool allowlist |
| `disallowed_tools` | `[]` | Claude tool denylist |
| `require_tool_approval` | `false` | When true, portable `HostTool` calls are not pre-approved and go through `can_use_tool` â†’ host `ApprovalHandler` |
| `mcp_servers` | `[]` | Portable MCP declarations; duplicate names rejected; see MCP limitations below |
| `skills` | none | `"all"` or sequence of skill names passed to Claude |
| `agents` | none | Native subagent definitions (description, prompt, tools, model, skills, memory, maxTurns, ...) converted to Claude `AgentDefinition`s |
| `hooks` | none | Mapping of hook event name to host callback sequence |
| `sandbox` | none | Mapping passed as Claude `SandboxSettings` |
| `output_format` | none | Mapping passed as Claude `output_format` (structured output schema) |
| `fork_session` | `false` | When resuming a checkpoint, fork to a new Claude session id |
| `continue_conversation` | `false` | Continue Claude's most recent conversation in `cwd`; cannot be combined with checkpoint resume, `session_id`, or `fork_session` |
| `session_id` | generated UUID | Explicit new-session UUID |
| `session_store` | none | Optional Claude SDK `SessionStore`-like object with async `append`/`load`; mirrors transcripts and backs resume/delete helpers; hidden from `repr` |
| `session_store_flush` | `batched` | `batched` or `eager` flush mode for `session_store` |
| `event_buffer_capacity` | `1024` | Bounded event channel capacity |

Unknown keys and malformed values raise `ConfigurationError` before startup.

## Tools and approvals

- Portable `HostTool`s are registered as an in-process Claude SDK MCP server
  named `harnessdeck` (`mcp__harnessdeck__<tool>`).
- When `require_tool_approval` is false (default), those HostTool names are
  added to `allowed_tools`, so host tools run without prompting like other
  adapters' default tools. Built-in Claude tools remain governed by Claude
  permission settings.
- When `require_tool_approval` is true, HostTool names are not pre-approved;
  Claude permission requests reach `can_use_tool`, which calls the host
  `ApprovalHandler`. Missing handler, handler error, denial, and abort are
  mapped to `PermissionResultDeny` (`approval denied: ...`), fail-closed.
- Tool events expose normalized names (`add`, not `mcp__harnessdeck__add`) and
  matching `STARTED` â†’ `COMPLETED`/`FAILED` phases. Handler errors become
  failed tool events and do not kill the turn.
- Portable MCP declarations map as follows: stdio â†’ Claude `stdio` config
  (`command` + `args` + `env`), Streamable HTTP â†’ Claude `http` config (`url` +
  `headers`). `timeout_s` maps to Claude CLI's per-server tool-call timeout
  (`toolTimeoutMs`, minimum 1 second) for either transport. Claude stdio config
  does not honor a per-server `cwd` (the CLI ignores it and launches in the
  session cwd), so `cwd` is rejected rather than silently ignored. The server
  name `harnessdeck` is reserved for portable HostTools.

## Sessions, checkpoints, and deletion

- A new session gets a generated UUID passed as `options.session_id`; resume
  passes the checkpoint's `native_session_id` as `options.resume`.
- `ResumePolicy.NEW` ignores a supplied checkpoint; `REQUIRE` raises
  `CheckpointError` when the session is missing or no native id exists;
  `IF_AVAILABLE` falls back to a fresh session when `get_session_info` reports
  the Claude session missing.
- `fork_session=True` with a checkpoint resumes the source and starts a new
  Claude session UUID; checkpoint data records `model` and optional `effort`
  only (no paths or secrets). Both are restored on resume/fork when config
  leaves them unset; explicit config values win.
- When `session_store` is configured, resume validation uses
  `get_session_info_from_store` and deletion calls `delete_session_via_store`
  in addition to removing local Claude transcript files.
- `delete_session()` requires an `IDLE` started harness, deletes the saved
  Claude session transcript/subagent files (and store copy), clears
  `export_checkpoint()`, and allocates a fresh native session UUID. Old
  checkpoints for the deleted session fail `REQUIRE` validation. The harness
  reconnects lazily on the next turn.

## Event mapping

| Claude message/event | HarnessDeck event |
|---|---|
| `StreamEvent` `text_delta` | `OutputEvent(DELTA, ANSWER)` |
| `StreamEvent` `thinking_delta` | `OutputEvent(DELTA, REASONING)` |
| `AssistantMessage` `TextBlock` (no streamed delta yet) | fallback answer delta |
| `AssistantMessage` `ThinkingBlock` (no streamed delta yet) | fallback reasoning delta |
| `AssistantMessage` `ToolUseBlock` | `ToolEvent(STARTED)` |
| `UserMessage`/`AssistantMessage` `ToolResultBlock` | `ToolEvent(COMPLETED/FAILED)` |
| `SystemMessage` | `RawEvent(harness="claude", name="system.<subtype>")` with minimal metadata |
| `ResultMessage` | authoritative final text, usage/cost, structured output, terminal `TurnResult` |
| Host hook callbacks | `RawEvent(harness="claude", name="hook", data={event, tool_use_id})` |
| Unknown message | `RawEvent(harness="claude", name=<type>)` |

`ResultMessage.usage` and `total_cost_usd` populate `Usage` (`cost_micros` in
USD micros); metadata includes model, subtype, session id, turn count, cost,
stop/terminal reason, permission denial count, and configured effort.

## Errors

Safe codes include `claude_budget_exceeded`, `claude_max_turns`,
`claude_auth_error` (401/403 or auth error text), `claude_rate_limited`
(429, retryable), `claude_provider_unavailable` (5xx/timeouts, retryable),
`claude_cli_not_found`, `claude_connection_error`, `claude_process_error`,
`claude_protocol_error`, `claude_session_unavailable`, and `claude_error`.
Messages are bounded and redact `sk-ant-...`/API-key/token patterns.

## Examples

`src/harnessdeck/harnesses/claude/example_profile.py` makes the generic
examples work with `--harness claude`. Prerequisites:

```powershell
python -m pip install -e ".[claude]"
# authenticate Claude Code CLI, or set ANTHROPIC_API_KEY
python examples/basics/quickstart.py --harness claude
```

Optional example variables: `CLAUDE_MODEL` (also required by
`examples/basics/model_control.py`), `CLAUDE_ALT_MODEL` (optional second model
for switching), and `CLAUDE_CONFIG_DIR`. The `user_input` example is unsupported
because Claude's adapter does not advertise `USER_INPUT`.

## Testing

- `tests/unit/claude/test_claude_config.py` and
  `test_claude_config_invalid.py` - metadata/capability card, valid config,
  secret redaction, and invalid config cases without importing the SDK.
- `tests/integration/claude/test_claude_conformance.py` - the packaged
  `harnessdeck.testing.ALL_CHECKS` 28-check suite against the deterministic fake
  SDK.
- `tests/integration/claude/test_claude_options.py` - option forwarding,
  settings isolation, system prompt modes, MCP/HostTool validation.
- `.../test_claude_features.py` - tool lifecycle, approval routing, structured
  output, thinking deltas, hooks, result error classification.
- `.../test_claude_sessions.py` - resume/fork/delete and model selection.
- `.../test_claude_live.py` and `test_claude_live_controls.py` - opt-in live
  tests gated by `HARNESSDECK_CLAUDE_LIVE=1` (plain turn, HostTool, follow-up,
  resume/fork/delete, graceful/force abort, approval allow/deny).

**Live validation passed (2026-12-26):** all 5 Claude live tests passed on
macOS arm64 (Python 3.12.2, `claude-agent-sdk` 0.2.205) using a native Claude
Code login through `scripts/live_validate.py --harness all`. An initial run
failed only the fork step because the test reused the checkpoint with a
different `host_session_id`; the test was fixed to reuse the checkpoint owner
id (`4d3baf2`), and the rerun passed 5/5. The non-approval test emits a harmless
`CanUseToolShadowedWarning`; approval allow/deny passed.

Full offline suite passes on openJiuwen `0.1.19` and `0.1.23.post1` plus the
Claude fake-SDK and Codex fake app-server suites: **822 passed, 7 skipped**
(opt-in live modules).

## Known limitations

- **Single-agent session:** Claude native subagents (`agents`) are passed
  through as Claude definitions; their events are not mapped to a portable
  team/subagent contract.
- **No steering, pause/resume, or user input** are advertised.
- **Model discovery depends on CLI initialize info:** `list_models()` uses
  `get_server_info()["models"]` when the CLI returns a non-empty catalog
  (normalized to `resolvedModel` ids) and otherwise falls back to configured
  `models`. `set_model(effort=...)` requires the target model to advertise that
  effort (live or configured); changing effort reconnects the Claude client
  while resuming the same session.
- **MCP config limits:** per-server `cwd` is rejected (CLI ignores it); per-server
  `timeout_s` is supported as a tool-call timeout only (`toolTimeoutMs`, >= 1s),
  not a startup timeout.
- **Custom `session_store`** is passed through to Claude and used for
  store-backed resume/delete; Claude still writes its local mirror under
  `CLAUDE_CONFIG_DIR`.
- **Windows CLI `cli_path`:** `.cmd`/`.bat` shims are rejected by the SDK; use
  `claude.exe` or the bundled CLI.
- **Live model access is opt-in** and is not part of the offline suite; it
  requires native Claude Code auth or `ANTHROPIC_API_KEY` (see
  [live-validation.md](../live-validation.md)). A smoke call with an
  invalid/unauthorized key still exercised bundled CLI startup and safely
  classified the provider 403.
