# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec building macOS WardenDB.app (menu bar app + wardendb-bridge)."""

import json
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

SPEC_DIR = Path(SPECPATH)
REPO_ROOT = SPEC_DIR.parent.parent
BUILD_MAC_DIR = REPO_ROOT / "build" / "macos"
ICNS_PATH = str(BUILD_MAC_DIR / "wardendb.icns")

meta = json.loads((BUILD_MAC_DIR / "build_meta.json").read_text(encoding="utf-8"))
BASE_VER = meta["base"]
DISPLAY_VER = meta["display"]

hidden_imports = [
    "wardendb._build_info",
    "anyio._backends._asyncio",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "keyring.backends.macOS",
    "keyring.backends.chainer",
    "keyring.backends.fail",
    "psycopg_binary",
    "pymysql",
    "pymssql",
    "pymssql._pymssql",
    "pymssql._mssql",
    "pymongo",
    "bson",
    "dns",
    "dns.resolver",
    "snowflake.connector",
    "wx",
    "wx.adv",
]
hidden_imports += collect_submodules("sqlglot.dialects")
hidden_imports += collect_submodules("psycopg")

datas = []
datas += collect_data_files("certifi")
datas += collect_data_files("tzdata")
datas += copy_metadata("keyring")
datas += copy_metadata("mcp")
datas += copy_metadata("snowflake-connector-python")

a_gui = Analysis(
    [str(REPO_ROOT / "packaging" / "windows" / "entry_gui.py")],
    pathex=[str(REPO_ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

a_bridge = Analysis(
    [str(REPO_ROOT / "packaging" / "windows" / "entry_bridge.py")],
    pathex=[str(REPO_ROOT / "src")],
    binaries=[],
    datas=[],
    hiddenimports=["anyio._backends._asyncio", "wardendb._build_info"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

MERGE(
    (a_gui, "WardenDB", "WardenDB"),
    (a_bridge, "wardendb-bridge", "wardendb-bridge"),
)

pyz_gui = PYZ(a_gui.pure)
exe_gui = EXE(
    pyz_gui,
    a_gui.scripts,
    [],
    exclude_binaries=True,
    name="WardenDB",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=ICNS_PATH,
)

pyz_bridge = PYZ(a_bridge.pure)
exe_bridge = EXE(
    pyz_bridge,
    a_bridge.scripts,
    [],
    exclude_binaries=True,
    name="wardendb-bridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=ICNS_PATH,
)

coll = COLLECT(
    exe_gui,
    a_gui.binaries,
    a_gui.datas,
    exe_bridge,
    a_bridge.binaries,
    a_bridge.datas,
    strip=False,
    upx=False,
    name="WardenDB",
)

app = BUNDLE(
    coll,
    name="WardenDB.app",
    icon=ICNS_PATH,
    bundle_identifier="com.synergentic.wardendb",
    info_plist={
        "CFBundleDisplayName": "WardenDB",
        "CFBundleName": "WardenDB",
        "CFBundleShortVersionString": BASE_VER,
        "CFBundleVersion": DISPLAY_VER,
        "NSHumanReadableCopyright": "Copyright 2026 Synergentic, Inc.",
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
    },
)
