---
name: release-process
description: >-
  Defines LoopTalr's end-to-end release process, including SemVer versioning,
  branch and tag conventions, consistent release note formatting, and GitHub
  Actions multi-platform build and packaging. Use when preparing a release,
  bumping version numbers, tagging a release, drafting release notes, or
  updating release CI/packaging workflows.
---

# LoopTalr Release Process

Follow this runbook whenever cutting a release, bumping versions, tagging, drafting release notes, or updating release automation.

---

## 1. Versioning Convention

LoopTalr follows **Semantic Versioning 2.0.0** (`MAJOR.MINOR.PATCH`, with optional pre-release suffix `-rc.N` or `-beta.N`):

- **`MAJOR`**: Breaking changes to persisted SQLite schema/project format, API contracts, or desktop bundle layout.
- **`MINOR`**: New user-facing features, TTS/LLM/STT providers, export presets, or UI stages in backward-compatible form.
- **`PATCH`**: Bug fixes, packaging/CI fixes, localization updates, and performance or security improvements.
- **Pre-releases**: Append `-rc.1`, `-beta.1`, etc. (e.g., `0.2.0-rc.1`).

### Version-Bearing Files (Keep in Lockstep)

Every release bump **must** update all **5** files before tagging:

| File | Field / Pattern | Notes |
| --- | --- | --- |
| `pyproject.toml` | `version = "X.Y.Z"` | Python package metadata |
| `backend/main.py` | `version="X.Y.Z"` | FastAPI app version |
| `frontend/package.json` | `"version": "X.Y.Z"` | Frontend package version |
| `packaging/looptalr.spec` | `"CFBundleShortVersionString": "X.Y.Z"` | macOS `.app` `Info.plist` version |
| `packaging/looptalr.wxs` | `Version="X.Y.Z"` | **Numeric `MAJOR.MINOR.PATCH` only** (WiX v4 rejects pre-release suffixes like `-rc.1`) |

Verify no stale version strings remain by searching for the previous version across `pyproject.toml`, `backend/`, `frontend/package.json`, and `packaging/`.

---

## 2. Branch & Tag Strategy

- **Trunk (`main`)**: Always releasable. All release tags are cut from verified commits on `main`.
- **Working branches**: Short-lived branches merged into `main`:
  - `feat/<slug>` — new features
  - `fix/<slug>` — bug fixes
  - `chore/<slug>` — tooling, dependencies, CI, or release prep
  - `docs/<slug>` — documentation updates
- **Patch / hotfix branches (when needed)**: `release/vX.Y` or `hotfix/vX.Y.Z` branched from the target tag, merged back to `main`.
- **Tags**:
  - Format: **`vX.Y.Z`** (or **`vX.Y.Z-rc.N`** for pre-releases).
  - Always use **annotated tags** on a clean, verified `main` commit:
    ```bash
    git tag -a vX.Y.Z -m "Release vX.Y.Z"
    git push origin main --follow-tags
    ```
  - Pushing a `v*` tag automatically triggers `.github/workflows/build-release.yml`.

---

## 3. Release Note Format & Review Gate

- Use [resources/release-notes-template.md](./resources/release-notes-template.md) for every release so structure, download tables, checksum commands, and changelog links remain consistent.
- Save the approved notes to `docs/releases/vX.Y.Z.md` before tagging; `.github/workflows/build-release.yml` automatically uses `docs/releases/vX.Y.Z.md` as the Draft GitHub Release body (or falls back to rendering the template).
- **Mandatory Human Review Gate**: Always draft the release notes from the template and present them to the user for review and finalization **before** publishing the GitHub Release.

---

## 4. Automated Build & Packaging (GitHub Actions)

CI workflow: `.github/workflows/build-release.yml` (triggers on `push.tags: ["v*"]` and `workflow_dispatch`).

### Target Platform & Artifact Matrix

| Job | Runner | Build Script / Steps | Target Release Asset Name | Current Script Output |
| --- | --- | --- | --- | --- |
| `verify` | `ubuntu-latest` | `pytest -v`, `npm ci`, `npx tsc --noEmit`, `npm run build` | *(gate only)* | — |
| `package-macos` | `macos-latest` | `bash packaging/build_macos_dmg.sh` | `LoopTalr-vX.Y.Z-macos-arm64.dmg` | `dist/LoopTalr-macos.dmg` |
| `package-windows` | `windows-latest` | Install WiX v5 (`dotnet tool install --global wix --version 5.0.2`) + `./packaging/build_windows.ps1` | `LoopTalr-vX.Y.Z-windows-x64-portable.zip`, `LoopTalr-vX.Y.Z-windows-x64.msi` | `dist/LoopTalr-windows-portable.zip`, `dist/LoopTalr-windows.msi` |
| `publish-release` | `ubuntu-latest` | Download artifacts, rename with `vX.Y.Z`, generate `SHA256SUMS.txt`, load `docs/releases/vX.Y.Z.md` (or template fallback), create Draft GitHub Release (`softprops/action-gh-release@v2`) | `SHA256SUMS.txt` + all installers | *(runs on `refs/tags/v*`)* |

> **Note**: `.github/workflows/build-release.yml` creates a **Draft** GitHub Release (automatically marked `prerelease: true` when the tag contains `-`) using `docs/releases/vX.Y.Z.md` when present, or the rendered template otherwise.

---

## 5. Step-by-Step Release Checklist

1. **Pre-release Verification** (on clean `main`):
   - Backend tests: `.venv\Scripts\python.exe -m pytest -v` (all tests pass).
   - Desktop launcher smoke test: `.venv\Scripts\python.exe packaging\desktop_app.py --smoke-test` (exit 0).
   - Frontend typecheck & build: `cd frontend && npx tsc --noEmit && npm run build` (0 errors).
   - Live server probe: boot `uvicorn backend.main:app` with an isolated temp `LOOPTALR_DATA_DIR`, verify `/api/health`, `/`, `/api/projects`, `/api/preferences`, `/api/tts/engines` return HTTP `200`, then stop cleanly.
2. **Bump Version**: Update all 5 version-bearing files (`pyproject.toml`, `backend/main.py`, `frontend/package.json`, `packaging/looptalr.spec`, `packaging/looptalr.wxs`) to `X.Y.Z`.
3. **Draft & Save Release Notes**: Populate [resources/release-notes-template.md](./resources/release-notes-template.md) from commits since `vPREV`, present to the user for review/approval, and save the finalized notes to `docs/releases/vX.Y.Z.md`.
4. **Commit & Tag**:
   ```bash
   git add pyproject.toml backend/main.py frontend/package.json packaging/looptalr.spec packaging/looptalr.wxs docs/releases/vX.Y.Z.md
   git commit -m "chore(release): prepare vX.Y.Z"
   git tag -a vX.Y.Z -m "Release vX.Y.Z"
   git push origin main --follow-tags
   ```
5. **Monitor CI & Publish**:
   - Confirm `verify`, `package-macos`, `package-windows`, and `publish-release` succeed in GitHub Actions.
   - Verify `.dmg`, `-portable.zip`, `.msi`, `SHA256SUMS.txt`, and the formatted release notes are attached to the Draft GitHub Release, then publish.
