"""Command-line entry point for HarnessDeck Control."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from . import __version__


def main(argv: Sequence[str] | None = None) -> int:
    """Run the hd-control CLI."""

    parser = argparse.ArgumentParser(
        prog="hd-control",
        description="HarnessDeck Control - management layer for HarnessDeck Core.",
    )
    parser.add_argument("--version", action="version", version=f"harnessdeck-control {__version__}")
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":  # pragma: no cover - module entry point
    raise SystemExit(main())
