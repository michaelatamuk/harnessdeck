# HarnessDeck examples

Every example is **harness-neutral** at the top level. Each accepts
`--harness mock` (default) or `--harness openjiuwen`; set
`HARNESSDECK_EXAMPLE_HARNESS` to change the default. Mock needs no credentials.
openJiuwen needs the optional extra and `OPENJIUWEN_*` credentials.

Run them from the repository root with the project virtual environment active.

| Example | Shows |
|---|---|
| `quickstart.py` | one streamed turn through `Runtime.open` + `send`/`turn_events` |
| `checkpoint_resume.py` | export a checkpoint, resume the same native session with `resume_policy="require"` |
| `tools.py` | one portable `HostTool` (`add`) passed through `Runtime.open(tools=...)` to either harness |
| `approvals.py` | host `ApprovalHandler` allow and deny paths around one portable `HostTool` (`deploy`) |
| `user_input.py` | host `UserInputHandler` answering a question |
| `models.py` | `list_models()` and `set_model()` |
| `mcp_tools.py` | portable `McpServerSpec` via `Runtime.open(mcp_servers=...)`; discovers harnesses advertising `Capability.MCP_TOOLS` and offers only those (currently `openjiuwen`); starts the shared stdio server under `examples/servers/` |

## How harness differences are hidden

The example scripts contain **no harness-specific branches**. Each script calls
a scenario function from `common/profiles.py`, which returns `Runtime.open`
keyword arguments plus prompts:

```python
scenario = tools_scenario(args.harness)
async with await runtime.open(args.harness, agent_name="tools-demo", **scenario.open_kwargs) as session:
    ...
```

`common/profiles.py` is the single place where per-harness setup lives:
credentials/model config (`OPENJIUWEN_*`), default prompts, and the native
openJiuwen rail required when openJiuwen must ask the host user a question.
There are no vendor-named helper files under `common/`.

Shared helpers:

- `common/harnesses.py` - `--harness` arguments, including capability-filtered choices.
- `common/profiles.py` - per-harness setup profiles for each example.
- `common/rendering.py` - uniform event transcript printer.
- `common/tools.py` - portable `HostTool` factories (`add`, `deploy`, `record_color`).
- `servers/mcp_add_server.py` - generic stdio MCP server used by `mcp_tools.py`.

Native openJiuwen-specific integration (raw `LocalFunction` tools and native
`AgentRail` interrupts) is documented in `docs/harnesses/openjiuwen.md` rather
than shown as examples, so `examples/` stays generic.

## Run

```powershell
# Mock / general (no credentials)
python examples/quickstart.py
python examples/checkpoint_resume.py
python examples/tools.py
python examples/approvals.py
python examples/user_input.py
python examples/models.py

# Real openJiuwen (PowerShell)
$env:OPENJIUWEN_MODEL_NAME = "deepseek-v4-flash"
$env:OPENJIUWEN_API_KEY = "sk-..."
$env:OPENJIUWEN_API_BASE = "https://api.deepseek.com"

python examples/quickstart.py --harness openjiuwen
python examples/checkpoint_resume.py --harness openjiuwen
python examples/tools.py --harness openjiuwen
python examples/approvals.py --harness openjiuwen
python examples/user_input.py --harness openjiuwen
$env:OPENJIUWEN_ALT_MODEL = "deepseek-v4-pro"   # optional, for models.py switching
python examples/models.py --harness openjiuwen
python examples/mcp_tools.py                    # auto-selects an MCP-capable harness
```

The examples read credentials only from the environment and never print or
persist the API key. They require the optional extra:

```powershell
python -m pip install -e ".[openjiuwen]"
```

See `docs/harnesses/openjiuwen.md` and `docs/harnesses/mock.md` for the full
capability, configuration, approval, checkpoint, and MCP reference.
