# HarnessDeck examples

Every example is **harness-neutral** and grouped by capability. Each accepts
`--harness mock` (default) or `--harness openjiuwen`; available harness names
come from the runtime registry. Set `HARNESSDECK_EXAMPLE_HARNESS` to change the
default. Mock needs no credentials; openJiuwen needs the optional extra and
`OPENJIUWEN_*` credentials.

Run them from the repository root with the project virtual environment active.

## Layout

```text
examples/
  README.md
  _shared/                      # generic helpers reused by all examples
    __init__.py
    cli.py                      # --harness arguments + adapter profile loader
    rendering.py                # uniform streamed transcript
    tools.py                    # portable HostTool demo factories
  basics/                       # core Runtime API
    quickstart.py               # first streamed turn
    host_tools.py               # portable HostTool via Runtime.open(tools=...)
    model_control.py            # list_models() and set_model()
    checkpoint_resume.py        # checkpoint export + resume in a new cycle
  interactions/                 # host interactions, human in the loop
    approvals.py                # ApprovalHandler allow / deny
    user_input.py               # UserInputHandler question + answer
  mcp/                          # Model Context Protocol
    mcp_tools.py                # portable McpServerSpec via Runtime.open(mcp_servers=...)
    mcp_add_server.py           # generic stdio MCP demo server used by mcp_tools.py
```

Every folder has at least two files; shared helpers live in `_shared/` and
contain no harness names. Each example script only does the common workflow:
create `Runtime`, load a scenario, call `Runtime.open`, and stream output.

## Where harness differences live

Harness-specific setup is owned by each adapter in an optional
`example_profile.py` module:

```text
src/harnessdeck/harnesses/mock/example_profile.py
src/harnessdeck/harnesses/openjiuwen/example_profile.py
```

`_shared.cli.load_scenario(runtime, harness, name, **options)` loads that module
and calls `scenario(name, **options)`; the returned `open_kwargs` are passed to
`Runtime.open`. Profiles own credentials/model config, default prompts, and any
native helper one harness needs (for example the openJiuwen ask-user rail).

## Adding a new harness

1. Implement the adapter under `src/harnessdeck/harnesses/<name>/` and register
   it (built-in registry or entry point).
2. Optionally add `<name>/example_profile.py` with `scenario(name, **options)`
   returning `{"open_kwargs": {...}, "prompts": (...)}` for the workflows that
   harness supports.
3. **No example script, shared helper, or README path needs editing.** The
   harness appears in `--harness` choices automatically, and capability-filtered
   examples such as `mcp/mcp_tools.py` include it only when its `HarnessInfo`
   advertises the needed capability.

## Run

```powershell
# Mock / general (no credentials)
python examples/basics/quickstart.py
python examples/basics/host_tools.py
python examples/basics/model_control.py
python examples/basics/checkpoint_resume.py
python examples/interactions/approvals.py
python examples/interactions/user_input.py

# Real openJiuwen (PowerShell)
$env:OPENJIUWEN_MODEL_NAME = "deepseek-v4-flash"
$env:OPENJIUWEN_API_KEY = "sk-..."
$env:OPENJIUWEN_API_BASE = "https://api.deepseek.com"

python examples/basics/quickstart.py --harness openjiuwen
python examples/basics/host_tools.py --harness openjiuwen
$env:OPENJIUWEN_ALT_MODEL = "deepseek-v4-pro"   # optional, for model_control.py switching
python examples/basics/model_control.py --harness openjiuwen
python examples/basics/checkpoint_resume.py --harness openjiuwen
python examples/interactions/approvals.py --harness openjiuwen
python examples/interactions/user_input.py --harness openjiuwen
python examples/mcp/mcp_tools.py                # auto-selects an MCP-capable harness
```

The examples read credentials only from the environment and never print or
persist the API key. They require the optional extra:

```powershell
python -m pip install -e ".[openjiuwen]"
```

See `docs/harnesses/openjiuwen.md` and `docs/harnesses/mock.md` for the full
capability, configuration, approval, checkpoint, and MCP reference.
