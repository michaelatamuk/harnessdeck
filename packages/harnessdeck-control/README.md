# HarnessDeck Control

HarnessDeck Control is the optional management layer above [HarnessDeck Core](../harnessdeck/README.md).

Core runs agents. Control is where a team turns that runtime into shared work:

- a task queue and scheduler
- an approval inbox and policy gate
- checkpoints and resume across restarts
- a live run view and audit log
- token, cost, and spend tracking

## Status

**Early scaffold (v0.1.0 alpha).** The package boundary, CLI entry point, and a
minimal public-API task executor are in place. The API, store, event feed, and
usage modules are reserved layout for the management layer and are not yet
implemented.

## Install for development

From the repository root, install Core first and then Control:

```bash
python -m pip install -e "packages/harnessdeck"
python -m pip install -e "packages/harnessdeck-control[dev]"
```

Run the control tests from `packages/harnessdeck-control`:

```bash
python -m pytest -p no:logging -q
```

## Boundary

Control depends on **HarnessDeck Core's public API only**. It must not import
`harnessdeck.harnesses.*`, adapter internals, or private modules. CI builds the
Core wheel, installs that wheel, and then tests Control against it.

## Minimal example

```python
import asyncio

from harnessdeck_control import TaskExecutor, TaskRequest


async def main() -> None:
    executor = TaskExecutor()
    result = await executor.run(TaskRequest(prompt="remember cobalt", harness="mock"))
    print(result.text)


asyncio.run(main())
```

## License

MIT. See [LICENSE](LICENSE).
