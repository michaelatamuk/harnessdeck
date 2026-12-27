# Host app demo

`demo_host.py` is a small end-to-end host built on HarnessDeck. It runs a
release-assistant scenario twice:

1. **First harness cycle:** deploys to `staging` (host approval allows it),
   requests a deploy to `production` (host approval denies it), then asks the
   harness to remember the release-gate status. The host exports the checkpoint
   and writes it to `host-checkpoint.json` in the state directory.
2. **New harness cycle:** a new harness instance is opened from that saved
   checkpoint with `ResumePolicy.REQUIRE`; the host asks for the remembered
   status and checks that the same native session was resumed.

The deploy tool, approval policy, and checkpoint storage live in the host. No
adapter-specific code is needed to run the scenario.

## Run it offline

```powershell
python examples/host/demo_host.py --harness mock
```

Expected highlights:

- `[approval] deploy target='staging' -> allow`
- `[approval] deploy target='production' -> deny`
- `checkpoint saved: .../host-checkpoint.json`
- `resumed native session: ...`
- The resumed turn answers `Memory: staging=approved; production=denied`

Use `--reset` to clear this demo's checkpoint files in the state directory
(default `.harnessdeck/demo-host`, which is gitignored); it removes only the
demo's known files, never the directory tree. No credentials are needed.

## Run it with a real harness

The host requires an adapter that advertises both `host_tools` and `checkpoint`.
That includes `openjiuwen`, `claude`, and `codex`. The `deepseek` and `acp`
adapters do not accept portable host tools; use the
[`checkpoint_resume.py`](../basics/checkpoint_resume.py) example with them.

For example, with the openJiuwen environment configured as described in
[`examples/README.md`](../README.md):

```powershell
python examples/host/demo_host.py --harness openjiuwen --state-dir .harnessdeck/demo-openjiuwen --reset
```

The same command works with `--harness codex` or `--harness claude` once that
adapter is installed and authenticated.

## What it demonstrates

- One host implementation (`HostTool`, `ApprovalHandler`, checkpoint file) used
  across adapters.
- A fail-closed approval decision for a production deployment.
- Host-owned checkpoint persistence and strict resume (`ResumePolicy.REQUIRE`).
- A new harness cycle restoring the same native harness session.
