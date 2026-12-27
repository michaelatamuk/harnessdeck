# Minimal ACP agent template

`minimal_agent.py` is a small, runnable **ACP v1 agent** (server) for the
generic `acp` harness adapter. It is a template for building your own agent,
not a model-backed agent: it echoes the prompt in streamed `agent_message_chunk`
updates and honors `session/cancel`.

It implements the baseline surface HarnessDeck expects:

- `initialize` with `protocolVersion: 1`, `agentCapabilities`, `agentInfo`,
  `authMethods`
- `session/new` with `cwd` and `mcpServers` validation
- `session/prompt` streaming `session/update` notifications and returning
  `stopReason: "end_turn"` or `"cancelled"`
- `session/cancel` notification cancelling the active turn
- JSON-RPC errors `-32600`, `-32601`, `-32602`, `-32002`

It deliberately does not implement `session/resume`/`session/load`/`session/delete`,
MCP connections, permissions, elicitation, or filesystem callbacks, and
advertises no optional capabilities. For a fuller reference implementation,
see `tests/integration/fixtures/acp_fake/` (the deterministic agent used by the
ACP conformance and integration suites).

## Run it through HarnessDeck

From `packages/harnessdeck`, with the project virtual environment active:

```powershell
# Point the ACP example profile at the template agent (JSON argv array):
$env:ACP_COMMAND = '["python","examples/acp/minimal_agent.py"]'
python examples/basics/quickstart.py --harness acp
```

Or pass it directly with the Python API:

```python
import sys

from harnessdeck import Runtime


async def main() -> None:
    async with await Runtime().open(
        "acp",
        agent_name="minimal-acp-demo",
        workspace=".",
        config={"acp_command": (sys.executable, "examples/acp/minimal_agent.py")},
    ) as session:
        result = await session.run("hello acp")
        print(result.final_text)  # Hello from the minimal ACP agent: hello acp


asyncio.run(main())
```

## Test the template agent end to end

```powershell
.\.venv\Scripts\python.exe -m pytest tests\integration\acp\test_acp_example_agent.py -p no:logging -q
```

The opt-in live suite also works with the template as its agent command:

```powershell
$env:HARNESSDECK_ACP_LIVE = '1'
# Live tests launch the agent with a temporary workspace as cwd, so use
# absolute paths for the interpreter and script here.
$env:HARNESSDECK_ACP_LIVE_COMMAND = (ConvertTo-Json -InputObject @(
    (Resolve-Path '.\.venv\Scripts\python.exe').Path,
    (Resolve-Path 'examples\acp\minimal_agent.py').Path
) -Compress)
.\.venv\Scripts\python.exe -m pytest tests\integration\acp\test_acp_live.py -p no:logging -q
```

The plain-turn live test passes; the checkpoint-resume live test skips because
this template does not advertise `session/resume` or `loadSession`.

## Turning it into a real agent

1. Replace `_run_turn` with your model/tool loop.
2. Stream model text/thinking through `agent_message_chunk` /
   `agent_thought_chunk`, and report tool activity through `tool_call` /
   `tool_call_update` updates.
3. To ask the user for permission, send a `session/request_permission` request
   to the client and honor the returned outcome; to ask structured questions,
   use `elicitation/create` (`mode: "form"`). Check the `clientCapabilities`
   received in `initialize` first (`fs`, `elicitation.form`; plain ACP client
   callbacks are limited to what the client advertises).
4. To support HarnessDeck checkpoints, persist sessions on disk, advertise
   `sessionCapabilities.resume` (or `loadSession: true`), and implement
   `session/resume` (or `session/load` with history replay via `session/update`).
   Advertise `sessionCapabilities.delete` and implement `session/delete` if you
   want `delete_session()`.
5. To accept portable MCP servers, connect the `mcpServers` entries from
   `session/new` (stdio is baseline; advertise `mcpCapabilities.http` before
   accepting HTTP entries).
6. Never write logs to stdout; stdout is the JSON-RPC protocol stream. Send
   diagnostics to stderr.
