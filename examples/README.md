# HarnessDeck examples

Examples are split into **general** examples that teach the shared `Runtime`
API and **harness-specific** examples for features that only one adapter
exposes.

All examples share `common/rendering.py` for identical output: prompt line,
streamed answer, tool/approval/user-input notices, and a one-line result
summary. Run them from the repository root with the project virtual environment
active.

## General examples

Each accepts `--harness mock` (default) or `--harness openjiuwen`; set
`HARNESSDECK_EXAMPLE_HARNESS` to change the default. Mock needs no credentials.
openJiuwen needs the optional extra and `OPENJIUWEN_*` credentials.

| Example | Shows |
|---|---|
| `quickstart.py` | one streamed turn through `Runtime.open` + `send`/`turn_events` |
| `checkpoint_resume.py` | export a checkpoint, resume the same native session with `resume_policy="require"` |
| `tools.py` | one portable `HostTool` (`add`) passed through `Runtime.open(tools=...)` to either harness |
| `approvals.py` | `ApprovalHandler` allow and deny paths using the same portable `HostTool` (`deploy`) for both harnesses; openJiuwen adds its `require_tool_approval` gate, mock uses its tool DSL prompt |
| `user_input.py` | `UserInputHandler` answering a question with a portable `record_color` `HostTool` where needed (mock `ask:` prompt or native openJiuwen `ask_user` interrupt rail) |
| `models.py` | `list_models()` and `set_model()` (mock's two models or openJiuwen `models` config) |
| `mcp_tools.py` | capability-driven MCP example: discovers harnesses advertising `Capability.MCP_TOOLS` and offers only those (currently `openjiuwen`); passes one portable `McpServerSpec` through `Runtime.open(mcp_servers=...)` and starts the shared stdio server under `examples/servers/` |

Harness setup branches only for what genuinely differs today: credentials/model
configuration, the openJiuwen system prompt, or whether a native user-input
rail is needed. Tools and MCP servers use the shared `HostTool` /
`McpServerSpec` contract via `Runtime.open(tools=..., mcp_servers=...)` and are
declared once. Everything after `Runtime.open` is harness-neutral. Shared
helpers in `common/`:

- `harnesses.py` - `--harness` arguments (including capability-filtered choices), openJiuwen environment config, model ids.
- `tools.py` - portable `HostTool` factories (`add`, `deploy`, `record_color`).
- `openjiuwen_tools.py` - native openJiuwen tool/rail/logging helpers used by
  openJiuwen-specific paths.
- `openjiuwen_rails.py` - module-level picklable native rails and ask-user request model.
- `rendering.py` - uniform event transcript printer.

To add another harness to the general examples, extend `HARNESS_CHOICES` and
add its profile branch; the Runtime workflow stays identical.

## Harness-specific examples: openJiuwen

These live under `examples/openjiuwen/` because they build native openJiuwen
SDK objects or adapter-specific configuration.

| Example | Shows |
|---|---|
| `native_tools.py` | native openJiuwen `LocalFunction`/`ToolCard` tool, `allowed_tools`, and host approval gate |
| `native_interrupts.py` | a native `AgentRail` raising a permission interrupt around a portable `HostTool` (`deploy`), mapped to `ApprovalHandler` and resumed in the same turn |

Shared runnable helpers that are not adapter code live in their own folders:
`examples/common/` (Python helpers used by examples) and `examples/servers/`
(generic MCP demo servers that any adapter's MCP example can launch).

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

python examples/openjiuwen/native_tools.py
python examples/openjiuwen/native_interrupts.py
```

The examples read credentials only from the environment and never print or
persist the API key. They require the optional extra:

```powershell
python -m pip install -e ".[openjiuwen]"
```

See `docs/harnesses/openjiuwen.md` and `docs/harnesses/mock.md` for the full
capability, configuration, approval, checkpoint, and MCP reference.
