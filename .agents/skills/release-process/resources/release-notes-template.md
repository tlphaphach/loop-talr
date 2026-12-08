# LoopTalr vX.Y.Z (YYYY-MM-DD)

<!-- Replace X.Y.Z, YYYY-MM-DD, and vPREV before publishing. Keep 1-sentence summary concise and user-facing. -->

<1-sentence summary of what this release delivers for Vietnamese storytellers and creators.>

## Highlights

- **<Headline feature or improvement 1>** — <Brief user-facing benefit.>
- **<Headline feature or improvement 2>** — <Brief user-facing benefit.>
- **<Headline feature or improvement 3>** — <Brief user-facing benefit.>

## What's Changed

### Added
- <New capability, UI control, or CLI/packaging feature.>

### Improved
- <Performance, UX, reliability, or accessibility improvement.>

### Fixed
- <Bug fix with user-visible impact.>

### Breaking Changes
- None. <!-- Replace with migration steps if any breaking change is introduced. -->

## Downloads & Checksums

| Platform | Format | File | Notes |
| --- | --- | --- | --- |
| **macOS** (Apple Silicon) | Disk Image | `LoopTalr-vX.Y.Z-macos-arm64.dmg` | Drag `LoopTalr.app` to `Applications` (see macOS first-launch note below) |
| **Windows** (x64) | Portable Archive | `LoopTalr-vX.Y.Z-windows-x64-portable.zip` | Unzip and run `LoopTalr.exe` (no install) |
| **Windows** (x64) | Per-User Installer | `LoopTalr-vX.Y.Z-windows-x64.msi` | Installs to `%LOCALAPPDATA%\LoopTalr` + Start Menu shortcut |
| **All** | Checksums | `SHA256SUMS.txt` | SHA-256 verification manifest |

**macOS First Launch (Unsigned Free Build):**
Because LoopTalr is 100% free & open-source (no paid Apple Developer ID certificate), macOS Gatekeeper may show `"LoopTalr.app" is damaged and can't be opened` after a browser download. Drag `LoopTalr.app` to `Applications`, then run once in Terminal:
```bash
xattr -cr /Applications/LoopTalr.app
```

**Verify download integrity:**
```bash
# macOS
shasum -a 256 -c SHA256SUMS.txt --ignore-missing
```
```powershell
# Windows (PowerShell)
Get-FileHash .\LoopTalr-vX.Y.Z-windows-x64-portable.zip -Algorithm SHA256
```

## System Requirements & Offline Notes

- **100% Offline & Free**: No accounts, subscriptions, or cloud uploads required.
- **First-Run AI Model**: Ollama `qwen2.5:3b` (~2 GB) is downloaded on-demand on your first AI story generation run (not bundled inside the installer).
- **Recommended Specs**: 8 GB+ RAM, 5 GB+ free disk space, and microphone access if using offline Vietnamese voice input (`faster-whisper`).

## Full Changelog

https://github.com/tlphaphach/loop-talr/compare/vPREV...vX.Y.Z
