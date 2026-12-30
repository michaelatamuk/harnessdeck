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
        "--workers",
        type=int,
        default=2,
        help="number of concurrent task workers (default: 2)",
    )
    serve.add_argument(
        "--token",
        default=os.getenv("HARNESSDECK_CONTROL_TOKEN") or None,
        help="require Authorization: Bearer <token> on API requests (or set HARNESSDECK_CONTROL_TOKEN)",
    )
    serve.add_argument(
        "--token-owner",
        action="append",
        default=None,
        metavar="OWNER=TOKEN",
        help="add a named bearer token (repeatable); tasks and automations are scoped to OWNER",
    )
    serve.add_argument(
        "--plugin",
        action="append",
        default=None,
        metavar="MODULE:ATTR",
        help="load a Control plugin class or zero-argument factory (repeatable)",
    )
    serve.add_argument(
        "--opencode-config",
        help="OpenCode JSONC config file to read DeepSeek credentials from at startup",
    )
    serve.add_argument(
        "--opencode-provider",
        help="provider name inside the OpenCode config (default: first DeepSeek provider)",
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
    from .credentials import apply_provider_env, load_opencode_provider
    from .domain import ControlError
    from .plugins import load_plugins

    try:
        plugins = load_plugins(args.plugin)
    except ControlError as exc:
        parser.error(str(exc))

    if args.opencode_config:
        try:
            provider = load_opencode_provider(args.opencode_config, args.opencode_provider)
        except ControlError as exc:
            parser.error(str(exc))
        apply_provider_env(provider)
        print(
            "Using OpenCode provider "
            f"{provider.provider} (model {provider.model}, base {provider.base_url}); "
            "credentials were read from the file and are not printed.",
            flush=True,
        )
    elif args.opencode_provider:
        parser.error("--opencode-provider requires --opencode-config")

    tokens: dict[str, str] | None = None
    if args.token_owner:
        if args.token:
            parser.error("--token and --token-owner cannot be combined")
        tokens = {}
        seen_tokens: set[str] = set()
        for entry in args.token_owner:
            owner, sep, token_text = entry.partition("=")
            owner = owner.strip()
            token_text = token_text.strip()
            if not sep or not owner or not token_text:
                parser.error("--token-owner must be formatted as OWNER=TOKEN")
            if owner in tokens or token_text in seen_tokens:
                parser.error("--token-owner values must have unique owners and tokens")
            tokens[owner] = token_text
            seen_tokens.add(token_text)

    server = ControlServer(
        db_path=args.db,
        host=args.host,
        port=args.port,
        token=args.token,
        tokens=tokens,
        workers=args.workers,
        plugins=plugins,
    )
    server.start()
    print(f"HarnessDeck Control running at {server.base_url}", flush=True)
    print(f"Database: {args.db}", flush=True)
    print(f"Workers: {server.service.workers}", flush=True)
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
