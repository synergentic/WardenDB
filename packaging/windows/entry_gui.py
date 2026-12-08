"""PyInstaller GUI/tray entrypoint for MyDBMCP.exe."""

from __future__ import annotations

from mydbmcp.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
