"""Command-line entry point for HarnessDeck Control."""

from __future__ import annotations

import argparse
import os
import threading
from collections.abc import Sequence
from pathlib import Path

from . import __version__


def _default_db() -> str:
    return str(Path.home() / ".harnessdeck" / "control.db")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hd-control",
        description="HarnessDeck Control - management layer for HarnessDeck Core.",
    )
    parser.add_argument("--version", action="version", version=f"harnessdeck-control {__version__}")
    subparsers = parser.add_subparsers(dest="command")
    serve = subparsers.add_parser("serve", help="Run the local HTTP API and dashboard")
    serve.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8765, help="bind port (default: 8765)")
    serve.add_argument("--db", default=_default_db(), help="SQLite database path")
    serve.add_argument(
        "--token",
        default=os.getenv("HARNESSDECK_CONTROL_TOKEN") or None,
        help="require Authorization: Bearer <token> on API requests (or set HARNESSDECK_CONTROL_TOKEN)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the hd-control CLI."""

    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command != "serve":
        parser.print_help()
        return 0
    from .api import ControlServer

    server = ControlServer(
        db_path=args.db,
        host=args.host,
        port=args.port,
        token=args.token,
    )
    server.start()
    print(f"HarnessDeck Control running at {server.base_url}", flush=True)
    print(f"Database: {args.db}", flush=True)
    if server.auth_required:
        print("API token: required (dashboard will ask for it)", flush=True)
    print("Press Ctrl+C to stop.", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":  # pragma: no cover - module entry point
    raise SystemExit(main())
