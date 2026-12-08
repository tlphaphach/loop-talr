# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for LoopTalr zero-terminal desktop app (macOS .app & Windows .exe)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
ASSETS_DIR = ROOT / "assets"
FRONTEND_DIST = ROOT / "frontend" / "dist"

datas = []
if ASSETS_DIR.exists():
    datas.append((str(ASSETS_DIR), "assets"))
if FRONTEND_DIST.exists():
    datas.append((str(FRONTEND_DIST), "frontend/dist"))

hiddenimports = (
    collect_submodules("backend")
    + collect_submodules("uvicorn")
    + [
        "aiosqlite",
        "imageio_ffmpeg",
        "webview",
        "multipart",
        "python_multipart",
        "pydantic_settings",
    ]
)

block_cipher = None

a = Analysis(
    [str(ROOT / "packaging" / "desktop_app.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LoopTalr",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="LoopTalr",
)

app = BUNDLE(
    coll,
    name="LoopTalr.app",
    icon=None,
    bundle_identifier="com.looptalr.desktop",
    info_plist={
        "CFBundleDisplayName": "LoopTalr",
        "CFBundleShortVersionString": "0.1.0",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "LoopTalr uses your microphone for offline Vietnamese voice input.",
    },
)
