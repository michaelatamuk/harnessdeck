# HarnessDeck

**One control deck for every agent harness.**

HarnessDeck is an independent Python control plane for running different agent
harnesses behind one contract. A caller works with the same session, turn,
event, approval, and checkpoint concepts regardless of which driver executes
the work.

> **Status: v0.1.0 scaffold.** The core contract, shared supervisor, a complete
> deterministic `mock` driver, the reference contract suite, and the `hd` CLI
> are implemented. Real vendor drivers are the next milestone.

```
C:\workspace\openjiuwen-trc\harnessdeck
```

## Quick start (Windows, PowerShell)

```powershell
cd C:\workspace\openjiuwen-trc\harnessdeck
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"

hd drivers
hd capabilities mock
hd run --driver mock "hello harness"
hd run --driver mock --json "hello harness"

pytest
ruff check src tests
mypy src\harnessdeck
```

`hdeck` is an alias for `hd`; `python -m harnessdeck ...` works too.

## Python API

```python
import asyncio

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()  # registers the built-in mock driver

    async with await runtime.open(
        "mock",
        agent_name="demo",
        workspace=".",
    ) as session:
        result = await session.run("remember cobalt")
        print(result.final_text)          # Stored: cobalt
        checkpoint = await session.export_checkpoint()

    # Resume the same native session in a new harness cycle.
    async with await runtime.open(
        "mock",
        checkpoint=checkpoint,
        resume_policy="require",
    ) as resumed:
        result = await resumed.run("recall")
        print(result.final_text)          # Memory: cobalt


asyncio.run(main())
```

For streaming, use `send` plus `turn_events`:

```python
receipt = await session.send("hello harness")
async for envelope in session.turn_events(receipt.turn_id):
    print(envelope.payload)
```

## CLI

| Command | Purpose |
|---|---|
| `hd drivers` | List registered drivers |
| `hd capabilities [driver]` | Show protocol capabilities and host requirements |
| `hd run [--driver mock] [--json] [--approve-tools] <prompt>` | Run one turn |
| `hd --version` | Show version |

In human mode, answer text goes to stdout; tool and failure notices go to
stderr. `--json` emits one JSON event envelope per line on stdout.

## Mock driver command language

The mock driver is deterministic and never calls a model. It exists to exercise
the contract, CLI, and examples.

| Input | Behaviour |
|---|---|
| `hello` | Streams `Echo: hello` |
| `remember cobalt` / `recall` | Stores or reads session memory (survives checkpoints) |
| `slow 0.02 40` | Emits 40 timed chunks; supports `STEER` and abort |
| `tool:echo {"value": 7}` | Emits matching tool STARTED/COMPLETED events |
| `tool:guarded {"approval": true}` | Requests host approval; fails closed without a handler |
| `fail boom` | Produces a structured FAILED turn without killing the session |

## Core contract at a glance

- **Provider** (`HarnessProvider`): static `ProviderInfo` and `create(config)`.
- **Harness** (`Harness`): one single-agent cycle with `start`, `stop`, `send`,
  `abort`, `events`, `turn_events`, `export_checkpoint`, and optional pause,
  model discovery, and model selection.
- **State machine:** `NEW -> IDLE <-> RUNNING -> STOPPED` (plus `PAUSED` and
  `FAILED` reserved by the contract).
- **Turns:** `send` returns immediately with a `SendReceipt`. A turn emits one
  `STARTED` event, ordered output/tool/usage events, and exactly one terminal
  `FINISHED`, `ABORTED`, or `FAILED` event carrying a `TurnResult`.
- **Events:** one single-consumer, bounded, ordered stream. `turn_events()` is
  a finite convenience view over the same channel. Unknown provider payloads
  travel in `RawEvent`.
- **Approvals:** request/response callbacks are separate from observation
  events and fail closed when no handler is configured.
- **Checkpoints:** opaque, versioned, provider-owned resume tokens. Hosts store
  and return them; they never interpret provider state.

## Project layout

```text
src/harnessdeck/
  core/       # provider-independent contracts, events, errors, interactions
  runtime/    # BaseHarness supervisor, provider registry, Runtime facade
  drivers/    # built-in drivers; currently mock only
  cli/        # hd / hdeck
docs/
  architecture.md
  adr/0001-core-contract.md
tests/
  contract/   # executable conformance checks against the mock driver
  unit/       # event codec, registry/runtime, CLI, model selection
examples/
```

## Independence

HarnessDeck does not import or vendor openJiuwen, Claude, Codex, or DeepSeek
code. Its core has **no runtime dependencies outside the Python standard
library**. Vendor SDKs will be optional extras owned by each driver package.

## Roadmap

1. Add JSON-RPC/HTTP transport and a multi-session runtime service.
2. Add real drivers in this order: `openjiuwen`, `claude`, `codex`, `deepseek`.
3. Add a generic ACP driver for Gemini CLI, OpenCode, OpenHands, Goose, and peers.
4. Extend the contract with session `fork`, `list`, `delete`, budgets, and
   durable event replay.
5. Generalize the conformance suite into a reusable `harnessdeck.testing` kit
   with per-driver prompt profiles.

## License

Not selected yet. Add a `LICENSE` file before any external release.
