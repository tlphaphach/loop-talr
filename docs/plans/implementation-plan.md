# LoopTalr v1 — Implementation Plan

> **Status**: Draft for User Review  
> **Target Audience**: Vietnamese storytellers & content creators (YouTube / TikTok)  
> **Core Principle**: Zero-cost, offline-first, clutter-free, resilient 3-step pipeline

---

## 1. Goal & Aligned Decisions

**LoopTalr** turns a story idea (text or voice) into a ready-to-upload Vietnamese narrated video paired with a looping background video—completely offline and at zero cost.

| Area | Aligned Decision |
| --- | --- |
| **Form Factor & Tech Stack** | Local Web App: **FastAPI (Python 3.12)** + **React + Vite + TypeScript + Tailwind CSS** |
| **Offline LLM (Step 1)** | **Local Ollama** (default: `qwen2.5:3b`, ~2 GB) behind swappable `LLMProvider`. **NOT pre-packed** in the repo/installer—downloaded on-demand on first AI run into Ollama's local cache (`~/.ollama/models`) and cached for offline use thereafter (optional if using Paste Story). |
| **Offline Voice Input (STT)** | **Local `faster-whisper`** (`base` / `small` int8 CPU, ~150–250 MB) from browser `MediaRecorder` behind `STTProvider` |
| **Swappable TTS (Step 2)** | Single Python env with **Piper TTS** ready out of the box; **VieNeu-TTS** & **Valtec-TTS** as optional adapters with **lazy load/unload** (max 1 model in RAM) + graceful UI install prompts; **Vbee** stubbed for next milestone |
| **Video & Rendering (Step 3)** | **Keep Original** (FFmpeg stream-copy loop: ~1–2s) + **YouTube (16:9)** & **TikTok (9:16)** presets (CPU `libx264`). **No GPU hardware rendering** in v1 |
| **Default Brand Assets** | Background: `references/talking-mascot-bg.mp4` · Logo: `references/loop-talr-logo.png` |
| **Visual Style & Accessibility** | **Clean, modern, cute cartoonish vibe** featuring the yellow alien-cat mascot (`references/loop-talr-logo.png`). **Relaxed, low-glare warm yellow palette** (`#FFFDF5` warm cream canvas, `#FFFFFF` & `#FFF8DF` cards with subtle `1px solid #EDE1B8` warm borders and soft diffused shadows, `#F6B900` sunny yellow primary buttons, `#1E1B3A` high-contrast deep indigo-ink text `>13:1` WCAG AAA contrast, `#E85D68` coral & `#6C7AE0` periwinkle accents) designed for **low-vision comfort** (`≥18px` rounded Vietnamese-friendly `Be Vietnam Pro` typography, `≥48px` comfortable buttons, clear focus rings). |
| **UI Language** | Bilingual **Vietnamese + English** toggle (lightweight JSON i18n) |
| **Persistence & Projects** | Local **SQLite** + outputs stored in OS-standard app data (`~/Library/Application Support/LoopTalr` on macOS, `%LOCALAPPDATA%\LoopTalr` on Windows, `~/.local/share/LoopTalr` on Linux) |
| **Packaging & Launch** | **Zero-terminal double-click app** via `PyInstaller (--windowed)` + `pywebview` (native OS WebView, no Chromium bloat), packaged as **`.dmg`** (macOS), **`.msi`** & **portable `.zip`** (Windows). |
| **Local Environment Note** | `Python 3.12`, `Node.js`, and `npm` are already installed. `imageio-ffmpeg` will be bundled as an automatic FFmpeg fallback; System Health pill will guide Ollama + `qwen2.5:3b` setup when needed. |

---

## 2. Functional Requirements

### FR-1: Project & Story Management
- Treat every working session as a persisted **Project** (`id`, `title`, `status`: `draft | in_progress | completed`, `current_step`, `created_at`, `updated_at`) stored in SQLite + `./outputs/<project-id>/`.
- Provide a **Projects Dashboard** where the user can:
  - Create a new project.
  - Browse all existing projects (with status badge, word count, updated time, and thumbnail/preview).
  - Open any project to **review** its report/output or **rework** any step (e.g., edit the story, re-synthesize with a different voice, or swap the background video).
  - Rename or delete projects (cleaning up `./outputs/<project-id>/` on delete).

### FR-2: Session Resume & Auto-Remembered Narrator Settings
- **Seamless Session Resume**: Auto-save project state (input prompt, generated/pasted story, current step, generated audio path, selected background, export preset, and step timings) on every meaningful change. Closing and reopening the browser/app resumes the active project right where the user left off—without requiring re-prompting or re-inputting.
- **Auto-Remembered Step 2 (Narrator) Properties**:
  - Automatically persist the user's selected TTS **engine**, **voice**, **speed**, and **engine-specific properties** both on the project and as **global user defaults** (`user_preferences` table).
  - When opening Step 2 on a new or resumed project, all previously used TTS properties are automatically pre-filled and ready—the user simply reviews/confirms and clicks **Generate** (or adjusts if desired).

### FR-3: 3-Step Core Workflow
1. **Step 1 — Story Module**:
   - **Generate with AI**: Accepts text prompt or offline voice input (`MediaRecorder` → `faster-whisper` Vietnamese transcription) using free-tier local Ollama (`qwen2.5:3b`). Streams text live into an editable editor.
   - **Paste Story**: Allows pasting any pre-written story directly.
   - **5,000-Word Cap**: Live word counter with strict **5,000-word limit** (~30–40 min Vietnamese narration at ~130–160 words/min) and clear validation feedback.
2. **Step 2 — Narrator Module**:
   - Swappable TTS engines: **Piper TTS** (default), **VieNeu-TTS**, **Valtec-TTS**, and **Vbee** (planned milestone stub).
   - Dynamic controls per engine (voice, speed `0.5x–2.0x`, and engine-specific options).
   - **Hear Sample**: Synthesizes a short ~15-word Vietnamese preview with the currently selected properties before generating the full narration.
   - **Long-Form Chunked Synthesis (30–45 min safe)**: Synthesizes sentence-by-sentence directly to disk chunks (`./outputs/<project-id>/tmp/chunk_XXXX.wav`) and concatenates via FFmpeg concat demuxer so RAM stays flat even for 45-minute narrations, with chunk-level resume if interrupted.
3. **Step 3 — Background & Render Module**:
   - Uses `references/talking-mascot-bg.mp4` as the default background video.
   - Allows uploading custom background videos (`.mp4`, `.mov`, `.mkv`, `.webm`), validated via `ffprobe`.
   - Automatically loops the background video to match the narration's exact playback duration.
   - Export presets: **Keep Original** (fastest stream-copy), **YouTube (16:9)**, **TikTok (9:16)**.

### FR-4: Industry-Standard Error Handling & Debugging
- Global FastAPI exception middleware + React `ErrorBoundary` ensure no unhandled crash.
- Every error receives a unique `trace_id` (UUID), writes full structured tracebacks to rotating JSON logs (`./logs/looptalr.log`, 5 MB × 3), and returns a localized (VI/EN) error card with actionable recovery steps and a **Copy Diagnostic ID** button.

### FR-5: Informative Progress Tracking
- Show both **overall workflow progress** and **what the tool is doing under the hood** in real time via Server-Sent Events (SSE) (detailed in Section 6).

### FR-6: Report Page
- Displays:
  - Time spent on **each step** (Story, Narrator, Background, Render).
  - **Total workflow duration**.
  - **AI token usage** (prompt, completion, total — or `N/A (Pasted)` if AI was not used).
  - **Final output location**: Embedded video player, exact local file path, **Download MP4**, and **Open Output Folder** button.

---

## 3. Non-Functional Requirements

- **NFR-1 — Response Time**: `< 200 ms` for all non-AI REST endpoints (project CRUD, preferences, health check, TTS catalog, report retrieval) via async FastAPI + `aiosqlite`.
- **NFR-2 — Modern, Clutter-Free, Low-Vision-Friendly UI/UX**: Multi-screen focused wizard + Projects Dashboard; never cram all steps into one single screen. Designed with a clean, modern soft-elevation aesthetic (subtle `1px` warm borders, soft diffused shadows, cute mascot accents from `references/loop-talr-logo.png`) on a relaxed, low-glare warm yellow palette (`#FFFDF5` / `#FFF8DF`), high-contrast deep indigo-ink text (`#1E1B3A`, `≥ 7:1` contrast), large readable `≥ 18px` `Be Vietnam Pro` typography, and `≥ 48px` interactive targets for low-vision comfort.
- **NFR-3 — Strict Video Framing ("DO NOT render video outside the frame!")**:
  - **UI Layer**: Every `<video>` preview and final player MUST be strictly contained inside a bounded frame (`overflow-hidden`, `object-contain`, explicit aspect-ratio and max-height limits) so video never overflows, bleeds, or renders outside its container.
  - **FFmpeg Render Layer**: Never crop or push visual content outside the target frame boundaries. For **YouTube (16:9)** and **TikTok (9:16)** presets, use safe containment (`scale=W:H:force_original_aspect_ratio=decrease` + `pad=W:H:(ow-iw)/2:(oh-ih)/2:black`) so 100% of the source video stays cleanly inside the output frame, verified by `ffprobe` dimension checks.
- **NFR-4 — System Resilience (including 30–45 min Long-Form Videos)**:
  - Zero unhandled crashes.
  - **No RAM / CPU / Disk Overflow**: Single-model TTS RAM manager (explicitly unloads previous model + `gc.collect()`), `asyncio.Semaphore(1)` heavy-job lock, disk-backed chunked TTS synthesis, `psutil` pre-flight warnings (`< 1.5 GB` RAM or `< 4 GB` disk) and hard blocks (`< 500 MB` RAM or `< max(2 GB, estimated_output_size * 1.5)` disk for 30–45 min renders), plus automatic temp chunk cleanup.
- **NFR-5 — Architecture & Scalability**:
  - Built for local offline execution with clean `StorageService` and `Database` seams so it can scale to a remote service later without rewriting business logic.
  - Minimal footprint, lightweight, easy to maintain (no over-engineering).
  - Pluggable interfaces (`LLMProvider`, `STTProvider`, `TTSProvider`, `VideoComposer`) and extensible step registry for future steps (e.g., auto-subtitles, background music).
- **NFR-6 — Cross-OS Compatibility**: Priority **macOS > Windows > Linux** using `pathlib`, cross-platform folder opener (`open` / `explorer` / `xdg-open`), and bundled `imageio-ffmpeg` fallback.
- **NFR-7 — Zero-Terminal Desktop Experience & Native Installers**:
  - End users MUST NEVER need to open a terminal or run CLI commands to install or launch LoopTalr.
  - Double-clicking `LoopTalr.app` (macOS) or `LoopTalr.exe` (Windows) starts the local FastAPI server in-process on a free port (`127.0.0.1`) and opens the UI inside a native window (`pywebview`).
  - Distributed as **`.dmg`** (macOS) and **`.msi`** + **portable `.zip`** (Windows), keeping installer size lightweight (~80–120 MB) by downloading AI/TTS models on first use into the OS app-data folder.

---

## 4. System Architecture

```mermaid
flowchart TB
    subgraph UI["Frontend (React + Vite + TypeScript + Tailwind)"]
        Dash["Projects Dashboard\n(Create, Resume, Rework, Delete)"]
        Wiz["Focused 5-Stage Wizard\n1. Story → 2. Narrator → 3. Background → 4. Render → 5. Report"]
        SSE["3-Layer SSE Progress + Collapsible Under-the-Hood Log"]
    end

    subgraph API["Backend (FastAPI + asyncio)"]
        Router["REST API (<200ms non-AI) + SSE Stream"]
        Guard["psutil Resource Guardrails + Global trace_id Error Handler"]
        Orch["Extensible Pipeline Orchestrator + Auto-Save State"]

        subgraph Providers["Swappable Provider Interfaces"]
            LLM["LLMProvider\n(Ollama qwen2.5:3b default)"]
            STT["STTProvider\n(faster-whisper offline)"]
            TTS["TTSProvider + Single-Model RAM Manager\n(Piper | VieNeu-TTS | Valtec-TTS | Vbee stub)"]
            VID["VideoComposer\n(FFmpeg stream-copy + safe 16:9 / 9:16 containment)"]
        end
    end

    subgraph Storage["Local Storage (Remote-Ready Seam)"]
        DB[("SQLite\nlooptalr.db")]
        FS["./outputs/<project-id>/\n./logs/looptalr.log"]
    end

    UI <-->|HTTP / SSE| Router
    Router --> Guard --> Orch
    Orch --> Providers
    Orch --> Storage
```

---

## 5. Key Design Evaluations

### Hardware Rendering Evaluation (`NFR-6`)
> [!IMPORTANT]
> **Verdict: Skip GPU hardware rendering in v1.** Use **FFmpeg stream-copy** for matching videos and **CPU `libx264`** only when resizing/padding to 16:9 or 9:16.

| Option | Speed (30–45 min video) | Complexity | Cross-OS Reliability (macOS / Win / Linux) |
| --- | --- | --- | --- |
| **FFmpeg Stream Copy (`-stream_loop -1 -c:v copy`)** *(Keep Original)* | **~3–10 seconds** | Very Low | 100% deterministic; near-zero CPU & RAM |
| **2-Step Pre-Frame + Stream Copy** *(16:9 / 9:16 safe-contain)* | **~5–15 seconds** (re-encodes short clip once on CPU, then stream-copies loop) | Low | 100% deterministic; near-zero RAM; zero driver issues |
| **Naive Full-Length CPU Re-encode** | ~3–8 minutes | Low | Deterministic, but slow & high sustained CPU |
| **GPU Hardware Encoding** (`videotoolbox`, `nvenc`, `qsv`, `amf`, `vaapi`) | ~30–90 seconds | **High** (5 vendor codecs, probing, pixel-format quirks) | Fragile on Windows drivers & headless Linux |

**Why**: Because LoopTalr loops a short background clip, even a **30–45 minute video** finishes in **~5–15 seconds** by pre-framing the short clip once (`scale` + `pad`) and then looping it with `-stream_loop -1 -c:v copy`—using FFmpeg `-progress pipe:1` for live SSE progress and zero GPU driver complexity.

### Packaging & Distribution Evaluation (`NFR-7`)
> [!TIP]
> **Verdict: `PyInstaller (--windowed)` + `pywebview`** — native OS WebView window, zero terminal, lightweight (~80–120 MB), and preserves our FastAPI + React remote-ready architecture with no Rust or Electron overhead.

| Option | Installer Size | Zero Terminal? | Maintenance & Build Complexity |
| --- | --- | --- | --- |
| **`PyInstaller` + `pywebview`** *(Recommended)* | **~80–120 MB** | Yes (uses macOS WebKit / Windows WebView2) | **Low** — 100% Python + existing React/Vite bundle; builds `.dmg`, `.msi`, `.zip` cleanly |
| **Tauri + Python Sidecar** | ~100–140 MB | Yes | Medium-High (adds Rust toolchain + sidecar IPC lifecycle) |
| **Electron + Python Backend** | ~220–280 MB | Yes | Medium-High (bundles full Chromium; heavy RAM/disk footprint) |

---

## 6. UX Flow & Progress Transparency

1. **Top Navigation Bar**: LoopTalr logo, **Projects** button, active project title, **VI / EN** toggle, and **System Health pill** (green/amber/red for RAM, Disk, Ollama, FFmpeg).
2. **Projects Dashboard**: Card list of saved projects with status, last edited step, word count, and one-click **Resume** / **View Report** / **Delete**.
3. **5-Stage Focused Wizard**:
   - **Step 1 (Story)**: Toggle **AI Generate** (text + mic button) vs **Paste**, live 5,000-word counter, auto-saved draft.
   - **Step 2 (Narrator)**: Engine cards (`Piper`, `VieNeu-TTS`, `Valtec-TTS`, `Vbee — Coming Soon`). Previously selected engine/voice/speed/properties are **pre-filled automatically**; **Hear Sample** button + **Confirm & Generate Narration**.
   - **Step 3 (Background)**: Bounded preview of `talking-mascot-bg.mp4` or custom upload, loop multiplier badge, and Export Preset (`Keep Original`, `YouTube 16:9`, `TikTok 9:16`).
   - **Step 4 (3-Layer Progress UX)**:
     - *Layer 1*: Overall workflow stepper.
     - *Layer 2*: Human-friendly live stage timeline via SSE (e.g., *"Synthesizing sentence 7/16 (44%)" → "Looping background video"*).
     - *Layer 3*: Collapsible **"Under the Hood"** technical drawer (collapsed by default) showing `trace_id`, chunk latency, FFmpeg speed, and RAM usage.
   - **Step 5 (Report)**: Per-step time breakdown, total time, AI token count, bounded video player, local file path, **Download MP4**, and **Open Folder**.

---

## 7. Data & Persistence Model (SQLite)

- **`projects`**: `id` (UUID), `title`, `status` (`draft | in_progress | completed`), `current_step` (`1..5`), `story_source` (`ai | paste`), `prompt_text`, `story_text`, `word_count`, `llm_model`, `prompt_tokens`, `completion_tokens`, `tts_engine`, `tts_voice`, `tts_speed`, `tts_options_json`, `audio_path`, `audio_duration_sec`, `bg_video_path`, `export_preset`, `output_video_path`, `created_at`, `updated_at`.
- **`step_metrics`**: `id`, `project_id` (FK), `step_name` (`story | narrator | background | render`), `started_at`, `ended_at`, `duration_ms`, `metadata_json`.
- **`user_preferences`**: `key` (PK, e.g., `default_tts_config`, `ui_language`), `value_json`, `updated_at`.

---

## 8. Proposed Directory Structure

```text
loop-talr/
├── AGENTS.md                       # Workspace rules (including plan format standard)
├── README.md
├── pyproject.toml                  # Python 3.12 project + optional [tts-vieneu], [tts-valtec]
├── docs/
│   └── plans/
│       └── implementation-plan.md  # This plan
├── references/
│   ├── loop-talr-logo.png
│   ├── talking-mascot-bg.mp4
│   └── ui_design_references/       # Google Stitch UI drafts & screen exports (Phase 1)
├── assets/
│   ├── logo.png                    # Optimized copy of references/loop-talr-logo.png
│   └── default-bg.mp4              # Copy of references/talking-mascot-bg.mp4
├── backend/
│   ├── main.py                     # FastAPI app, SPA static serving, global trace_id handler
│   ├── config.py                   # Pydantic settings
│   ├── logging_config.py           # Rotating JSON logger + trace_id contextvar
│   ├── db/                         # aiosqlite connection, schema, repositories
│   ├── core/                       # errors.py, health.py, jobs.py (SSE), storage.py
│   ├── providers/
│   │   ├── llm/                    # base.py, ollama.py
│   │   ├── stt/                    # base.py, faster_whisper.py
│   │   ├── tts/                    # base.py, manager.py, piper.py, vieneu.py, valtec.py, vbee.py
│   │   └── video/                  # ffmpeg.py (stream-copy + safe 16:9 / 9:16 containment)
│   └── routers/                    # health, projects, story, narrator, video, events, preferences
├── frontend/
│   ├── package.json                # React + Vite + TypeScript + Tailwind CSS
│   └── src/
│       ├── i18n/                   # en.json, vi.json
│       ├── components/             # Stepper, HealthPill, ProgressDrawer, VideoFrame, ErrorBoundary
│       └── pages/                  # ProjectsDashboard, StoryStep, NarratorStep, BackgroundStep, RenderStep, ReportPage
├── scripts/
│   ├── dev_start.py                # Dev-only launcher (starts FastAPI + Vite/browser)
│   └── setup_tts.py                # Optional helper to install VieNeu-TTS / Valtec-TTS models
├── packaging/
│   ├── desktop_app.py              # Zero-terminal entry point (FastAPI thread + pywebview window)
│   ├── looptalr.spec               # PyInstaller --windowed spec (macOS .app / Windows .exe)
│   ├── build_macos_dmg.sh          # Packages LoopTalr.app into LoopTalr-macos.dmg
│   └── build_windows.ps1           # Packages LoopTalr.exe into .msi (WiX) & portable .zip
├── .github/
│   └── workflows/
│       └── build-release.yml       # Automated macOS (.dmg) & Windows (.msi/.zip) builds
└── tests/                          # pytest suite (latency, word cap, resume, TTS RAM, video framing, errors)
```

---

## 9. Phased Roadmap & Estimated Effort (Using Antigravity)

| Phase | Scope | Est. Effort |
| --- | --- | --- |
| **Phase 1: UI Design & Visualization (Google Stitch)** | Draft all core screens (Projects Dashboard, Step 1 Story, Step 2 Narrator, Step 3 Background, Step 4 Progress, Step 5 Report) using Google Stitch; save design references/exports to `references/ui_design_references/` for user visual approval before coding UI. | **~1 hr** |
| **Phase 2: Foundation, Projects & Resilience** | Python env, FastAPI skeleton, SQLite schema (`projects`, `step_metrics`, `user_preferences`), `StorageService`, rotating JSON logging + `trace_id`, `psutil` health checks, SSE job runner, React/Vite/Tailwind scaffold + VI/EN i18n + Projects Dashboard + Stepper shell. | **~2 – 2.5 hrs** |
| **Phase 3: Step 1 — Story, Auto-Save & Offline STT** | `LLMProvider` (`OllamaLLMProvider` streaming + token counts), `STTProvider` (`FasterWhisperSTTProvider`), 5,000-word cap, auto-save & session resume, Story Wizard UI (AI + Mic + Paste). | **~1.5 – 2 hrs** |
| **Phase 4: Step 2 — Swappable TTS & Remembered Defaults** | `TTSProvider` + Single-Model RAM Manager, chunked disk-backed synthesis for 30–45 min stories, `PiperTTSProvider` (out of the box), `VieNeuTTSProvider` & `ValtecTTSProvider` adapters, `VbeeTTSProvider` stub, auto-remembered global & per-project TTS preferences, Hear Sample & Full Narration UI. | **~2 – 2.5 hrs** |
| **Phase 5: Step 3 — Background, Safe Framing & Render** | Bundle `talking-mascot-bg.mp4` + `loop-talr-logo.png`, `ffprobe` validation, 2-step pre-frame + stream-copy loop (`NFR-3`), FFmpeg `-progress` SSE 3-layer progress UI with Under-the-Hood drawer. | **~1.5 hrs** |
| **Phase 6: Report Page, Packaging & Verification** | Report Page (step timings, total time, tokens, bounded player, download & open-folder), `PyInstaller + pywebview` zero-terminal desktop wrapper + `.dmg` / `.msi` / portable `.zip` build scripts + CI release workflow, full `pytest` suite & frontend build verification, updated `README.md`. | **~2 – 2.5 hrs** |
| **Total (v1 End-to-End)** | **Complete offline-first LoopTalr v1 + Native Installers** | **~10 – 12 hours** |

---

## 10. Verification Plan

### Automated Tests (`pytest` + Frontend Build)
1. **Non-AI Latency**: Assert `/api/health`, `/api/projects`, `/api/preferences`, and `/api/tts/engines` respond in `< 200 ms`.
2. **Project & Session Resume**: Create a project, save Step 1 & Step 2 state, reload from SQLite, and assert all fields + remembered TTS preferences restore accurately without re-prompting.
3. **5,000-Word Cap**: Assert stories `> 5,000` words are rejected with localized error + `trace_id`.
4. **Single-Model TTS RAM Manager**: Assert swapping engines unloads the previous model before loading the next.
5. **Strict Video Framing (`NFR-3`)**: Render a 2s clip with a 5s silent WAV under `Keep Original`, `YouTube 16:9`, and `TikTok 9:16`; verify via `ffprobe` that output duration matches audio (~5s) and exact frame dimensions (`1920x1080` / `1080x1920`) contain the full video without overflow.
6. **Error Handling**: Assert unhandled exceptions return `{ error_code, message_en, message_vi, suggestion, trace_id }` without crashing FastAPI.
7. **Frontend**: `npm run build` and `npx tsc --noEmit` succeed with zero errors.

### Manual Verification
1. Double-click the packaged `LoopTalr.app` (macOS `.dmg`) or `LoopTalr.exe` (Windows `.msi` / portable `.zip`); verify it launches cleanly in its own window with **no terminal**, displaying the logo, VI/EN toggle, and System Health pill.
2. Create a project, close the browser mid-flow, reopen, and verify the session resumes cleanly with Step 2 TTS settings pre-filled.
3. Verify all `<video>` previews and players stay strictly inside their UI frames across desktop and narrow viewports.
4. Complete a full run and inspect the Report Page (per-step times, total time, tokens, Download, Open Folder).

---

## 11. Review Comments

<!-- Add your comments, questions, or requested edits below before we start Phase 1! -->

- **Resolved**:
  1. Ollama `qwen2.5:3b` (~2 GB) is downloaded on-demand on first AI run (not pre-packed).
  2. Phase 1 is **Google Stitch UI Design & Visualization**, storing outputs in `references/ui_design_references/`.
  3. Architecture updated for **30–45 minute videos** (disk-backed chunked TTS synthesis, 2-step pre-frame + stream-copy render, dynamic disk-space guardrails).
  4. Story word cap raised to **5,000 words** (~30–40 min Vietnamese narration).
  5. Added **zero-terminal desktop packaging** (`PyInstaller + pywebview`) distributed as **`.dmg`** (macOS), **`.msi`**, and **portable `.zip`** (Windows) in `NFR-7`, Section 5, Section 8, and Phase 6.
  6. Added **clean, modern, cute yellow visual language & low-vision-friendly palette** (`Section 1` & `NFR-2`) anchored by `references/loop-talr-logo.png`.
- **Phase 1 Complete**: Clean, modern Google Stitch UI designs saved to `references/ui_design_references/`. Ready for your approval to start **Phase 2 (Foundation, Projects & Resilience)**!
