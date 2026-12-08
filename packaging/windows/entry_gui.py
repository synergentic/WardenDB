"""PyInstaller GUI/tray entrypoint for WardenDB.exe."""

from __future__ import annotations

from wardendb.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
