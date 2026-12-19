# LoopTalr — User Walkthrough & Guide 🎙️🎬

**Turn any story idea into a Vietnamese narrated YouTube or TikTok video — 100% offline, 100% free.**

LoopTalr is built for Vietnamese storytellers and content creators who want a calm, distraction-free workspace to go from a rough story idea to a ready-to-upload narrated video—with **no subscriptions, no cloud uploads, and no lost progress**.

---

## Why Creators Love LoopTalr

- **Zero Cost & Completely Offline**: Runs locally on your computer with free-tier AI, offline voice input, local Vietnamese Text-to-Speech, and FFmpeg video merging.
- **Designed for Eye Comfort**: Warm, low-glare cream canvas (`#FFFDF5`), high-contrast deep indigo text (`#101028`), large readable `Be Vietnam Pro` typography, sage-emerald status indicators (`#10B981`), and comfortable `44px–48px` buttons.
- **Never Lose Your Work**: Every edit, step change, and setting is automatically saved to your local library. Close the app mid-story and pick up right where you left off.
- **Bilingual (`VI | EN`)**: Switch effortlessly between Vietnamese and English at any time from the top bar.

---

## Visual Tour

### 0. Multi-Channel Automated Content Factory (`v2.0`)

LoopTalr v2.0 introduces a **Factory-First Control Plane** so creators can manage multiple YouTube & TikTok channels, batch-import or AI-plan entire series, and automate Story → Narrator → Render → Delivery **100% offline**:

- **Pipeline Board (`Pipeline Board`)**: View every episode across 7 live stages (**Backlog**, **Story**, **Needs Review**, **Narrator**, **Render**, **Completed**, **Failed / DLQ**) in Kanban or Table view. Filter by channel, search, or click **Run All Backlog** to enqueue batches.
- **Stage-Batched Local Queue**: The live **Queue Status Bar** (`Factory Active` / `Pause` / `Resume`) groups pending `Story` jobs while `Gemma 4 E4B` is warm, unloads LLM before running `Narrator` jobs with `VieNeu-TTS`, and then renders with `FFmpeg`—keeping 8–16 GB RAM laptops fast and OOM-free.
- **Channel Studio (`Channel Studio`)**: Configure each channel's **Story Profile**, **Voice & Automation** (with per-channel HITL approval gates: `Full Auto`, `Review After Story`, `Review Before Render`, `Review Before Publish`), **16:9 Template & Unified Canvas Stickers**, and reusable **Asset Library** (background loops, BGM tracks, thumbnail templates with round-robin/random rotation).
- **Batch Intake & AI Series Planner**: Click **`Batch Intake / Series`** to import CSV batches (`title,prompt,target_words,priority`) or generate cohesive multi-episode series plans with the local LLM.
- **Episode Inspector & Structured Delivery**: Click any episode card to open the **Episode Inspector Drawer**—edit scripts, approve/reject HITL gates, preview narration/MP4, inspect generated Vietnamese SEO metadata (`metadata.json` / `metadata.md`), and open the self-contained delivery folder.
- **Factory Ops & Dead-Letter Queue (`Factory Ops`)**: Track per-channel throughput, local LLM token usage, and retry failed jobs by `trace_id` in one click.

---

### 1. Your Story Projects Dashboard

When you open LoopTalr, you land on the **Projects Dashboard**—a clean home base for all your stories:

![LoopTalr Projects Dashboard](screenshots/dashboard.png)

**What you can do here:**
- **Start a New Story**: Click **`+ New Project`** in the top-right corner to open a fresh 5-stage workspace.
- **Check System Readiness**: The **`Offline Ready · RAM OK`** pill in the top bar gives you an instant green/amber/red health check. Click it anytime to inspect your available RAM, free disk space, FFmpeg status, and local AI model readiness.
- **Switch Language (`VI | EN`)**: Toggle between **Vietnamese** and **English** with one click—your preference is remembered automatically.
- **Search & Filter Your Library**: Use the search bar (`Search stories...`) and status filter pills (**All**, **In Progress**, **Completed**, **Draft**) to jump straight to any project.
- **Track Every Story at a Glance**: Each clickable project card displays its status (**Draft**, **In Progress**, or **Completed**), current word count, last active step, and last updated time.
- **Resume, Rename, or Clean Up**:
  - Click anywhere on a card or click **`Resume`** (or **`View Report`** for completed videos) to jump straight back into your project.
  - Use the **pencil icon** to rename a story inline, or the **trash icon** to delete a project along with its temporary files.

---

### 2. The 5-Stage Story Wizard

Opening or creating a project brings you into the focused **5-Stage Wizard**, designed so you only see one clear task at a time:

![LoopTalr 5-Stage Story Wizard](screenshots/wizard.png)

**How the workspace helps you stay in flow:**
1. **Unified Title & Auto-Save**: Click the pencil icon next to your project title to rename it anytime, see your live word count pill, and confirm your work is safely stored locally with the sage-emerald **`Auto-saved ✓`** badge in the top bar.
2. **Zero-Scroll 5-Stage Stepper**: Jump between stages (**1. Story → 2. Narrator → 3. Background → 4. Render → 5. Report**) in the unified header strip or use **`Back`** / **`Next`** at the bottom of the workspace.
3. **What Each Stage Does**:
   - **Step 1 — Story (Live!)**:
     - Switch between **Generate with AI (Offline)** (zero-setup built-in `llama-server` + `Gemma 4 E4B` `Q4_K_M` downloaded on-demand on first AI run on Windows & macOS, or local Ollama if already running) and **Paste Pre-written Story** (which expands the Story Editor to full width for distraction-free writing).
     - Use **Voice Input · Offline** (`faster-whisper`) to dictate your story idea in Vietnamese directly from your microphone.
     - Choose a quick preset (**Short ~1,000w**, **Medium ~2,500w**, **Long ~4,500w**) or enter any custom target word count (`300–100,000` words) — your selected target word count is automatically persisted with your project before generation starts. Stories over `8,000` words automatically plan chapter-by-chapter, with a collapsible live **Story Outline** preview, **Story Harness** world-state & 4-tier long-term memory (including **Narrative Bridge** resolution for conflicting premises, adaptive continuity checks, and per-beat **"Retry from here"** SQLite checkpoints), anti-repetition + CJK leakage guardrails, and a **Cancel Generation** button to stop AI generation mid-process while keeping partial text, then click **`Next: Narrator`**.
   - **Step 2 — Narrator (Live!)**:
     - **Auto-Remembered Settings**: Your preferred TTS engine, voice, reading speed, and options are saved globally and pre-filled automatically on every new or resumed project.
     - **VieNeu-TTS Default & On-Demand Download/Replace**: **VieNeu-TTS** (`48 kHz` ONNX/CPU, 25 Vietnamese voices, default `Hải Đăng`) is selected by default alongside **Piper TTS** (`Ready · Offline` / `Downloads on First Use`), with **Valtec-TTS** and **Vbee TTS** (`Coming Soon`), all managed by a Single-Model RAM Manager. Model weights download automatically on first use with live progress and can be replaced or re-downloaded anytime inside the app with zero terminal commands.
     - **Hear Sample, Custom Warm Audio Player & Cancel**: Preview a 15-word Vietnamese sample with the built-in warm audio player before clicking **`Confirm & Generate Narration`**, which synthesizes long-form stories (30–45 min safe) sentence-by-sentence to disk with live SSE progress, a **Cancel** button during active generation, and Under-the-Hood diagnostics.
     - **Optional Intro Voice-Over (≤100 words)**: Enter a short spoken hook in the **Intro Voice-Over** box before generating; Step 2 synthesizes `intro_narration.wav` using the same voice & speed so it plays over your Step 3 thumbnail intro.

![LoopTalr Step 2 Narrator](screenshots/narrator.png)

   - **Step 3 — Background & YouTube Video Template (Live!)**:
     - Preview the built-in talking-mascot loop (`1280×720`) or drag-and-drop your own custom background video (`.mp4`, `.mov`, `.mkv`, `.webm`) in **any aspect ratio** (`9:16`, `1:1`, `4:3`, `16:9`), automatically validated with FFmpeg/FFprobe.
     - Enable **YouTube 16:9 Video Template** for an instant interactive 16:9 canvas: center your video without cropping over **Blurred Video**, **Black Bars**, or **Solid Color** (pastel & custom swatches), and display a continuously looping English **`Subscribe` / `Subscribed`** badge in the bottom-right corner.
     - **Unified Canvas Stickers (Text, Image & GIF)**: Add up to 8 draggable, resizable stickers (default 1/5 canvas width) directly on the 16:9 preview—choose **Text** (5 bundled Vietnamese fonts, font size, text color, pill/rounded/circle/none shapes, sticker color), **Image** (transparent PNG/WebP stickers), or **GIF / Short Video** (muted looping with transparency preserved). Every sticker supports **Opacity**, **Rotation**, **Mirror (Flip Horizontal)**, **Duplicate**, and project-scope **Auto-Save**, plus **Saved Brand Presets** that copy your sticker assets for 1-click channel reuse.
     - **Thumbnail Intro & 1280×720 Export**: Upload a thumbnail image (`.jpg`, `.png`, `.webp`), adjust the **1s–10s** intro duration via slider or numeric input (automatically using Step 2's intro voice-over when present), and export a ready-to-upload **`thumbnail_1280x720.jpg`** alongside your MP4.
     - **Background Music (Optional)**: Upload `.mp3`/`.wav`/`.m4a`/`.aac`/`.ogg`/`.flac` background music, adjust volume between **1%–50%** (while TTS voice-over always stays at 100%), and choose **Start from beginning** or **Start after thumbnail intro**.
     - Pick an export preset (**Keep Original**, **YouTube 16:9**, or **TikTok 9:16**), then click **`Start Rendering Video`**.

![LoopTalr Step 3 Background](screenshots/background.png)

   - **Step 4 — Render (Live!)**:
     - Track real-time **3-layer progress** via Server-Sent Events (SSE): overall percentage & elapsed timer, a 4-stage human-friendly checklist (*Validate inputs → Pre-frame safe aspect ratio → Loop & merge with FFmpeg → Verify final MP4*), a **Cancel Render** button while rendering is in progress, and a collapsible **Under the Hood (Technical Log)** drawer with `trace_id`, FFmpeg speed/fps, RAM usage, and **Copy Diagnostic ID**.
     - Seamless zero-B-frame closed-GOP background looping ensures smooth playback across loop boundaries for both the default mascot clip and custom audio-bearing background videos.
     - Preview your finished MP4 directly inside the bounded player when rendering completes.

![LoopTalr Step 4 Render](screenshots/render.png)
   - **Step 5 — Report (Live!)**:
     - Inspect **Total Workflow Time**, **AI Tokens Used** (or `N/A (Pasted)` when pasted without AI), and **Final Video** summary cards (duration, file size, resolution, and export preset).
     - View the **Per-Step Time Breakdown** across all four stages (*Story → Narrator → Background → Render*).
     - Watch your finished MP4 inside the strictly bounded **Final Video Preview** player, copy the local file path, click **`Download MP4`**, download your exported **`1280×720` YouTube Thumbnail**, or click **`Open Output Folder`** to jump directly to your project folder in Finder / Explorer / your file manager.
     - Rework any earlier step, return to **Projects**, or start a **`+ New Project`**.

![LoopTalr Step 5 Report](screenshots/report.png)

---

## Quick Start (Running Locally Today)

> **Prerequisites**: Python 3.12+ (`.venv` configured) and Node.js.

**Start both the backend and frontend in development mode:**
```powershell
.venv\Scripts\python.exe scripts\dev_start.py
```
Then open `http://localhost:5173` in your browser.

**Or run the single-server production build:**
```powershell
cd frontend
npm run build
cd ..
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Then open `http://127.0.0.1:8000` in your browser.

**Zero-Terminal Desktop App (macOS `.dmg` / Windows `.msi` & `.zip`):**
```powershell
# Smoke-test the embedded desktop launcher
.venv\Scripts\python.exe packaging\desktop_app.py --smoke-test

# Build Windows portable .zip (and .msi if WiX v4 is installed)
pip install -e ".[packaging]"
.\packaging\build_windows.ps1
```
On macOS, run `bash packaging/build_macos_dmg.sh` to produce `dist/LoopTalr-macos.dmg`.

> **macOS First-Launch Note (Unsigned Free Build)**: Because LoopTalr is 100% free and open-source without a paid Apple Developer ID certificate, macOS may display `"LoopTalr.app" is damaged and can't be opened` after downloading from a browser. After dragging `LoopTalr.app` to `Applications`, run once in Terminal:
> ```bash
> xattr -cr /Applications/LoopTalr.app
> ```

---

## Feature Roadmap

| Phase | Milestone | Status |
| --- | --- | --- |
| **Phase 1** | Logo-Locked Visual Design System (`DESIGN.md` + 6 Stitch Screens) | **Live** |
| **Phase 2** | Projects Dashboard, Auto-Save SQLite Persistence, VI/EN Toggle, Health Pill & 5-Stage Wizard Shell | **Live** |
| **Phase 3** | Step 1: Offline AI Story Generation (`Ollama`) + Voice Input (`faster-whisper`) + 5,000-Word Editor | **Live** |
| **Phase 4** | Step 2: Swappable Vietnamese TTS (`Piper`, `VieNeu-TTS`, `Valtec-TTS`) & Remembered Defaults | **Live** |
| **Phase 5** | Step 3 & 4: Background Loop, Safe 16:9 / 9:16 Framing & Live SSE Render Progress | **Live** |
| **Phase 6** | Step 5: Report Page & Zero-Terminal Desktop Installers (`.dmg`, `.msi`, `.zip`) | **Live** |
