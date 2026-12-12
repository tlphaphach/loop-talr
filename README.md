# LoopTalr 🎙️🎬

**Turn any story idea into a Vietnamese narrated YouTube or TikTok video — 100% offline, 100% free.**

LoopTalr is a zero-cost, offline-first local web & desktop application built for Vietnamese storytellers and content creators. It turns a rough story idea (typed or spoken), or a pasted script of any length, into a ready-to-upload MP4 video with Vietnamese narration and a looping background video.

---

## Key Features

- **5-Stage Focused Wizard**: Unified zero-scroll header (`1. Story → 2. Narrator → 3. Background → 4. Render → 5. Report`) with inline title editing and live word count.
- **Projects Dashboard**: Search stories by title, filter by status (**All**, **In Progress**, **Completed**, **Draft**), click any card to resume, rename inline, or delete with confirmation.
- **Offline AI & Voice Input (Step 1)**: Generate Vietnamese stories locally via built-in **`llama-server` + `Gemma 4 E4B`** (`Q4_K_M`, downloaded on-demand on first AI run) or local **Ollama**, dictate ideas offline with **`faster-whisper`**, set a persisted custom target word count (`300–100,000` words) with **Story Harness** outline & per-scene checkpoints, cancel AI generation mid-process while keeping partial text, or switch to full-width **Paste Pre-written Story** mode.
- **Swappable Vietnamese TTS (Step 2)**: **VieNeu-TTS** (`48 kHz`, 25 Vietnamese voices, default `Hải Đăng`) and **Piper TTS** with on-demand model download/replace, a Single-Model RAM Manager, chunked disk-backed synthesis for 30–45 minute narrations, 15-word sample preview, custom warm audio player, mid-process cancellation, and auto-remembered voice settings.
- **Safe-Framed Background & Fast Render (Steps 3–4)**: Built-in talking-mascot loop (`assets/default-bg.mp4`) or custom upload (`.mp4`, `.mov`, `.mkv`, `.webm`), **Keep Original** (stream-copy), **YouTube (16:9)**, and **TikTok (9:16)** safe-containment presets with real-time 3-layer SSE progress and cancellation.
- **Report Page (Step 5)**: Per-step time breakdown, total workflow duration, AI token usage, bounded video preview, one-click **Download MP4**, and **Open Output Folder**.
- **Warm Storybook Studio UI & Bilingual (`VI | EN`)**: Warm cream canvas (`#FFFDF5`), high-contrast deep cosmic ink (`#101028`), sunny yellow primary CTAs (`#FFD820`), sage-emerald status badges (`#10B981`), periwinkle AI accents (`#6373D9`), `Be Vietnam Pro` typography, `≥44px` targets, and automatic SQLite session resume.

---

## Quick Start (Development)

> **Prerequisites**: Python 3.12+ and Node.js 20+.

1. **Create & activate virtual environment, install backend**:
   ```powershell
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```
2. **Install frontend dependencies & build**:
   ```powershell
   cd frontend
   npm install
   npm run build
   cd ..
   ```
3. **Run dev servers (FastAPI + Vite HMR)**:
   ```powershell
   .venv\Scripts\python.exe scripts\dev_start.py
   ```
   Open `http://localhost:5173` (or `http://127.0.0.1:8000` for the single-server production build).

---

## Zero-Terminal Desktop Packaging

LoopTalr includes a `PyInstaller (--windowed)` + `pywebview` desktop wrapper (`packaging/desktop_app.py`) so end users can launch LoopTalr without opening a terminal:

- **Smoke test the desktop launcher**:
  ```powershell
  .venv\Scripts\python.exe packaging\desktop_app.py --smoke-test
  ```
- **Windows (`.zip` + optional `.msi` via WiX v4)**:
  ```powershell
  pip install -e ".[packaging]"
  .\packaging\build_windows.ps1
  ```
- **macOS (`.dmg`)**:
  ```bash
  pip install -e ".[packaging]"
  bash packaging/build_macos_dmg.sh
  ```

> **macOS First-Launch Note (Unsigned Free Build)**: Because LoopTalr is 100% free and open-source without a paid Apple Developer ID certificate, macOS may show `"LoopTalr.app" is damaged and can't be opened` after downloading from a browser. After dragging `LoopTalr.app` to `Applications`, run once in Terminal:
> ```bash
> xattr -cr /Applications/LoopTalr.app
> ```

---

## Verification & Walkthrough

- **Run backend test suite**:
  ```powershell
  .venv\Scripts\python.exe -m pytest -v
  ```
- **Frontend typecheck & build**:
  ```powershell
  cd frontend
  npx tsc --noEmit
  npm run build
  ```
- **End-User Walkthrough**: See [docs/walkthrough.md](docs/walkthrough.md) for a visual step-by-step guide.
