"""CLI entrypoint for WardenDB desktop tray app, headless Web server, and stdio bridge."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from wardendb import get_version_info
from wardendb.config import AppConfig, default_config_dir
from wardendb.core.engine import WardenEngine
from wardendb.mcp_server.runner import run_blocking


def _can_launch_wx() -> bool:
    if (
        sys.platform.startswith("linux")
        and not os.environ.get("DISPLAY")
        and not os.environ.get("WAYLAND_DISPLAY")
    ):
        return False
    try:
        import wx  # noqa: F401

        return True
    except ImportError:
        return False


def _ensure_stdio_for_windowed() -> None:
    """Redirect None stdout/stderr in windowed frozen builds (e.g. PyInstaller GUI EXE)."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = None
    try:
        log_dir = default_config_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        stream = (log_dir / "wardendb.log").open("a", encoding="utf-8", buffering=1)
    except OSError:
        try:
            stream = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            return
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def main(argv: list[str] | None = None) -> int:
    """Main CLI entrypoint for `wardendb`."""
    _ensure_stdio_for_windowed()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "bridge":
        from wardendb.bridge import main as bridge_main

        return bridge_main(raw_argv[1:])

    if raw_argv and raw_argv[0] == "version":
        vparser = argparse.ArgumentParser(
            prog="wardendb version",
            description="Show detailed WardenDB version and build metadata.",
        )
        vparser.add_argument("--json", action="store_true", help="Output version info as JSON")
        vargs = vparser.parse_args(raw_argv[1:])
        info = get_version_info()
        if vargs.json:
            print(json.dumps(info.to_dict(), indent=2))
        else:
            print(f"WardenDB {info.display}")
            print(f"PEP 440: {info.pep440}")
            print(f"Channel: {info.channel}")
            if info.branch:
                print(f"Branch:  {info.branch}")
            if info.commit:
                print(f"Commit:  {info.commit}")
            if info.tag:
                print(f"Tag:     {info.tag}")
            print(f"Dirty:   {info.dirty}")
        return 0

    info = get_version_info()
    version_text = f"wardendb {info.display} ({info.pep440}, branch: {info.branch or 'unknown'})"

    parser = argparse.ArgumentParser(
        prog="wardendb",
        description=(
            "WardenDB — Agentic database gateway with owner approvals and live observability."
        ),
    )
    parser.add_argument("--version", action="version", version=version_text)
    parser.add_argument("--host", default=None, help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default: 8765)")
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help="Directory for connections.json and encrypted secrets",
    )
    parser.add_argument(
        "--headless",
        "--web",
        action="store_true",
        dest="headless",
        help="Run headless with the built-in Web Dashboard UI instead of wxPython tray",
    )
    parser.add_argument(
        "--show-monitor",
        action="store_true",
        help="Open the Activity Monitor window immediately on startup",
    )
    parser.add_argument(
        "--demo-sqlite",
        action="store_true",
        help="Create a sample multi-database SQLite connection if not present",
    )
    args = parser.parse_args(raw_argv)

    cfg = AppConfig()
    updates: dict[str, object] = {}
    if args.host is not None:
        updates["host"] = args.host
    if args.port is not None:
        updates["port"] = args.port
    if args.config_dir is not None:
        updates["config_dir"] = args.config_dir
    if args.headless:
        updates["headless"] = True
    if updates:
        cfg = cfg.model_copy(update=updates)

    engine = WardenEngine(config=cfg)
    if args.demo_sqlite:
        engine.store.create_demo_sqlite_connection()

    if cfg.headless or not _can_launch_wx():
        if not cfg.headless:
            print(
                "wxPython or display server unavailable; "
                "starting WardenDB in headless Web UI mode.",
                file=sys.stderr,
            )
            cfg = cfg.model_copy(update={"headless": True})
            engine.config = cfg
        print(f"WardenDB Web Dashboard: {cfg.base_url}")
        print(f"WardenDB MCP Endpoint:  {cfg.mcp_url}")
        run_blocking(engine, cfg)
        return 0

    from wardendb.gui.app import run_gui

    return run_gui(engine, cfg, show_monitor_on_start=args.show_monitor)


if __name__ == "__main__":
    raise SystemExit(main())
