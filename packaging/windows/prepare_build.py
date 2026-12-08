"""Prepare Windows build artifacts: baked version info, multi-res .ico, and metadata."""

from __future__ import annotations

import io
import json
import re
import struct
from pathlib import Path

import wx

from wardendb.gui.icons import make_tray_bitmap
from wardendb.version import resolve_version_info

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BUILD_WIN_DIR = REPO_ROOT / "build" / "windows"


def _bitmap_to_png_bytes(size: int) -> bytes:
    bmp = make_tray_bitmap("active", size=size)
    img = bmp.ConvertToImage()
    buf = io.BytesIO()
    if not img.SaveFile(buf, wx.BITMAP_TYPE_PNG):
        raise RuntimeError(f"Failed to encode {size}x{size} PNG icon.")
    return buf.getvalue()


def write_multi_res_ico(out_path: Path, sizes: tuple[int, ...] = (16, 32, 48, 64, 256)) -> None:
    """Create a multi-resolution Windows .ico file containing PNG-encoded frames."""
    app = wx.App(False)
    try:
        frames = [(sz, _bitmap_to_png_bytes(sz)) for sz in sizes]
    finally:
        app.Destroy()

    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries: list[bytes] = []
    payloads: list[bytes] = []
    for sz, png_bytes in frames:
        dim = 0 if sz >= 256 else sz
        entries.append(
            struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png_bytes), offset)
        )
        payloads.append(png_bytes)
        offset += len(png_bytes)

    out_path.write_bytes(header + b"".join(entries) + b"".join(payloads))


def write_version_resource(out_path: Path, base: str, display: str, pep440: str) -> None:
    """Write a PyInstaller VSVersionInfo resource file."""
    parts = [int(p) for p in base.split(".")[:3]]
    while len(parts) < 4:
        parts.append(0)
    vers_tuple = tuple(parts[:4])

    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={vers_tuple},
    prodvers={vers_tuple},
    mask=0x3F,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          "040904B0",
          [
            StringStruct("CompanyName", "Synergentic, Inc."),
            StringStruct("LegalCopyright", "Copyright 2026 Synergentic, Inc."),
            StringStruct("FileDescription", "WardenDB Agentic Database Gateway"),
            StringStruct("FileVersion", {pep440!r}),
            StringStruct("InternalName", "WardenDB"),
            StringStruct("OriginalFilename", "WardenDB.exe"),
            StringStruct("ProductName", "WardenDB"),
            StringStruct("ProductVersion", {display!r}),
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])
  ]
)
"""
    out_path.write_text(content, encoding="utf-8")


def main() -> int:
    """Generate baked _build_info.py, .ico, Windows version resource, and build_meta.json."""
    BUILD_WIN_DIR.mkdir(parents=True, exist_ok=True)

    info = resolve_version_info(root=REPO_ROOT)
    baked_path = REPO_ROOT / "src" / "wardendb" / "_build_info.py"
    baked_path.write_text(
        '"""Auto-generated at build time by prepare_build.py. Do not commit."""\n\n'
        f"BUILD_INFO = {info.to_dict()!r}\n",
        encoding="utf-8",
    )

    ico_path = BUILD_WIN_DIR / "wardendb.ico"
    write_multi_res_ico(ico_path)

    version_rc_path = BUILD_WIN_DIR / "version_info.txt"
    write_version_resource(version_rc_path, info.base, info.display, info.pep440)

    safe_version = re.sub(r"[^A-Za-z0-9._-]+", "-", info.display.lstrip("v"))
    meta = {
        "display": info.display,
        "pep440": info.pep440,
        "base": info.base,
        "channel": info.channel,
        "commit": info.commit or "",
        "branch": info.branch or "",
        "safe_version": safe_version,
        "ico_path": str(ico_path),
        "version_rc_path": str(version_rc_path),
    }
    meta_path = BUILD_WIN_DIR / "build_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Prepared Windows build metadata: {info.display} (safe={safe_version})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
