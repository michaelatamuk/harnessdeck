# HarnessDeck examples

All examples use the same public `Runtime` API and the shared output helper in
`_support.py`, so they read the same way: a prompt line, streamed answer,
tool/approval lines, and a one-line result summary.

Run them from the repository root with the project virtual environment active.

| Example | Harness | Credentials | Shows |
|---|---|---|---|
| `mock_quickstart.py` | `mock` | none | streaming text, a tool call, and a follow-up turn |
| `mock_approvals.py` | `mock` | none | host approval allow and deny paths |
| `checkpoint_resume.py` | `mock` (default) or `openjiuwen` | none / `OPENJIUWEN_*` | checkpoint export and resume in a new harness cycle |
| `openjiuwen_quickstart.py` | `openjiuwen` | `OPENJIUWEN_*` | one real openJiuwen model turn |
| `openjiuwen_tool_agent.py` | `openjiuwen` | `OPENJIUWEN_*` | native tool call gated by a host approval handler |

## Run

```powershell
# No credentials
python examples/mock_quickstart.py
python examples/mock_approvals.py
python examples/checkpoint_resume.py

# Real openJiuwen (PowerShell)
$env:OPENJIUWEN_MODEL_NAME = "deepseek-v4-flash"
$env:OPENJIUWEN_API_KEY = "sk-..."
$env:OPENJIUWEN_API_BASE = "https://api.deepseek.com"
python examples/checkpoint_resume.py --harness openjiuwen
python examples/openjiuwen_quickstart.py
python examples/openjiuwen_tool_agent.py
```

The openJiuwen examples read credentials only from the environment; they do not
print or persist the API key. They require the optional extra:

```powershell
python -m pip install -e ".[openjiuwen]"
```

See `docs/harnesses/openjiuwen.md` and `docs/harnesses/mock.md` for the full
capability, configuration, approval, checkpoint, and MCP reference.
