# Issue #8: Fix macOS Launch Failure (`"LoopTalr.app" is damaged and can't be opened`)

## 1. Goal & Aligned Decisions

Resolve GitHub Issue [#8](https://github.com/tlphaphach/loop-talr/issues/8) (*"Can not run on MacOS"* on macOS Tahoe 26.6.2, `v0.4.0`), where macOS Gatekeeper blocks launching the downloaded app with:

> **“LoopTalr.app” is damaged and can't be opened. You should move it to the Trash.**  
> *(Chrome downloaded this file today at 20:30.)*

### Verified Root Cause

1. **Primary Cause — macOS Gatekeeper + `com.apple.quarantine` on Unsigned Apple Silicon (`arm64`) `.app` Bundles**:
   - When a user downloads `LoopTalr-v0.4.0-macos-arm64.dmg` via a browser, macOS attaches `com.apple.quarantine` to the `.dmg` and propagates it to `LoopTalr.app`.
   - On Apple Silicon (`arm64`) running modern macOS (Sequoia 15+ / Tahoe 26+), Gatekeeper strictly rejects quarantined `.app` bundles that are not signed/notarized with a paid Apple Developer ID, displaying *"is damaged and can't be opened"*.
   - **Confirmed by user**: Running `xattr -cr /Applications/LoopTalr.app` on `v0.4.0` clears the quarantine flag and launches `LoopTalr.app` cleanly.
2. **Secondary Packaging Gaps Found**:
   - `packaging/looptalr.spec` had `upx=True` unconditionally (which can corrupt macOS `arm64` Mach-O signatures), omitted explicit `darwin` `pywebview` Cocoa/WebKit `hiddenimports`, and omitted `NSPrincipalClass` in `Info.plist`.
   - `packaging/build_macos_dmg.sh` did not strip `xattr -cr`, perform explicit `codesign --force --deep --sign -` + `codesign --verify --deep --strict`, run `LoopTalr --smoke-test`, use `ditto` instead of `cp -R`, or include first-launch instructions in the DMG.

### Aligned Decisions

| Decision Area | Choice | Rationale |
| :--- | :--- | :--- |
| **Apple Developer ID** | **None (100% Free)** | Keep LoopTalr 100% free and open-source with no \$99/year Apple Developer Program requirement. |
| **macOS Bundle Hardening** | **Ad-hoc deep-sign + strict verify + CI smoke-test** | Disable UPX on `darwin`, include Cocoa/WebKit hidden imports, `xattr -cr`, `codesign --force --deep --sign -`, `codesign --verify --deep --strict`, `ditto`, and `LoopTalr --smoke-test`. |
| **User Guidance** | **Bilingual DMG README + Docs + Release Notes** | Provide a 1-line `xattr -cr /Applications/LoopTalr.app` command inside the DMG and documentation so macOS users can launch immediately after downloading. |

---

## 2. Functional Requirements

- **FR-1**: `packaging/looptalr.spec` disables UPX on `darwin`, includes macOS `pywebview` Cocoa/WebKit `hiddenimports`, and sets `NSPrincipalClass: NSApplication` in `Info.plist`.
- **FR-2**: `packaging/build_macos_dmg.sh` strips extended attributes (`xattr -cr`), ad-hoc deep-signs `dist/LoopTalr.app`, verifies with `codesign --verify --deep --strict --verbose=2`, and runs `dist/LoopTalr.app/Contents/MacOS/LoopTalr --smoke-test` with an isolated `LOOPTALR_DATA_DIR`.
- **FR-3**: `packaging/build_macos_dmg.sh` stages `LoopTalr.app` with `ditto` and includes `README - macOS First Launch.txt` (English + Vietnamese) inside the `.dmg`.
- **FR-4**: `README.md`, `docs/walkthrough.md`, `docs/releases/v0.4.0.md`, and `.agents/skills/release-process/resources/release-notes-template.md` document the one-time `xattr -cr /Applications/LoopTalr.app` command.

---

## 3. Non-Functional Requirements

- **NFR-1 (Zero Windows Regression)**: Windows PyInstaller (`upx=True`), `.zip`, and `.msi` builds remain unchanged.
- **NFR-2 (LF Line Endings)**: `packaging/build_macos_dmg.sh` must strictly use LF (`\n`) line endings so it executes cleanly on `macos-latest` GitHub Actions runners.
- **NFR-3 (100% Free)**: No paid Apple Developer certificate or notarization credentials required.

---

## 4. System Architecture

```mermaid
flowchart TD
    A["PyInstaller Build (looptalr.spec)<br/>upx=False on darwin + Cocoa/WebKit hiddenimports"] --> B["Strip xattr<br/>xattr -cr dist/LoopTalr.app"]
    B --> C["Ad-hoc Deep Sign<br/>codesign --force --deep --sign - dist/LoopTalr.app"]
    C --> D["Strict Signature Verify<br/>codesign --verify --deep --strict --verbose=2"]
    D --> E["Frozen Bundle Smoke Test<br/>LOOPTALR_DATA_DIR=tmp LoopTalr --smoke-test"]
    E --> F["Stage DMG with ditto<br/>+ Applications symlink + README - macOS First Launch.txt"]
    F --> G["hdiutil create dist/LoopTalr-macos.dmg"]
```

---

## 5. Key Design Evaluations

| Option | Cost | Gatekeeper Behavior | Verdict |
| :--- | :--- | :--- | :--- |
| Paid Apple Developer ID + Notarization | \$99/yr | Zero prompts | Rejected (user requested 100% free) |
| **Hardened Ad-Hoc Bundle + Smoke Test + DMG/Doc First-Launch Guide** | **\$0** | **1-line `xattr -cr` once after download** | **Selected** |

---

## 6. UX Flow & Progress Transparency

1. User mounts `LoopTalr-vX.Y.Z-macos-arm64.dmg` and sees `LoopTalr.app`, `Applications`, and `README - macOS First Launch.txt`.
2. User drags `LoopTalr.app` to `Applications`.
3. If macOS displays *"LoopTalr.app is damaged and can't be opened"*, the user runs once in Terminal:
   ```bash
   xattr -cr /Applications/LoopTalr.app
   ```
4. `LoopTalr.app` launches cleanly on all subsequent opens.

---

## 7. Data & Persistence Model

No schema or storage changes. On macOS, data remains under `~/Library/Application Support/LoopTalr`.

---

## 8. Proposed Directory Structure

- `packaging/looptalr.spec` (modified)
- `packaging/build_macos_dmg.sh` (modified, LF line endings)
- `tests/test_phase6_report_and_packaging.py` (modified)
- `README.md` (modified)
- `docs/walkthrough.md` (modified)
- `docs/releases/v0.4.0.md` (modified)
- `.agents/skills/release-process/resources/release-notes-template.md` (modified)
- `docs/plans/issue-8-macos-launch-fix.md` (this file)

---

## 9. Phased Roadmap & Estimated Effort

1. Save plan document (`docs/plans/issue-8-macos-launch-fix.md`).
2. Harden `packaging/looptalr.spec`.
3. Upgrade `packaging/build_macos_dmg.sh`.
4. Add regression tests in `tests/test_phase6_report_and_packaging.py`.
5. Update `README.md`, `docs/walkthrough.md`, `docs/releases/v0.4.0.md`, and `release-notes-template.md`.
6. Run full local verification suite.

---

## 10. Verification Plan

- `.venv\Scripts\python.exe -m pytest -v`
- `.venv\Scripts\python.exe packaging\desktop_app.py --smoke-test`
- `cd frontend && npx tsc --noEmit && npm run build`
- Live local server probe on `127.0.0.1` (`/api/health`, `/`, `/api/projects`, `/api/preferences`, `/api/tts/engines`)
- Verify LF line endings on `packaging/build_macos_dmg.sh`

---

## 11. Review Comments

- User confirmed on 2026-12-08: `xattr -cr /Applications/LoopTalr.app` + `open /Applications/LoopTalr.app` launches `v0.4.0` cleanly, and LoopTalr will remain 100% free without a paid Apple Developer ID.
