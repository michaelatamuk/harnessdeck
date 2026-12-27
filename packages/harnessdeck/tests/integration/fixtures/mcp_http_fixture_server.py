"""Minimal Streamable HTTP MCP server with bearer-token auth for tests."""

from __future__ import annotations

import argparse
from typing import Any

import uvicorn
from mcp.server.fastmcp import FastMCP


def create_app(token: str) -> Any:
    mcp = FastMCP("harnessdeck-http-fixture")

    @mcp.tool()
    def add_numbers(a: float, b: float) -> float:
        """Add two numbers and return their sum."""
        return a + b

    app = mcp.streamable_http_app()

    class _AuthMiddleware:
        def __init__(self, inner: Any, expected: bytes) -> None:
            self._inner = inner
            self._expected = expected

        async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
            if scope.get("type") == "http":
                headers = {key.lower(): value for key, value in scope.get("headers", [])}
                if headers.get(b"authorization") != self._expected:
                    body = b'{"error":"unauthorized"}'
                    await send(
                        {
                            "type": "http.response.start",
                            "status": 401,
                            "headers": [
                                (b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode()),
                            ],
                        }
                    )
                    await send({"type": "http.response.body", "body": body})
                    return
            await self._inner(scope, receive, send)

    return _AuthMiddleware(app, f"Bearer {token}".encode())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--token", required=True)
    args = parser.parse_args()
    uvicorn.run(
        create_app(args.token),
        host="127.0.0.1",
        port=args.port,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
