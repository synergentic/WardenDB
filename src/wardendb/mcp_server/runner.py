"""Background and blocking uvicorn server runners for WardenDB."""

from __future__ import annotations

import sys
import threading
import time
from typing import Any

import uvicorn

from wardendb.config import AppConfig
from wardendb.core.engine import WardenEngine
from wardendb.mcp_server.http_app import create_http_app


def _uvicorn_log_kwargs() -> dict[str, Any]:
    """Disable uvicorn's TTY-checking log_config in windowed/frozen builds."""
    if (
        getattr(sys, "frozen", False)
        or sys.stderr is None
        or not hasattr(sys.stderr, "isatty")
    ):
        return {"log_config": None}
    return {}


class ServerThread:
    """Runs the FastAPI + MCP Streamable HTTP server in a daemon thread."""

    def __init__(self, engine: WardenEngine, config: AppConfig) -> None:
        self.engine = engine
        self.config = config
        self.app = create_http_app(engine, config)
        self._uvicorn_config = uvicorn.Config(
            self.app,
            host=config.host,
            port=config.port,
            log_level="warning",
            **_uvicorn_log_kwargs(),
        )
        self._server = uvicorn.Server(self._uvicorn_config)
        self._thread = threading.Thread(target=self._run, name="wardendb-http", daemon=True)

    def _run(self) -> None:
        self._server.run()

    def start(self, wait_seconds: float = 10.0) -> None:
        """Start the server thread and wait until uvicorn begins serving."""
        self._thread.start()
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if self._server.started:
                return
            if not self._thread.is_alive():
                raise RuntimeError("WardenDB HTTP server exited unexpectedly on startup.")
            time.sleep(0.05)

    def stop(self, timeout: float = 5.0) -> None:
        """Signal uvicorn to shut down cleanly and join the thread."""
        self._server.should_exit = True
        if self._thread.is_alive():
            self._thread.join(timeout=timeout)


def run_blocking(engine: WardenEngine, config: AppConfig) -> None:
    """Run the FastAPI + MCP server synchronously (used in headless/Docker mode)."""
    app = create_http_app(engine, config)
    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        log_level="info",
        **_uvicorn_log_kwargs(),
    )
