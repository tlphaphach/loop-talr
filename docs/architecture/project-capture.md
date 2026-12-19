# LoopTalr (`v1.3.1`) — Project Capture & Architectural Baseline

> **Purpose**: Living baseline capturing LoopTalr's implemented features, domain concepts, hard-won architectural invariants, and modernization gaps as of `v1.3.1` (`2026-12-13`), serving as the foundation for evolving LoopTalr into a **Multi-Channel Automated Content Factory**.

---

## 1. Project Identity & Core Principles

LoopTalr is a **100% offline, 100% free** Vietnamese audio-story video studio built for creators who want to turn a rough story idea (typed or dictated) or a pasted script into a ready-to-upload MP4 video with Vietnamese narration, branded overlays, background music, and looping video backgrounds.

| Dimension | Current Implementation (`v1.3.1`) |
| :--- | :--- |
| **Backend** | FastAPI + Uvicorn + SQLite (`aiosqlite` in WAL mode with `FOREIGN KEY` enforcement), Python 3.12+ (`backend/main.py`) |
| **Frontend** | React + TypeScript + Vite + Tailwind CSS, Warm Storybook Studio UI (`frontend/src/App.tsx`) |
| **Desktop Packaging** | `PyInstaller` (`--windowed`) + `pywebview` zero-terminal wrapper (`packaging/desktop_app.py`) for Windows (`.zip`, `.msi` via WiX v4) & macOS (`.dmg`) |
| **Localization** | Bilingual **Vietnamese / English (`VI | EN`)** across UI (`frontend/src/i18n/`), SSE job progress, and structured `AppError` payloads |
| **Hardware Target** | Consumer laptops with **8 GB+ RAM**, CPU/iGPU-friendly local inference, zero cloud subscriptions or API keys |

### Non-Negotiable Core Principles
1. **100% Offline-First & Zero-Cost**: Local LLM (`llama-server` + `Gemma 4 E4B` or Ollama), local STT (`faster-whisper`), local TTS (`VieNeu-TTS` / `Piper`), and local `FFmpeg`. Network is only used for on-demand local model/runtime downloads.
2. **Consumer-Hardware Safety**: Single heavy-job serialization, single-model TTS RAM management, idle LLM unloading, and fast stream-copy video looping prevent OOM crashes on 8–16 GB machines.
3. **Diagnostic Transparency**: Every HTTP request and background job carries a 12-char `trace_id` logged to `looptalr.log` and surfaced in UI error banners.

---

## 2. Release Evolution & Feature Inventory (`v0.1.0` → `v1.3.1`)

| Version | Milestone Summary |
| :--- | :--- |
| **`v0.1.0`–`v0.4.0`** | Core 5-step wizard, SQLite persistence, SSE job runner, Ollama + Piper/VieNeu TTS, FFmpeg mezzanine + concat-demuxer stream-copy, `faster-whisper` STT, cooperative job cancellation, branded desktop icons. |
| **`v1.0.0`** | First GA desktop release; hardened macOS `.dmg` packaging (disabled UPX on macOS, `ditto` staging, `codesign --verify --deep --strict`, `--smoke-test`, bilingual first-launch `xattr -cr` guide). |
| **`v1.1.0`** | Upgraded local AI to **`Gemma 4 E4B` (`Q4_K_M`)** via managed `llama-server`; added **Story Harness** (4-tier world-state memory, Narrative Bridge, POV lock, per-scene checkpoints); **Warm Storybook Studio UI** revamp; persisted `target_words` (`300–100,000`); Dashboard search & status filters; mid-stream AI cancellation. |
| **`v1.2.0`** | **YouTube 16:9 Video Template** (`blur` / `black` fill, auto-fitting channel name, saved channel presets, phase-locked animated English `Subscribe` badge); **Step 2 Intro Voice-Over** (≤ 100 words → `intro_narration.wav`); **Thumbnail Intro** (`1–10s`) + `1280×720` thumbnail export; **Background Music (BGM)** (`1–50%` volume, `from_start` / `after_intro`). |
| **`v1.3.0`–`v1.3.1`** | **Unified Canvas Sticker System** (up to 8 draggable/resizable Text, Image, and looping GIF/video stickers; 5 bundled Vietnamese OFL fonts served via `/api/fonts`; `Solid Color` background fill; Brand Presets with copied sticker assets; quick delete controls) + macOS `libharfbuzz` collision fix. |

### Current Feature Breakdown by Stage

1. **Projects Dashboard (`ProjectsDashboard.tsx`, `backend/routers/projects.py`)**
   - Create, rename inline, search by title, filter by status (`draft`, `in_progress`, `completed`), click card to resume at `current_step`, or delete with confirmation.
2. **Step 1 — Story Engine (`StoryStep.tsx`, `backend/routers/story.py`, `backend/providers/llm/`)**
   - **Dual Source**: AI generation (`AutoLLMProvider`: managed `llama-server` with `Gemma 4 E4B Q4_K_M` or local Ollama) or full-width **Paste Pre-written Story** mode.
   - **Voice Dictation**: Offline Vietnamese STT via `FasterWhisperSTTProvider` (`backend/providers/stt/faster_whisper.py`) with FFmpeg 16 kHz mono PCM WAV pre-normalization and MIME-aware recording (`audio/webm` on Windows WebView2, `audio/mp4` on macOS WKWebView).
   - **Story Harness (`backend/providers/llm/harness/`)**: Synthesizes `StoryBible` (`WorldRules`, POV lock, canonical characters, `narrative_bridge`), builds chapter/scene outlines, enforces target word counts (`300–100,000` words) via sliding-window continuation, tracks incremental `WorldState` via `WorldStateReducer` + FTS5-indexed `story_scene_checkpoints`, and supports `"Retry from here"` from any checkpoint.
   - **Cancellation**: Client-disconnect & explicit Cancel button abort generation while preserving partial text.
3. **Step 2 — Narrator (`NarratorStep.tsx`, `backend/routers/narrator.py`, `backend/providers/tts/`)**
   - **Pluggable TTS**: `VieNeu-TTS` (48 kHz, 25 Vietnamese voices, default `Hải Đăng`), `Piper TTS`, plus stubs for `Valtec` and `Vbee`.
   - **Single-Model RAM Manager (`TTSManager`)**: Ensures only one TTS model is loaded in RAM at a time; supports on-demand model download/replacement.
   - **Long-Form Chunked Synthesis (`chunker.py`)**: Splits long scripts into disk-backed WAV chunks for 30–45 minute narrations, concatenates cleanly, and checks `cancel_event` between chunks.
   - **Sample & Intro**: 15-word sample preview with custom `AudioPlayer`; optional **Intro Voice-Over** (≤ 100 words → `intro_narration.wav`); remembered voice defaults in `user_preferences`.
4. **Step 3 — Background & Brand Template (`BackgroundStep.tsx`, `backend/routers/video.py`, `template_overlay.py`)**
   - **Background Video**: Built-in mascot loop (`assets/default-bg.mp4`) or custom upload (`.mp4`, `.mov`, `.mkv`, `.webm`).
   - **Export Presets**: `keep_original`, `youtube_16_9` (`1920×1080`), `tiktok_9_16`.
   - **16:9 Template & Unified Canvas Stickers**: Center any source aspect ratio over `blur`, `black`, or `solid` fill; up to 8 interactive Text/Image/GIF stickers (`StickerItem`) with drag, resize, opacity, rotation, mirror, duplicate, quick delete, and 5 bundled Vietnamese OFL fonts (`baloo2`, `be_vietnam_pro`, `nunito`, `patrick_hand`, `playfair`).
   - **Subscribe Badge, Thumbnail Intro & BGM**: Phase-locked animated `Subscribe`/`Subscribed` badge (`state_toggle`, `bounce`, `pulse`, `none`); optional thumbnail intro (`1–10s`, `cover`/`contain_blur`/`contain_black`) + `1280×720` thumbnail export; BGM upload (`1–50%` volume, `from_start` or `after_intro`).
   - **Brand Presets**: Save and 1-click apply full template + sticker assets across projects.
5. **Step 4 — Video Render (`RenderStep.tsx`, `backend/providers/video/ffmpeg.py`)**
   - **Mezzanine + Concat Demuxer**: Encodes overlays/animated stickers onto a single zero-B-frame (`-bf 0`), closed-GOP (`-flags +cgop`), audio-free (`-an`) mezzanine clip, then stream-copies (`-c:v copy`) via FFmpeg concat demuxer across the full narration duration.
   - **Audio Mixing**: `amix normalize=0` with limiter protection keeps narration at 100% loudness while applying exact `1–50%` BGM volume.
   - **Atomic Writes & Cancel**: Writes to `output.tmp.mp4` and atomically renames to `output.mp4` on verification; Cancel terminates FFmpeg immediately and cleans temp files.
6. **Step 5 — Report & Delivery (`ReportPage.tsx`, `backend/routers/report.py`)**
   - Per-step timing breakdown (`step_metrics`), total duration, LLM token accounting (`prompt_tokens`, `completion_tokens`), bounded video preview, one-click Download MP4 & `1280×720` thumbnail, and Open Output Folder.

---

## 3. Core Domain Concepts & Current SQLite Schema

Defined in [`backend/db/database.py`](file:///d:/Software/VibeProjects/loop-talr/backend/db/database.py) and [`backend/schemas.py`](file:///d:/Software/VibeProjects/loop-talr/backend/schemas.py):

- **`projects`**: Flat monolithic row holding project identity (`id`, `title`, `status`, `current_step`), story fields (`story_source`, `prompt_text`, `story_text`, `word_count`, `target_words`, `llm_model`, token counts), narrator fields (`tts_engine`, `tts_voice`, `tts_speed`, `tts_options_json`, `audio_path`, `audio_duration_sec`, `intro_text`, `intro_audio_path`), and video/template fields (`bgm_audio_path`, `thumbnail_path`, `output_thumbnail_path`, `video_template_json`, `bg_video_path`, `export_preset`, `output_video_path`).
- **`step_metrics`**: Per-step execution timing (`story`, `narrator`, `background`, `render`) and JSON metadata.
- **`user_preferences`**: Key-value JSON store (currently holds remembered TTS defaults and `BrandPreset` definitions).
- **`story_bibles`**, **`story_scene_checkpoints`**, **`story_scene_fts`**: Story Harness long-term memory, per-scene world-state snapshots, and SQLite FTS5 full-text search index.
- **`JobRecord` / `JobManager` (`backend/core/jobs.py`)**: In-memory async job runner with SSE event history replay, `cancel_event`, and `heavy_job_semaphore = asyncio.Semaphore(1)`. Jobs are ephemeral and lost on server restart.

---

## 4. Provider Layer & Hard-Won Engineering Decisions

These invariants solved real production issues and **must be preserved** in any future architecture:

1. **Zero-B-Frame Mezzanine + Concat Demuxer (`ffmpeg.py`)**: Raw `-stream_loop -1 -c:v copy` causes black-frame flashes at loop seams; full re-encoding takes minutes/hours. Encoding one short clip with `-bf 0 -flags +cgop -an` and stream-copying via `-f concat -safe 0` delivers seamless loops at stream-copy speed.
2. **Threaded `stderr` Drain + `CREATE_NO_WINDOW`**: Prevents OS pipe buffer deadlocks (4 KB on Windows, 64 KB on macOS) and suppresses console window flashes on Windows.
3. **Atomic Output Writes**: Always render to `output.tmp.mp4` and `os.replace` to `output.mp4` after verification so cancellations or crashes never corrupt valid outputs.
4. **Single-Model RAM Discipline**: `TTSManager` unloads prior TTS engines before loading a new one; `ManagedLlamaServerProvider` unloads idle `llama-server` processes (`llama_idle_timeout_sec = 300`).
5. **FFmpeg Audio Normalization for STT (`faster_whisper.py`)**: Normalizing browser recordings (`WebM`/`MP4`) to 16 kHz mono PCM WAV before Whisper guarantees cross-platform reliability across Windows WebView2 and macOS WKWebView.
6. **macOS `libharfbuzz` Priority & Unsigned Gatekeeper Guidance (`looptalr.spec`, `build_macos_dmg.sh`)**: Pillow's FreeType-enabled `libharfbuzz` must take precedence over PyAV's stripped copy; `--smoke-test` verifies `silero_vad_v6.onnx` and `PIL.ImageFont.truetype` loading.
7. **Structured `AppError` + `trace_id`**: Every error carries bilingual messages, actionable suggestions, and a `trace_id` correlated with `looptalr.log`.

---

## 5. Modernization Gap Matrix → Multi-Channel Automated Factory

| Dimension | Current State (`v1.3.1`) | Target: Multi-Channel Automated Factory (`v2.0`) |
| :--- | :--- | :--- |
| **Channel Identity** | `BrandPreset` stored inside `user_preferences`; TTS defaults are global. | First-class **`Channel`** entity owning brand template, sticker pack, asset pools (BG videos, BGM, thumbnails), voice profile, story profile, export targets, and HITL gate policy. |
| **Workflow Execution** | Manual clicks across 5-step `ProjectWizard.tsx` per project. | Headless, resumable **Episode Pipeline** (`intake → story → narrator → render → package`) with per-stage checkpoints and configurable **HITL Gates**. |
| **Queue & Concurrency** | In-memory `JobManager` (`Semaphore(1)`); lost on restart. | **SQLite-backed persistent job queue** (crash-recoverable) with **Stage-Batched Local Execution** to maximize throughput without LLM/TTS RAM thrash. |
| **Intake & Planning** | Single prompt or paste per project. | **Batch CSV/JSON import**, **Topic Backlog**, and local LLM **AI Series Planner** generating multi-episode arcs. |
| **UI Architecture** | Projects Dashboard + 5-step Wizard. | **Factory-First Redesign**: Unified **Channel & Episode Pipeline Board** + Inspector Drawers + Channel Canvas Designer. |
| **Delivery & Ops** | Single MP4 + thumbnail download per project. | Structured episode delivery bundle (MP4, `1280×720` thumbnail, local SEO metadata JSON/Markdown, folder drop) + Factory throughput/failure analytics & DLQ retry. |
