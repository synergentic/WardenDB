"""Prepare Linux build artifacts: baked version info, icon PNG, .desktop, and metadata."""

from __future__ import annotations

import json
import re
import struct
import zlib
from pathlib import Path

from wardendb.version import resolve_version_info

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BUILD_LINUX_DIR = REPO_ROOT / "build" / "linux"


def _write_fallback_png(out_path: Path, size: int = 256) -> None:
    """Write a minimal valid solid-blue RGBA PNG if no X display is active."""
    row = b"\x00" + (b"\x3b\x82\xf6\xff" * size)
    raw = row * size

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(raw, level=6)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )
    out_path.write_bytes(png)


def write_linux_icon(out_path: Path) -> None:
    """Render 256x256 WardenDB icon PNG via wxPython (or fallback PNG)."""
    try:
        import wx

        from wardendb.gui.icons import make_tray_bitmap

        app = wx.App(False)
        try:
            bmp = make_tray_bitmap("active", size=256)
            img = bmp.ConvertToImage()
            if img.SaveFile(str(out_path), wx.BITMAP_TYPE_PNG):
                return
        finally:
            app.Destroy()
    except Exception:
        pass
    _write_fallback_png(out_path, 256)


def main() -> int:
    """Generate baked _build_info.py, PNG icon, .desktop file, and build_meta.json."""
    BUILD_LINUX_DIR.mkdir(parents=True, exist_ok=True)

    info = resolve_version_info(root=REPO_ROOT)
    baked_path = REPO_ROOT / "src" / "wardendb" / "_build_info.py"
    baked_path.write_text(
        '"""Auto-generated at build time by prepare_build.py. Do not commit."""\n\n'
        f"BUILD_INFO = {info.to_dict()!r}\n",
        encoding="utf-8",
    )

    png_path = BUILD_LINUX_DIR / "wardendb.png"
    write_linux_icon(png_path)

    desktop_path = BUILD_LINUX_DIR / "wardendb.desktop"
    desktop_path.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=WardenDB\n"
        "Comment=Human-in-the-loop database gateway and live observer for AI agents\n"
        "Exec=WardenDB\n"
        "Icon=wardendb\n"
        "Terminal=false\n"
        "Categories=Development;Database;Utility;\n",
        encoding="utf-8",
    )

    safe_version = re.sub(r"[^A-Za-z0-9._-]+", "-", info.display.lstrip("v"))
    meta = {
        "display": info.display,
        "pep440": info.pep440,
        "base": info.base,
        "channel": info.channel,
        "commit": info.commit or "",
        "branch": info.branch or "",
        "safe_version": safe_version,
        "png_path": str(png_path),
        "desktop_path": str(desktop_path),
    }
    (BUILD_LINUX_DIR / "build_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Prepared Linux build metadata: {info.display} (safe={safe_version})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
