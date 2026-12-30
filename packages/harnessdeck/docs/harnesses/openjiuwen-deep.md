# openJiuwen DeepAgent harness adapter (`openjiuwen-deep`)

The `openjiuwen-deep` harness wraps one openJiuwen `DeepAgent` per HarnessDeck harness
cycle. Use it for one autonomous multi-step run where you want DeepAgent's full agent
runtime (workspace, built-in tools, subagents/rails when configured) rather than the
lighter single-run `openjiuwen` ReActAgent adapter. For long-lived sessions use the
planned `openjiuwen-persistent` variant; see
[the harness variants plan](../plan-openjiuwen-harness-variants.md).

## Installation and authentication

Same optional dependency and credentials as the `openjiuwen` adapter:

```bash
python -m pip install -e "packages/harnessdeck[openjiuwen]"
```

`openjiuwen-deep` is selected by harness name `"openjiuwen-deep"`. It requires an
openJiuwen version that exposes `openjiuwen.harness.factory.create_deep_agent` and
`openjiuwen.harness.deep_agent.DeepAgent`.

## Capabilities

| Capability / host service | Status |
|---|---|
| `steer` | No - DeepAgent single-round mode does not consume the adapter steering queue yet |
| `graceful_abort` | Yes - active turn stream is cancelled/closed and settles as `ABORTED` |
| `checkpoint` / `persistent_session` | Yes - durable SQLite checkpointer shared by adapters on the same path, validated on resume |
| `delete_session` | Yes - clears DeepAgent context engine state and persisted checkpoint state |
| `host_tools` | Yes - portable `HostTool`s and native openJiuwen tools via `agent.ability_manager` |
| `mcp_tools` | Yes - portable/native MCP declarations via the openJiuwen MCP registrar |
| `structured_output` | Yes - same reserved native tool + rails as the `openjiuwen` adapter |
| `model_selection` / `model_discovery` | No - first release uses the configured model only |
| Host `tool_approval` (optional) | Yes - `require_tool_approval` and native openJiuwen permission interrupts |
| Host `user_input` (optional) | Yes - native openJiuwen `ask_user` interrupts |

Unsupported operations fail loudly through the common contract.

## Configuration

`openjiuwen-deep` accepts the same configuration keys, environment fallbacks
(`OPENJIUWEN_*`), tools, MCP declarations, skills, rails, prompt/instructions handling,
and checkpoint settings as the `openjiuwen` adapter. See
[openJiuwen harness adapter](openjiuwen.md#configuration).

Differences:

- `context.workspace` is passed to `DeepAgent` as its workspace (with
  `restrict_to_work_dir=True`). DeepAgent may create its workspace metadata directories
  there.
- DeepAgent's own runtime features (task loop, subagents, additional built-in tools,
  security/anomaly rails) follow openJiuwen's DeepAgent defaults. They are not mapped to
  portable HarnessDeck team/subagent events yet.
- Model switching and mid-turn steering are not advertised in this first release.

## Testing

- Deterministic unit tests cover adapter metadata and loading.
- Integration tests run a real openJiuwen `DeepAgent` against the fake OpenAI-compatible
  server in this repository: plain turn, native tool turn, approval-gated tool turn,
  graceful abort, checkpoint resume, and session delete.
- **Live validation passed (2026-12-30):** 3/3 opt-in live tests passed with
  `deepseek-v4-flash` over an OpenAI-compatible endpoint: plain turn, native `add` tool
  turn, and checkpoint resume across adapter instances. The live tests are opt-in
  (`OPENJIUWEN_MODEL_NAME`, `OPENJIUWEN_API_KEY`, `OPENJIUWEN_API_BASE`) and skipped in
  CI without credentials.

## Relation to `openjiuwen-persistent`

`openjiuwen-persistent` is the host-backed long-lived session variant built on
`PersistentAgent` with a SQLite host store; see
[openjiuwen-persistent.md](openjiuwen-persistent.md).
