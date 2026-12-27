# ADR 0001: Core contract shape

- **Status:** accepted for v0.1 scaffold (terminology updated by ADR 0002)
- **Date:** 2026-12-26
- **Product:** HarnessDeck (`C:\workspace\openjiuwen-trc\harnessdeck`)

## Context

HarnessDeck must operate openJiuwen, Claude Agent SDK, Codex, DeepSeek Harness,
and future agent runtimes behind one independent interface. The product must
not inherit another project's package, code, or release cadence.

The relevant runtimes differ at the edges: one is an extensible Python agent
SDK, two are embedded coding-agent SDKs, one is a plugin-based harness in
developer preview, and future ACP agents expose a shared editor protocol.
Their common layer is not the model call; it is the **single-agent harness
cycle**: workspace, session, turns, streaming observation, interactions,
cancellation, and resume.

## Decisions

1. **Own the control plane, own the code.** The core is a clean-room Python
   package with zero runtime dependencies. No code is imported or vendored from
   openJiuwen or any vendor SDK.
2. **Protocol version 0.1 is the single-agent cycle.** The contract is
   `Harness` (the running cycle) plus `HarnessAdapter` (the factory and
   capability declaration). Multi-agent topology, scheduling, transport, and
   tenancy are host concerns for later layers.
3. **Capabilities are explicit.** An adapter declares operations in
   `HarnessInfo.capabilities` and raises `UnsupportedCapabilityError` when an
   unadvertised operation is called.
4. **One event model, one consumer.** Normalized events form one ordered stream
   with a single-consumer lease. `turn_events()` is a bounded view over that
   stream. Native payloads are retained through `RawEvent`.
5. **Interactions are request/response, not events.** Approvals block the
   harness adapter until the host answers; no handler means denial.
6. **Checkpoints are opaque and harness-owned.** The host may store and return
   them, but never inspects or transforms native harness state to fake a resume
   or fork. Switching adapters requires a fresh session and explicit handoff.
7. **MCP is the preferred portable tool surface.** Host/native tool gateways
   are optional capabilities and must be declared per adapter.
8. **`BaseHarness` owns lifecycle correctness.** Adapters focus on mapping
   harness SDKs; the base class serializes turns, emits start/terminal events,
   normalizes failures, and keeps checkpoints consistent.
9. **No third-party dependencies in the core.** This keeps installation,
   auditing, and licensing simple; real harness dependencies are optional
   extras.

## Consequences

- New harness adapters implement a small set of hooks; conformance checks can
  be shared.
- DeepSeek Harness will advertise fewer capabilities than Claude/Codex until
  its SDK exposes equivalent control; the contract makes that gap explicit.
- Forking, durable event replay, budgets, and network transport are deliberately
  left for later ADRs rather than being half-designed in v0.1.
- The product remains independent even when an adapter later targets
  openJiuwen's harness protocol as one optional backend.
