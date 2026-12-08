"""Prepare macOS build artifacts: baked version info, .icns icon, and metadata."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import wx

from wardendb.gui.icons import make_tray_bitmap
from wardendb.version import resolve_version_info

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BUILD_MAC_DIR = REPO_ROOT / "build" / "macos"


def build_icns(icns_path: Path) -> None:
    """Create a multi-resolution macOS .icns file via iconutil."""
    iconset_dir = BUILD_MAC_DIR / "wardendb.iconset"
    iconset_dir.mkdir(parents=True, exist_ok=True)

    specs = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]

    app = wx.App(False)
    try:
        for filename, size in specs:
            bmp = make_tray_bitmap("active", size=size)
            img = bmp.ConvertToImage()
            if not img.SaveFile(str(iconset_dir / filename), wx.BITMAP_TYPE_PNG):
                raise RuntimeError(f"Failed to write {filename}")
    finally:
        app.Destroy()

    subprocess.run(
        ["iconutil", "-c", "icns", str(iconset_dir), "-o", str(icns_path)],
        check=True,
    )


def main() -> int:
    """Generate baked _build_info.py, .icns, and build_meta.json."""
    BUILD_MAC_DIR.mkdir(parents=True, exist_ok=True)

    info = resolve_version_info(root=REPO_ROOT)
    baked_path = REPO_ROOT / "src" / "wardendb" / "_build_info.py"
    baked_path.write_text(
        '"""Auto-generated at build time by prepare_build.py. Do not commit."""\n\n'
        f"BUILD_INFO = {info.to_dict()!r}\n",
        encoding="utf-8",
    )

    icns_path = BUILD_MAC_DIR / "wardendb.icns"
    build_icns(icns_path)

    safe_version = re.sub(r"[^A-Za-z0-9._-]+", "-", info.display.lstrip("v"))
    meta = {
        "display": info.display,
        "pep440": info.pep440,
        "base": info.base,
        "channel": info.channel,
        "commit": info.commit or "",
        "branch": info.branch or "",
        "safe_version": safe_version,
        "icns_path": str(icns_path),
    }
    meta_path = BUILD_MAC_DIR / "build_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Prepared macOS build metadata: {info.display} (safe={safe_version})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
