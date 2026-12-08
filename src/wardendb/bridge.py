"""Stdio-to-Streamable-HTTP bridge CLI for MCP clients that only speak stdio."""

from __future__ import annotations

import argparse
import os
import sys

import anyio
from mcp.client.streamable_http import streamable_http_client
from mcp.server.stdio import stdio_server


async def relay_stdio_to_http(url: str) -> None:
    """Bridge MCP JSON-RPC messages bidirectionally between stdio and HTTP."""
    async with stdio_server() as (stdio_read, stdio_write):
        async with streamable_http_client(url) as (http_read, http_write):

            async def _stdio_to_http() -> None:
                async for item in stdio_read:
                    if isinstance(item, Exception):
                        continue
                    await http_write.send(item)

            async def _http_to_stdio() -> None:
                async for item in http_read:
                    if isinstance(item, Exception):
                        continue
                    await stdio_write.send(item)

            async with anyio.create_task_group() as tg:
                tg.start_soon(_stdio_to_http)
                tg.start_soon(_http_to_stdio)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `wardendb-bridge`."""
    parser = argparse.ArgumentParser(
        prog="wardendb-bridge",
        description="Stdio MCP bridge forwarding requests to a running WardenDB server.",
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("WARDENDB_URL", "http://127.0.0.1:8765/mcp"),
        help="Target WardenDB Streamable HTTP URL (default: http://127.0.0.1:8765/mcp)",
    )
    args = parser.parse_args(argv)
    try:
        anyio.run(relay_stdio_to_http, args.url)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"wardendb-bridge error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
