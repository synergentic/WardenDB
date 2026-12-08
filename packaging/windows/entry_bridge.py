"""PyInstaller stdio bridge entrypoint for mydbmcp-bridge.exe."""

from __future__ import annotations

from mydbmcp.bridge import main

if __name__ == "__main__":
    raise SystemExit(main())
