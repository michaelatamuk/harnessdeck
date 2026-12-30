# Writing a harness adapter

HarnessDeck uses Python **structural typing**: an adapter does not have to
inherit from `HarnessAdapter`; it only has to provide the same surface.
This document explains what the runtime checks, what it cannot check, and how
to add a new harness adapter.

## The two contracts

### `HarnessAdapter` — factory and capability card

`harnessdeck.core.protocols.harness_adapter.HarnessAdapter` is a `typing.Protocol`:

```python
@runtime_checkable
class HarnessAdapter(Protocol):
    @property
    def info(self) -> HarnessInfo: ...

    def create(self, config: Mapping[str, Any] | None = None) -> Harness: ...
```

An adapter class normally looks like this:

```python
from collections.abc import Mapping
from typing import Any

from harnessdeck.core import Capability, HarnessInfo
from harnessdeck.harnesses.foo.harness import FooHarness


class FooAdapter:
    info = HarnessInfo(
        name="foo",
        version="0.1.0",
        description="Foo agent harness adapter.",
        capabilities=frozenset({Capability.GRACEFUL_ABORT}),
    )

    def create(self, config: Mapping[str, Any] | None = None) -> FooHarness:
        return FooHarness(FooConfig.from_mapping(config))
```

`info` can be a class attribute or a property; `create` can be an instance
method or a static/class method. The registry calls `adapter_instance.create(config)`.

### `Harness` — the running cycle

`harnessdeck.core.protocols.harness.Harness` lists the full public lifecycle surface:
`info`, `state`, `native_session_id`, `start`, `stop`, `events`,
`turn_events`, `send`, `abort`, `pause`, `resume`, `export_checkpoint`,
`list_models`, and `set_model`.

You normally do **not** implement all of these yourself. Subclass
`harnessdeck.BaseHarness` (recommended) and implement its hooks:

```python
from harnessdeck import BaseHarness
from harnessdeck.runtime import ActiveTurn, Emit
from harnessdeck.core import HarnessContext, TurnResult, TurnStatus


class FooHarness(BaseHarness):
    info = FooAdapter.info

    async def _open(self, context: HarnessContext) -> str:
        """Open the native Foo session and return its native session id."""
        ...

    async def _run_turn(self, turn: ActiveTurn, emit: Emit) -> TurnResult:
        """Run one turn, emitting normalized events through emit()."""
        ...

    async def _close(self) -> None:
        """Release native resources. Optional; must tolerate partial startup."""
        ...

    # Optional hooks, only needed when the corresponding capability is declared:
    async def _steer(self, turn: ActiveTurn, content: HarnessInput) -> None: ...
    async def _abort(self, turn: ActiveTurn, mode: AbortMode) -> None: ...
    def _checkpoint_data(self) -> Mapping[str, Any]: ...
    async def _list_models(self) -> tuple[ModelOption, ...]: ...
    async def _apply_model(self, selection: ModelSelection) -> None: ...
```

`BaseHarness` is an `ABC`. Python itself refuses to instantiate a subclass
that does not implement the two abstract hooks `_open` and `_run_turn`:

```text
TypeError: Can't instantiate abstract class FooHarness without an implementation
for abstract methods '_open', '_run_turn'
```

`BaseHarness` then provides the public `Harness` methods: `start`, `stop`,
`send`, `events`, `turn_events`, `abort`, `pause`, `resume`,
`export_checkpoint`, `list_models`, and `set_model`.

You may implement `Harness` directly instead of subclassing `BaseHarness`.
In that case you own the entire lifecycle, event ordering, single-consumer
lease, follow-up turn queue, capability checks, and checkpoint metadata
yourself. The runtime checks that the object exposes the `Harness` surface, but
it cannot verify your behavior.

## How a new adapter is discovered

1. **Install or import the adapter package.** For an external package, declare
   an entry point:

   ```toml
   [project.entry-points."harnessdeck.harnesses"]
   foo = "harnessdeck_foo.adapter:FooAdapter"
   ```

   The entry point may resolve to a `FooAdapter` instance, a `FooAdapter`
   class with a zero-argument constructor, or a zero-argument factory returning
   an adapter.

2. **Runtime creates a registry.** `Runtime()` calls `default_registry()`,
   which:
   - registers built-in adapters (`mock`, `openjiuwen`, `openjiuwen-deep`, `openjiuwen-persistent`, `claude`, `codex`, `deepseek`, `acp`);
   - iterates entry points in the `harnessdeck.harnesses` group;
   - skips names already registered (built-ins win);
   - calls `HarnessRegistry.register(loaded_value)`.

3. **`register` constructs and validates the adapter surface.**
   - classes and factories are called with zero arguments;
   - the result must expose `.info` as a `HarnessInfo` instance;
   - the result must expose a callable `.create(config)` method;
   - the adapter is stored under `info.name`.

4. **Caller opens a harness.** `Runtime.open("foo", config={...})`:
   - looks up the adapter;
   - calls `FooAdapter.create(config)`;
   - checks the result exposes the `Harness` surface;
   - creates `HarnessContext` and calls `await harness.start(context)`.

5. **Caller drives the harness.** `send`, `abort`, `events`, `turn_events`,
   `export_checkpoint`, `set_model`, `stop` are then dispatched through the
   protocol.

For in-tree adapters, add `registry.register(FooAdapter())` in
`default_registry()` so they are available without packaging.

## What is enforced — and what is not

| Layer | What it checks | When it fails |
|---|---|---|
| Python structural typing / `Protocol` | Adapter has `info` and callable `create`; harness has the `Harness` surface | Registry/`Runtime.open` checks, and static type checkers |
| `HarnessRegistry.register` | Adapter construction; `.info` is a `HarnessInfo`; `.create` is callable; duplicate names | Registration/load |
| `Runtime.open` | `adapter.create()` returned an object exposing the `Harness` surface | Opening |
| `BaseHarness` ABC | Subclass implements `_open` and `_run_turn` | Instantiation |
| `mypy --strict` | Signatures and types in typed code | Development / CI |
| Contract and integration tests | Correct event ordering, single terminal event, abort, steering, checkpoint behavior, etc. | Tests |
| Capability checks | Unsupported operations raise `UnsupportedCapabilityError` | At call time |

**Not enforced automatically:**

- Python protocols do not validate argument types, return types, or behavior
  at runtime. A class can have an attribute named `create` with completely
  wrong semantics and still pass `hasattr`.
- An adapter that implements `Harness` directly can still violate event-ordering
  or cancellation rules unless you test it.
- Capability declarations are promises by the adapter; the runtime cannot prove
  that a declared `STEER` implementation is correct.

That is why `BaseHarness` and the conformance suite exist. A new adapter should
run the packaged conformance checks against a deterministic fake/server
environment before it is considered supported.

## Minimal checklist for a new adapter

1. Create `src/harnessdeck/harnesses/<name>/` with `__init__.py`,
   `adapter.py`, and (optionally) `harness.py`, `config.py`, `mapping.py`.
2. Define `FooAdapter` with `HarnessInfo` and `create(config)`.
3. Define `FooHarness(BaseHarness)` with `_open` and `_run_turn`; add optional
   hooks only for capabilities declared in `HarnessInfo`.
4. Validate configuration in `FooConfig.from_mapping`; raise
   `ConfigurationError` before startup when possible.
5. Emit normalized events through `emit(...)`; do not leak exceptions or
   credentials into events.
6. Register in `default_registry()` (in-tree) or publish the
   `harnessdeck.harnesses` entry point (external package).
7. Add unit tests for config, integration tests for real turn/tool/abort
   behavior, and a `ConformanceProfile` that passes `ALL_CHECKS`.
8. When an adapter grows past roughly six modules, group related modules into
   meaningful subpackages (like `mcp/`, `streaming/`, `support/` in
   openJiuwen) and re-export package-level API from each `__init__.py`.

If an adapter advertises `HOST_TOOLS` or `MCP_TOOLS`, consume the portable
`HarnessContext.tools` (`HostTool`) and `HarnessContext.mcp_servers`
(`McpServerSpec`) before or alongside adapter-specific native config objects.
This keeps `Runtime.open(..., tools=..., mcp_servers=...)` usable across
harnesses while native objects remain an explicit escape hatch.

Portable `skills` are composed into `HarnessContext.instructions` by the
runtime, so adapters need no skill-specific code — just honor
`context.instructions` as the system/developer prompt. Adapter-native skill
mechanisms stay opt-in through adapter config or turn input.

Optional example profile: add `<adapter>/example_profile.py` exposing
`scenario(name, **options) -> {"open_kwargs": {...}, "prompts": (...)}` if the
adapter should be selectable by the repository examples. The example scripts
load it through the adapter package, so adding a harness does not require
editing example scripts or shared helpers. See `examples/README.md`.

## Packaged conformance kit (`harnessdeck.testing`)

The contract suite is packaged so adapter authors do not copy it. Implement
`ConformanceProfile` and return a `ConformanceScenario` for each standard
scenario kind:

| Kind | Purpose |
|---|---|
| `plain` | plain text turn, plus optional follow-up prompt |
| `slow` | long-running turn used for lease, abort, and stop checks |
| `steer` | active turn plus steering prompt and expected marker |
| `failure` | prompt that must become a structured FAILED turn |
| `tool` / `tool_error` | portable `HostTool` success and failure |
| `approval` | portable tool gated by the host `ApprovalHandler` (adapter enables its own approval gate) |
| `user_input` | prompt that triggers the host `UserInputHandler` |
| `checkpoint_write` / `checkpoint_read` | checkpoint creation and resume/fallback prompts |
| `models` | configured model ids, default, target, and effort support |

Each `scenario(kind, **context_overrides)` returns the adapter, a
`HarnessContext` with overrides merged (for example `tools`, `approvals`,
`user_inputs`, `checkpoint`, `resume_policy`), the prompt, and expected textual
outcomes. Profiles backed by a blocking fake model server implement
`release_slow()`.

Run every check in one call:

```python
from harnessdeck.testing import ALL_CHECKS, run_conformance

report = await run_conformance(profile)
assert report.ok, report.failed
```

Or run individual checks from `harnessdeck.testing.checks`, or parameterize a
pytest test with `ALL_CHECKS`. Checks capability-gate optional areas and cover
protocol/lifecycle, single-consumer event lease, streaming turns, follow-up
serialization, steering, abort/stop, structured failures, portable tools,
approvals, user input, checkpoint ownership/resume, session deletion, configured
models and efforts, pause/resume when advertised, and unsupported-operation
errors. Shared
assertions (`collect_turn`, `terminal_of`, `assert_turn_invariants`, ...) live in
`harnessdeck.testing` too.

Reference profiles and executions:

- `tests/contract/mock_conformance_profile.py` +
  `tests/contract/test_conformance_mock.py`
- `tests/integration/openjiuwen/conformance_profile.py` +
  `tests/integration/openjiuwen/test_openjiuwen_conformance.py`

`tests/contract/test_harness_contract.py` additionally keeps mock-specific
behavioral tests (for example exact prompt commands and pause/resume), while
both adapters run the same packaged suite.

## Project conventions

- One primary class per module. Split helpers into meaningfully named files.
- Keep folders small: if a package grows past roughly six modules, split it
  into meaningful subpackages instead of adding more files to the same folder.
- Keep modules focused; prefer folders and sub-folders over growing a single
  file. The openJiuwen adapter is the reference layout:

  ```text
  harnesses/openjiuwen/
    adapter.py            # OpenJiuwenAdapter only
    harness.py            # OpenJiuwenHarness
    config.py             # OpenJiuwenConfig dataclass
    config_parser.py      # validation + OPENJIUWEN_* fallbacks
    metadata.py           # static capability card
    checkpoint/
      paths.py            # store path resolution + fingerprints
      store.py            # SQLite validation + disposal
      pool.py             # shared checkpointer/engine per store and event loop
    mcp/
      mcp_server.py       # OpenJiuwenMcpServer + parse_mcp_server
      mcp_registrar.py    # McpServerRegistrar
    streaming/
      turn_mapper.py      # OpenJiuwenTurnMapper
      turn_runner.py      # multi-round stream + interaction resumes
      turn_state.py       # OpenJiuwenTurnState
      interaction_request.py
      error_classifier.py
      rails/
        tool_stream_state.py
        tool_rail.py      # tool lifecycle rail factory
        policy_rail.py    # allowlist + host approval rail
    support/
      runner_lease.py     # OpenJiuwenRunnerLease
      sdk.py              # lazy SDK loader
      logging.py          # openJiuwen log routing snapshot/restore
      serialization.py    # JSON-safe helpers
      constants.py
  ```

- Core is similarly grouped into `enums/`, `errors/`, `models/`, `events/`,
  `interactions/`, and `protocols/` packages. The larger domains are further
  divided into subpackages (`core/events/output/`, `core/models/harness/`, ...)
  with one class per file. `__init__.py` files re-export the stable package API
  so callers import from the domain package rather than internal modules.
