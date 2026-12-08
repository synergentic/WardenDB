"""PyInstaller stdio bridge entrypoint for wardendb-bridge.exe."""

from __future__ import annotations

from wardendb.bridge import main

if __name__ == "__main__":
    raise SystemExit(main())
