<a id="top"></a>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.svg">
    <img src="docs/assets/banner-light.svg" alt="One Runtime API for Claude Code, Codex, DeepSeek, openJiuwen, and more. HarnessDeck is a Python control plane for agent harnesses." width="100%">
  </picture>
</p>

<p align="center">
  <strong>HarnessDeck is a Python control plane for agent harnesses.</strong><br>
  It wraps those native harnesses, plus any ACP v1 agent, behind one shared contract.<br>
  <sub>Build your application against that contract, then use supported harness capabilities through shared sessions, streaming events, host tools, MCP servers, approvals, and checkpoints.</sub>
</p>

<p align="center">
  <a href="https://github.com/michaelatamuk/harnessdeck/actions/workflows/ci.yml"><img src="https://github.com/michaelatamuk/harnessdeck/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-22C55E?style=flat-square" alt="License: MIT"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#how-it-works"><img src="https://img.shields.io/badge/core_dependencies-0-22C55E?style=flat-square" alt="Core dependencies: none"></a>
  <a href="#supported-harnesses"><img src="https://img.shields.io/badge/adapters-5-4F46E5?style=flat-square" alt="Adapters: 5"></a>
  <a href="#why-harnessdeck"><img src="https://img.shields.io/badge/conformance-28_checks-0891B2?style=flat-square" alt="Conformance checks: 28"></a>
  <a href="#project-status"><img src="https://img.shields.io/badge/status-alpha-F59E0B?style=flat-square" alt="Status: alpha"></a>
</p>

<p align="center">
  <a href="#why-harnessdeck">Why HarnessDeck?</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#supported-harnesses">Harnesses</a> ·
  <a href="#capabilities-at-a-glance">Capabilities</a> ·
  <a href="#examples">Examples</a> ·
  <a href="#documentation">Docs</a>
</p>

Built as an independent Python library and CLI, HarnessDeck sits between your application and the agent runtime. Each adapter wraps a native SDK, CLI, or protocol — keeping the harness's own models, tools, and authentication — and fails loudly when an operation isn't supported. It is not an agent framework or a model gateway.

**A good fit for:** multi-harness chat UIs · agent evaluation and benchmarking · coding-agent routers · IDE and desktop integrations · automated remediation and CI.

## Why HarnessDeck?

- **One host integration, any supported adapter.** Change `"codex"` to `"claude"`, `"deepseek"`, `"openjiuwen"`, or `"acp"` without changing the rest of your HarnessDeck code — for capabilities the target adapter supports.
- **Capabilities are explicit.** Every adapter publishes what it supports. Calling anything else raises `UnsupportedCapabilityError` — no hidden fallbacks, no silent degradation.
- **Native harnesses stay native.** HarnessDeck wraps the real SDK, CLI, or protocol. Claude Code, Codex, DeepSeek, openJiuwen, and ACP agents keep their own credentials, models, and tool ecosystems.
- **Human control is part of the contract.** Stream output, queue follow-ups, steer active turns, abort, approve tool calls, answer user questions, and resume later — wherever the adapter supports it.
- **Testable offline from day one.** A built-in deterministic test harness, fake vendor runtimes, and 28 conformance checks let you develop and test without credentials or network.

## How it works

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Diagram: your app calls HarnessDeck through Runtime and RuntimeSession; HarnessDeck normalizes streaming events, tools and MCP, approvals and input, and checkpoints across five adapters: claude, codex, deepseek, openjiuwen, and acp. A built-in mock harness covers offline testing." width="100%">
</p>

## Quick start

From a repository checkout with Python 3.11+:

```bash
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e .            # add ".[claude]", ".[deepseek]", or ".[openjiuwen]" when needed
```

With [Codex CLI installed and authenticated](docs/harnesses/codex.md) (no Python extra needed):

```python
import asyncio

from harnessdeck import Runtime


async def main() -> None:
    runtime = Runtime()
    async with await runtime.open("codex", workspace=".") as session:
        result = await session.run("Summarize this repository.")
        print(result.final_text)


asyncio.run(main())
```

Swap `"codex"` for `"claude"`, `"deepseek"`, `"openjiuwen"`, or `"acp"` after that adapter's setup. HarnessDeck code that uses shared capabilities stays the same; unsupported operations fail with a typed error.

```bash
hd harnesses                   # list registered adapters
hd capabilities codex          # see exactly what this harness supports
hd run --harness codex "Reply with exactly: hello harness"
```

Add `--json` to `hd run` for newline-delimited JSON events. `hdeck` and `python -m harnessdeck` are aliases for `hd`.

> [!TIP]
> **No model credentials yet?** `hd run --harness mock "hello harness"` runs the built-in deterministic test harness for a zero-setup smoke test. It is meant for tests, demos, and offline contract checks; real work runs on the adapters above.

## Supported harnesses

| Harness | Connects through | Needs | Highlights |
|:--|:--|:--|:--|
| [`claude`](docs/harnesses/claude.md) | Claude Code via official `claude-agent-sdk` | `.[claude]` | Structured output, budgets, hooks, host tools, MCP |
| [`codex`](docs/harnesses/codex.md) | Codex CLI via `codex app-server` JSON-RPC | Codex CLI 0.180.0+ | Steering, dynamic host tools, MCP, structured output |
| [`deepseek`](docs/harnesses/deepseek.md) | DeepSeek's DSH runtime via pinned SDK preview | `.[deepseek]` + `DSH_HOME` | Native DSH sessions, MCP, approvals, user questions |
| [`openjiuwen`](docs/harnesses/openjiuwen.md) | openJiuwen `ReActAgent` via Python SDK | `.[openjiuwen]` | Steering, Agent Skills, host tools, MCP, structured output, SQLite checkpoints |
| [`acp`](docs/harnesses/acp.md) | Any ACP v1 agent over stdio JSON-RPC | An ACP agent command | OpenCode and the ACP ecosystem; ACP v2 is rejected loudly |

Install an extra with `pip install -e ".[name]"`. Codex and ACP use their own CLI/agent installation and native authentication. The `deepseek` adapter wraps DeepSeek's DSH runtime using the pinned `deepseek-harness-sdk==0.3.0rc2` and requires an explicit DSH home.

> [!IMPORTANT]
> HarnessDeck never fakes a capability. If an adapter does not advertise an operation, calling it fails with a typed error instead of degrading silently. This is what makes the same workflow predictable across runtimes.

## Capabilities at a glance

Every adapter streams normalized events. The matrix shows what each HarnessDeck adapter currently exposes and guarantees — not the full feature set of the underlying harness:

| Capability | `claude` | `codex` | `deepseek` | `openjiuwen` | `acp` |
|:--|:--:|:--:|:--:|:--:|:--:|
| Checkpoint & resume | ✅ | ✅ | ✅ | ✅ | ◐ |
| Delete session | ✅ | ✅ | — | ✅ | ◐ |
| Mid-turn steer | — | ✅ | — | ✅ | — |
| Graceful abort | ✅ | ✅ | — | ✅ | ✅ |
| Force abort | ✅ | ✅ | — | — | — |
| Host tools | ✅ | ✅ | — | ✅ | — |
| MCP servers | ✅ | ✅ | ✅ | ✅ | ✅ |
| Tool approvals | ✅ | ✅ | ✅ | ✅ | ✅ |
| User input | — | ✅ | ✅ | ✅ | ✅ |
| Model selection | ✅ | ✅ | — | ✅ | — |
| Structured output | ✅ | ✅ | — | ✅ | — |
| Budgets & hooks | ✅ | — | — | — | — |

**Legend:** ✅ supported · ◐ agent-dependent · — not advertised.

- **`deepseek`** — approvals and user questions apply to native DSH flows; the preview exposes no graceful/force abort, session delete, host tools, or model switching.
- **`acp`** — resume and delete depend on the session capabilities the agent negotiates; approvals and form elicitation are agent-initiated; tools and model choice stay with the agent.

Run `hd capabilities <harness>` for the full card, including optional host services and requirements.

## Checkpoint. Close. Resume.

Export a checkpoint with `await session.export_checkpoint()`, close the session, then reopen the same native session in a new harness cycle with `Runtime.open(..., checkpoint=checkpoint, resume_policy="require")`. A failed resume fails loudly instead of silently starting fresh.

<p align="center">
  <img src="docs/assets/terminal.svg" alt="Real terminal transcript from the deepseek adapter: the agent stores COBALT-42, exports a checkpoint, resumes the same native session, and recalls COBALT-42." width="92%">
</p>

Recorded with `python examples/basics/checkpoint_resume.py --harness deepseek`: the second harness cycle resumes the same native session and recalls `COBALT-42`.

## Examples

Every example is harness-neutral: pass `--harness <name>`, and it skips features the selected adapter does not advertise.

| Area | What you will find |
|:--|:--|
| **Basics** | `quickstart.py` · `checkpoint_resume.py` · `host_tools.py` · `model_control.py` |
| **Human in the loop** | `approvals.py` · `user_input.py` · `turn_control.py` |
| **MCP** | `mcp_tools.py` · `mcp_add_server.py` |
| **Build an ACP agent** | [`examples/acp/minimal_agent.py`](examples/acp/minimal_agent.py) — a runnable ACP v1 server template |

```bash
python examples/basics/checkpoint_resume.py --harness deepseek
python examples/interactions/turn_control.py --harness codex
python examples/mcp/mcp_tools.py --harness openjiuwen
```

See [examples/README.md](examples/README.md) for every script, prerequisites, and adapter-specific notes.

## Documentation

| Guide | What you will find |
|:--|:--|
| [Architecture](docs/architecture.md) | Core contract, lifecycle, event ordering, checkpoint rules, and design principles |
| [Writing a harness adapter](docs/harness-adapters.md) | Adapter protocols, discovery, enforcement, and the packaged conformance kit |
| [Examples](examples/README.md) | Runnable scripts, prerequisites, and harness-specific notes |
| [Minimal ACP agent](examples/acp/README.md) | A runnable ACP v1 server template and its extension points |

**Harness guides:** [`claude`](docs/harnesses/claude.md) · [`codex`](docs/harnesses/codex.md) · [`deepseek`](docs/harnesses/deepseek.md) · [`openjiuwen`](docs/harnesses/openjiuwen.md) · [`acp`](docs/harnesses/acp.md)

## Project status

HarnessDeck is **v0.1 alpha** and not yet published to PyPI. Every adapter is covered by the deterministic offline suite and contract checks; opt-in live tests have passed for **openJiuwen**, **DeepSeek**, and **ACP with OpenCode 2.1.4**. Claude and Codex need their native credentials for live model turns. APIs may change before 1.0.

## License

MIT © 2026 HarnessDeck contributors. See [LICENSE](LICENSE).

<p align="center">
  <sub>One control deck. Any harness. · <a href="#top">Back to top ↑</a></sub>
</p>
