# LoopTalr 🎙️🎬

**Turn any story idea into a Vietnamese narrated YouTube or TikTok video — 100% offline, 100% free.**

LoopTalr is a zero-cost, offline-first local web & desktop application built for Vietnamese storytellers and content creators. It turns a rough story idea (typed or spoken), or a pasted script up to 5,000 words, into a ready-to-upload MP4 video with Vietnamese narration and a looping background video.

---

## Key Features

- **5-Stage Focused Wizard**: `1. Story → 2. Narrator → 3. Background → 4. Render → 5. Report`
- **Offline AI & Voice Input (Step 1)**: Generate Vietnamese stories locally via **Ollama** (`qwen2.5:3b`, downloaded on-demand on first AI run), dictate ideas offline with **`faster-whisper`**, or paste a pre-written story (5,000-word cap).
- **Swappable Vietnamese TTS (Step 2)**: **Piper TTS** ready out of the box, plus optional **VieNeu-TTS** and **Valtec-TTS** adapters with a Single-Model RAM Manager, chunked disk-backed synthesis for 30–45 minute narrations, 15-word sample preview, and auto-remembered voice settings.
- **Safe-Framed Background & Fast Render (Steps 3–4)**: Built-in talking-mascot loop (`assets/default-bg.mp4`) or custom upload (`.mp4`, `.mov`, `.mkv`, `.webm`), **Keep Original** (stream-copy), **YouTube (16:9)**, and **TikTok (9:16)** safe-containment presets with real-time 3-layer SSE progress.
- **Report Page (Step 5)**: Per-step time breakdown, total workflow duration, AI token usage, bounded video preview, one-click **Download MP4**, and **Open Output Folder**.
- **Low-Vision-Friendly & Bilingual (`VI | EN`)**: Warm cream canvas (`#FFFDF5`), high-contrast indigo ink (`#1E1B3A`), `Be Vietnam Pro` typography, `≥48px` buttons, and automatic SQLite session resume.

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
