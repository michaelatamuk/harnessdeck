# ADR 0003: Layer boundary — harness control plane below orchestration layers

- **Status:** accepted
- **Date:** 2026-12-30
- **Product:** HarnessDeck (`C:\workspace\openjiuwen-trc\harnessdeck`)

## Context

HarnessDeck sits in the same middle execution/control layer as other host-execution
runtimes and agent platforms: it connects a caller to agent runtimes and exposes
sessions, turns, events, tools, approvals, and checkpoints. Higher layers may add
task queues, workflows, bot UX, channels, memory, or multi-tenant operations.

Without an explicit boundary, scope creeps in two directions: HarnessDeck starts
reimplementing the agent loop or platform features it should delegate, or a higher
layer duplicates harness state and bypasses the capability contract. This ADR fixes
what HarnessDeck owns, what it delegates, and how a higher layer should compose with
it.

## Decisions

1. **HarnessDeck is a harness control plane, not an agent framework or model gateway.**
   Core owns the `Harness`/`HarnessAdapter` contract, the single-consumer event model,
   interaction routing, checkpoint semantics, and adapter lifecycle. The native
   harness keeps its agent loop, model calls, native tools, and authentication.

2. **Adapters may implement host ports when a runtime explicitly delegates host
   responsibilities.** For example, the `openjiuwen-persistent` adapter supplies the
   SQLite `BaseKVStore`, commit log, budget receipts, and workspace ports that
   PersistentAgent requires. This is a host implementation for that runtime, not
   HarnessDeck owning a new agent loop.

3. **HarnessDeck sits below orchestration and product layers.** Task queues, durable
   run/attempt semantics, workflows, multi-agent planning, bot/channel UX, memory/RAG
   products, billing, and multi-tenant administration belong above HarnessDeck (or in
   the optional local-alpha Control app when explicitly scoped there). A higher layer
   maps its own run/task IDs to HarnessDeck session, turn, and checkpoint references;
   it must not require Core to become the owner of upper-layer run state.

4. **One source of truth per state class.**
   - Native harness state belongs to the native harness and stays opaque behind the
     adapter checkpoint.
   - PersistentAgent session/window state belongs to the host backend supplied to PA
     (for `openjiuwen-persistent`, the adapter-owned SQLite store). Checkpoints carry
     store fingerprints and session references, never the database path or secrets.
   - HarnessDeck Control owns only its own durable task/approval/audit records when
     used.
   - A higher-level runtime owns its own run/attempt/correlation records and must not
     duplicate or rewrite native/PA state.

5. **Interactions stay request/response and fail closed.** Approvals and user inputs
   block the adapter until the host answers; a missing or failing handler denies or
   fails the turn instead of silently allowing an action. Credentials are never
   stored, printed, or logged by Core or Control.

6. **Capabilities are explicit and are never emulated.** Adapters advertise only
   implemented operations and raise `UnsupportedCapabilityError` otherwise. They do
   not fake active-execution steering, continuation, model routing, or other missing
   native controls.

7. **Core stays an in-process async library.** Core does not own a daemon, worker
   protocol, or network transport. Control is an optional local-alpha HTTP/SSE
   management surface. A higher-level runtime may wrap HarnessDeck in its own RPC or
   worker architecture, but that wrapper remains outside Core and must respect the
   capability and state-ownership rules above.

8. **No vendor code is vendored into Core.** Vendor SDKs and CLIs remain optional,
   lazily loaded extras; adapters wrap them without importing HarnessDeck Control.

## Consequences

- New features should first be checked against this boundary: if they require
  HarnessDeck to own the agent loop, route models, run workflows, or store upper-layer
  product state, they are out of scope for Core (and normally out of scope for Control).
- Higher layers can depend on HarnessDeck's Runtime API (or Control's HTTP API) and
  keep their own orchestration/product state without forking the contract.
- Adding a native harness means implementing the adapter contract; adding a new
  runtime host (such as a PA host) means implementing that runtime's explicit host
  ports inside the adapter, not adding a second control plane.
- HarnessDeck remains independently installable and testable: the Core wheel has no
  required runtime dependencies, and a clean-wheel install must pass without vendor
  extras or Control installed.
- Future ADRs that cross this boundary must state which layer owns the new state and
  which layer owns execution.

## Non-goals for Core

- Owning an agent loop, model gateway, or prompt/workflow engine.
- Multi-agent orchestration, scheduling, channels, bot UX, memory/RAG products, or
  multi-tenant tenancy.
- Emulating absent native capabilities or silently migrating native sessions between
  harnesses.
- Storing or managing provider credentials.
