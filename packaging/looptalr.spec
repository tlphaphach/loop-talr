# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for LoopTalr zero-terminal desktop app (macOS .app & Windows .exe)."""

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

IS_DARWIN = sys.platform == "darwin"

ROOT = Path(SPECPATH).resolve().parent
ASSETS_DIR = ROOT / "assets"
FRONTEND_DIST = ROOT / "frontend" / "dist"
WIN_ICON = ASSETS_DIR / "icon.ico"
MAC_ICON = ASSETS_DIR / "icon.icns"

datas = []
binaries = []
if ASSETS_DIR.exists():
    datas.append((str(ASSETS_DIR), "assets"))
if FRONTEND_DIST.exists():
    datas.append((str(FRONTEND_DIST), "frontend/dist"))

for _pkg in ("piper_tts", "vieneu", "vieneu_utils", "faster_whisper"):
    try:
        datas += collect_data_files(_pkg)
    except Exception:
        pass

_extra_hidden = []
for _native_pkg in ("PIL", "sea_g2p", "faster_whisper", "ctranslate2", "onnxruntime", "av", "tokenizers"):
    try:
        _d, _b, _h = collect_all(_native_pkg)
        datas += _d
        binaries += _b
        _extra_hidden += _h
    except Exception:
        pass

_macos_hidden = (
    ["webview.platforms.cocoa", "objc", "WebKit", "Foundation", "AppKit"]
    if IS_DARWIN
    else []
)

hiddenimports = (
    collect_submodules("backend")
    + collect_submodules("uvicorn")
    + collect_submodules("piper_tts")
    + collect_submodules("vieneu")
    + collect_submodules("vieneu_utils")
    + _extra_hidden
    + _macos_hidden
    + [
        "aiosqlite",
        "imageio_ffmpeg",
        "PIL",
        "PIL.Image",
        "PIL.ImageDraw",
        "PIL.ImageFilter",
        "PIL.ImageFont",
        "PIL.ImageOps",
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
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["gradio", "gradio_client", "torch", "torchaudio", "transformers"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# On macOS, PyAV (av) bundles a libharfbuzz.0.dylib built without FreeType
# (_hb_ft_font_create_referenced), which collides with Pillow's _imagingft.
# Replace any av/libharfbuzz*.dylib entry with Pillow's FreeType-enabled copy.
if IS_DARWIN:
    try:
        import PIL as _PIL

        _pil_dylibs = Path(_PIL.__file__).resolve().parent / ".dylibs"
        _pil_hb = next(_pil_dylibs.glob("libharfbuzz*.dylib"), None)
        if _pil_hb and _pil_hb.is_file():
            a.binaries = [
                (
                    dest,
                    str(_pil_hb) if ("libharfbuzz" in Path(dest).name and "av" in dest) else src,
                    kind,
                )
                for dest, src, kind in a.binaries
            ]
    except Exception:
        pass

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
    upx=not IS_DARWIN,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(WIN_ICON) if WIN_ICON.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=not IS_DARWIN,
    upx_exclude=[],
    name="LoopTalr",
)

app = BUNDLE(
    coll,
    name="LoopTalr.app",
    icon=str(MAC_ICON) if MAC_ICON.exists() else None,
    bundle_identifier="com.looptalr.desktop",
    info_plist={
        "CFBundleDisplayName": "LoopTalr",
        "CFBundleShortVersionString": "1.3.0",
        "NSHighResolutionCapable": True,
        "NSPrincipalClass": "NSApplication",
        "NSMicrophoneUsageDescription": "LoopTalr uses your microphone for offline Vietnamese voice input.",
    },
)
