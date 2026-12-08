# LoopTalr GitHub Issues Triage & Prioritized Fix Plan (v0.4.0)

## 1. Goal & Aligned Decisions

Address all **7 open GitHub issues** in `tlphaphach/loop-talr` in strict priority order—starting with P0 hang/crash blockers, then P1 core output & UX defects, followed by P2 cancellation controls and P3 desktop branding polish.

| Priority | Issue | Title | Verified Root Cause & Core Decision |
| :--- | :--- | :--- | :--- |
| **P0** | [#1](https://github.com/tlphaphach/loop-talr/issues/1) | External video background causes video generation to run forever (stuck at 92%) | **Pipe deadlock + raw audio-bearing loop input**: `FFmpegVideoComposer._run_loop_with_progress_sync()` (`backend/providers/video/ffmpeg.py:253-301`) opens `stderr=subprocess.PIPE` and never drains it until `stdout` closes; when FFmpeg emits DTS/audio warnings on external clips, the OS pipe buffer (4 KB Windows / 64 KB macOS) fills and deadlocks right at `45% + 47% = 92%`. Fix by draining `stderr` in a daemon thread (bounded ring buffer) with `-loglevel warning`, always stripping source audio in a fast mezzanine preframe pass, and passing `CREATE_NO_WINDOW` on Windows. |
| **P0** | [#4](https://github.com/tlphaphach/loop-talr/issues/4) | Voice input not working (error `e3fa91ce63b4`) | **Missing PyInstaller STT bundle + WebM/MP4 MIME mismatch**: `packaging/looptalr.spec` omits `faster_whisper` from `collect_all` / `collect_data_files` / `hiddenimports`, leaving `faster_whisper/assets/silero_vad_v6.onnx`, `ctranslate2`, `av`, and `onnxruntime` missing in frozen bundles (`STT_TRANSCRIPTION_FAILED` 500 with 12-char `trace_id`). Additionally, `StoryStep.tsx:203` hardcodes `voice_prompt.webm` regardless of `recorder.mimeType` (breaking macOS WKWebView `audio/mp4`). Fix by collecting `faster_whisper`, `ctranslate2`, `onnxruntime`, and `av` in `looptalr.spec`, normalizing uploaded recordings to 16 kHz mono WAV via FFmpeg before Whisper transcription, deriving filename extension from `recorder.mimeType`, using functional `setPromptText` update, and verifying `silero_vad_v6.onnx` in `--smoke-test`. |
| **P1** | [#7](https://github.com/tlphaphach/loop-talr/issues/7) | Looped background video not smooth enough (split-second black screen on loop) | **B-frame / `-stream_loop -1` seam discontinuity**: Verified via `ffmpeg -vf blackdetect` that `assets/default-bg.mp4` has 0 black frames, but uses `h264 (High)` with B-frames. Looping with `-stream_loop -1 -c:v copy` causes DTS/PTS discontinuities and decoder flushes at every loop boundary. Fix by encoding the short background clip once into an audio-free, zero-B-frame (`-bf 0`), closed-GOP (`-flags +cgop`), CFR mezzanine MP4, then stream-copy looping it via FFmpeg's **concat demuxer** (`-f concat -safe 0`)—eliminating black seams while keeping fast stream-copy export speed. |
| **P1** | [#5](https://github.com/tlphaphach/loop-talr/issues/5) | Enforce LLM to generate story matching pre-selected length | **Single-shot 3B EOS early stop**: `qwen2.5:3b` naturally wraps up stories around 500–700 words on single-shot prompts, and neither `llama_server.py` nor `ollama.py` sets `max_tokens`/`num_predict`/`num_ctx`. Fix by adding an **automatic streaming continuation orchestrator** with target length bands (`short`: ≥850w / target 1,000w; `medium`: ≥2,125w / target 2,500w; `long`: ≥3,825w / target 4,500w), sliding-window tail context (~700 words) so 4,500-word stories fit comfortably inside 8K context, and live SSE expansion progress updates. |
| **P1** | [#2](https://github.com/tlphaphach/loop-talr/issues/2) | Hearing Sample won't stop when clicking Generate Narration | **Render-time `Date.now()` cache-buster on `<audio autoPlay>`**: `NarratorStep.tsx:639` renders `src={`${sampleResult.audio_url}&t=${Date.now()}`}` with `autoPlay`. Every React re-render (clicking Generate Narration, SSE progress updates, slider changes) generates a new URL and restarts sample playback. Fix by storing a stable URL/timestamp in state when a sample is created, attaching `sampleAudioRef`, and explicitly pausing/resetting playback when generating narration, changing voice/engine, or unmounting. |
| **P2** | [#6](https://github.com/tlphaphach/loop-talr/issues/6) | Allow user to cancel generation process | **Cooperative job cancellation**: Add `POST /api/jobs/{job_id}/cancel` and `cancel_event` support in `JobManager`, chunk-boundary cancellation in `TTSManager.synthesize_full()`, immediate FFmpeg subprocess termination + atomic `output.tmp.mp4` cleanup in `FFmpegVideoComposer`, client-disconnect cancellation in `story.py`, and conditional **Cancel** buttons shown *only* while generation is running in Steps 2 & 4 (complementing Step 1's existing Stop button). |
| **P3** | [#3](https://github.com/tlphaphach/loop-talr/issues/3) | App icon doesn't match app logo | **Missing platform icon assets & spec bindings**: `packaging/looptalr.spec` omits `icon` in `EXE()` and sets `icon=None` in `BUNDLE()`; `packaging/looptalr.wxs` has no `<Icon>` or `ARPPRODUCTICON`. Fix by generating multi-resolution `assets/icon.ico` (Windows) and `assets/icon.icns` (macOS) from `assets/logo.png` via `scripts/generate_icons.py`, and wiring them into `looptalr.spec`, `looptalr.wxs`, and `desktop_app.py`. |

> [!CAUTION]
> **Security Note (Issue #1 Spam Comment)**: The external comment on GitHub Issue #1 (`id: 7510141384`) contains an obfuscated PowerShell `iex (irm ...)` malware/spam payload. It is completely ignored and should be deleted/reported on GitHub.

---

## 2. Functional Requirements

- **FR-1 (Deadlock-Free Video Render with External Audio-Bearing Clips — #1)**: Rendering with any supported external video (`.mp4`, `.mov`, `.mkv`, `.webm`), with or without an audio track, must complete reliably without hanging at 92% on Windows 11 and macOS.
- **FR-2 (Seamless Black-Frame-Free Video Looping — #7)**: Both the default background video (`assets/default-bg.mp4`) and imported custom background videos must loop seamlessly across the full narration duration with **zero** black-frame flashes or playback stutters at loop boundaries.
- **FR-3 (Reliable Offline Voice Input on Desktop & Web — #4)**: Recording voice input in Step 1 (`StoryStep`) and clicking Stop Recording must transcribe Vietnamese speech offline and append it cleanly into the story prompt textarea on both Windows 11 and macOS (including packaged PyInstaller builds).
- **FR-4 (Target Story Length Enforcement — #5)**: Selecting `Short (~1,000 words)`, `Medium (~2,500 words)`, or `Long (~4,500 words)` must enforce the generated story to reach at least **85%** of the target word count (and stay within the 5,000-word hard cap) via automatic seamless continuation passes, while streaming continuously to the Story Editor.
- **FR-5 (Controlled Sample Audio Playback — #2)**: Clicking **Hear Sample** plays the preview once. Stopping it and clicking **Confirm & Generate Narration** (or changing controls / receiving SSE updates) must **never** re-trigger sample audio playback; starting narration generation must automatically pause any playing sample.
- **FR-6 (Mid-Process Generation Cancellation — #6)**: During active narration synthesis, TTS model download, or video rendering, display a clearly visible **Cancel** button (hidden when idle or completed). Clicking Cancel must stop backend work promptly, terminate any active FFmpeg process, release `heavy_job_semaphore`, leave previously completed audio/video intact, and return the UI to an idle/ready state without showing an error banner.
- **FR-7 (Consistent Branded App Icon — #3)**: Installed desktop builds on Windows (`.exe`, Start Menu shortcut, Installed Apps entry) and macOS (`.app` bundle inside `.dmg`) must display the LoopTalr logo icon derived from `assets/logo.png`.

---

## 3. Non-Functional Requirements

- **NFR-1 (Preserve Fast Export Speed)**: Seamless looping must continue to encode only the single short background clip once (mezzanine preframe) and use stream-copy (`-c:v copy`) for the full-length output so 10–30 minute exports remain orders of magnitude faster than full re-encoding.
- **NFR-2 (Cross-Platform Parity & Zero Console Flash)**: All subprocess invocations (FFmpeg, FFprobe, llama-server) must work identically on Windows 11 and macOS and pass `CREATE_NO_WINDOW` on Windows.
- **NFR-3 (Atomic File Writes & Clean Cancellation)**: Video rendering must write to `output.tmp.mp4` and atomically rename to `output.mp4` only after verification succeeds, ensuring cancelled or failed renders never corrupt a prior valid output.
- **NFR-4 (Bounded Memory & Context)**: Story continuation must use a sliding tail window (~700 words) so `Long (~4,500 words)` stories never overflow the 8,192-token context window of local 3B models; FFmpeg stderr capture must use a bounded ring buffer (e.g., last 200 lines) to prevent memory growth.
- **NFR-5 (Bilingual UI Consistency)**: All new UI labels (Cancel buttons, cancelled status messages, story expansion progress) must be localized in both `frontend/src/i18n/en.json` and `frontend/src/i18n/vi.json`.

---

## 4. System Architecture

```mermaid
flowchart TD
    subgraph Frontend["React Frontend (Steps 1-4)"]
        S1["StoryStep.tsx<br/>(MIME-aware Voice Input, Stop/Stream)"]
        S2["NarratorStep.tsx<br/>(Stable Sample Audio Ref + Cancel Btn)"]
        S4["RenderStep.tsx<br/>(SSE Progress + Cancel Render Btn)"]
    end

    subgraph Backend["FastAPI Backend"]
        SR["story.py<br/>(Length-Enforcing Continuation Loop<br/>+ FFmpeg WAV Pre-normalize for STT)"]
        NR["narrator.py<br/>(Chunk-level Cancel Check)"]
        VR["video.py<br/>(Atomic output.tmp.mp4 + Cancel Hook)"]
        EV["events.py<br/>(POST /api/jobs/{id}/cancel)"]
        JM["JobManager<br/>(cancel_event + 'cancelled' state)"]
    end

    subgraph Providers["Local Providers"]
        LLM["ManagedLlamaServer / Ollama<br/>(num_ctx=8192, max_tokens)"]
        STT["FasterWhisperSTTProvider<br/>(FFmpeg 16kHz WAV + silero_vad_v6.onnx)"]
        TTS["TTSManager<br/>(Interruptible Chunk Loop)"]
        FF["FFmpegVideoComposer<br/>(Threaded stderr Drain + Zero-B-Frame Mezzanine<br/>+ Concat Demuxer Stream-Copy)"]
    end

    S1 --> SR
    SR --> LLM
    SR --> STT
    S2 --> NR
    S2 -->|Cancel| EV
    S4 --> VR
    S4 -->|Cancel| EV
    EV --> JM
    NR --> JM
    VR --> JM
    NR --> TTS
    VR --> FF
```

### OS & Packaging Notes
- **Windows**: `assets/icon.ico` embedded in `LoopTalr.exe` (PyInstaller `EXE(icon=...)`) and `looptalr.wxs` (`<Icon>`, `ARPPRODUCTICON`, Shortcut `Icon`). `subprocess.CREATE_NO_WINDOW` applied to all FFmpeg/FFprobe calls. `stderr` drained on a daemon thread to avoid the 4 KB Windows pipe deadlock.
- **macOS**: `assets/icon.icns` embedded in `LoopTalr.app` (PyInstaller `BUNDLE(icon=...)`). `StoryStep.tsx` detects `recorder.mimeType` (`audio/mp4` / `audio/webm`) so WKWebView recordings decode cleanly via FFmpeg → 16 kHz mono WAV before Whisper.

---

## 5. Key Design Evaluations

### 5.1 Seamless Looping Strategy (#1 & #7)
| Option | Speed | Seamlessness (No Black Frame) | Handles External Audio & Weird Codecs | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Keep `-stream_loop -1 -c:v copy` directly on raw clip | Fastest | Poor (B-frame & DTS seam flash) | Poor (audio track & warnings deadlock) | **Rejected** |
| Full re-encode of entire 20-min output | Very slow (minutes) | Perfect | Good | **Rejected** (violates NFR-1) |
| **1-clip zero-B-frame closed-GOP mezzanine (`-bf 0 -flags +cgop -an`) + Concat Demuxer (`-f concat -safe 0 -c:v copy`)** | **Fast** (1–2s preframe + stream-copy) | **Seamless** (monotonic DTS==PTS, zero B-frame reordering, no `-stream_loop` wrap bug) | **Excellent** (strips source audio, normalizes pix_fmt/fps/timebase) | **Recommended** |

### 5.2 Story Length Enforcement (#5)
| Option | Reliability on `qwen2.5:3b` | Streaming UX | Context Safety (4,500w) | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Prompt wording tweaks only | Low (~500–900w max) | Single stream | Good | **Rejected** |
| Outline-first + separate chapter calls | Medium (risk of repetitive transitions / headings) | Delayed first token | Good | Alternative |
| **Streaming Pass 1 + Automatic Sliding-Window Continuation Loop** | **High** (iterates until ≥85% target, capped at max 6 passes & 5,000w) | **Immediate first token** + live word-count progress status | **Safe** (passes original prompt + last ~700 words) | **Recommended** |

### 5.3 STT Audio Decoding (#4)
| Option | Windows WebView2 (`.webm`) | macOS WKWebView (`.mp4`/`.aac`) | Packaging Reliability | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Pass raw browser blob directly to `faster_whisper` (PyAV) | Flaky on headerless WebM | Fails with hardcoded `.webm` suffix | Fails if `faster_whisper` data omitted | **Rejected** |
| **Bundle `faster_whisper` assets + FFmpeg normalize to 16 kHz mono PCM WAV** | **100% reliable** | **100% reliable** | **Verified in `--smoke-test`** | **Recommended** |

---

## 6. UX Flow & Progress Transparency

1. **Step 1 (Story)**:
   - **Voice Input**: User clicks *Voice Input* → speaks → clicks *Stop Recording* → backend normalizes audio & transcribes → text appends cleanly into Prompt textarea (using functional state update so concurrent edits aren't lost).
   - **Length Enforcement**: User picks *Medium (~2,500 words)* → clicks *Generate Story* → prose streams immediately; if Pass 1 stops at ~600 words, the progress bar smoothly updates to `"Expanding story (612 / 2,500 words)..."` / `"Đang mở rộng câu chuyện (612 / 2.500 từ)..."` and continues streaming seamlessly until ≥2,125 words (with a natural ending). User can click **Stop** at any moment.
2. **Step 2 (Narrator)**:
   - **Sample Audio**: Clicking *Hear Sample* plays the sample once. Pausing it and clicking *Confirm & Generate Narration* never restarts it; if it is still playing when Generate is clicked, it immediately pauses.
   - **Cancel Button**: Shown **only** while `generating || downloadingModel` is active, positioned cleanly inside the live progress card (and action bar). Clicking it stops synthesis after the current chunk and restores the previous UI state cleanly.
3. **Step 4 (Render)**:
   - **Render Progress**: Progress smoothly advances `5%` (validate) → `15%–40%` (preparing seamless loop clip) → `42%–92%` (stream-copy looping & audio merge) → `95%` (verifying output) → `100%` (completed)—never hanging at 92%.
   - **Cancel Render Button**: Shown **only** while `isRunning` is true. Clicking it terminates FFmpeg immediately, removes partial temp files, and re-enables *Back to Background* and *Start Render*.

---

## 7. Data & Persistence Model

No SQLite schema migration is required. Changes are purely runtime/job-state and asset-level:
- **`JobRecord` (`backend/core/jobs.py`)**: Add `cancel_event: threading.Event` and support terminal status `"cancelled"` alongside `"completed"` and `"failed"`.
- **Job SSE Events (`backend/routers/events.py`)**: Add `POST /api/jobs/{job_id}/cancel` returning updated `JobResponse` with `status="cancelled"`.
- **Frontend `JobStatus` (`frontend/src/types.ts`)**: Extend `"queued" | "running" | "completed" | "failed"` → include `"cancelled"`.
- **Atomic Video Output**: Render to `<project_dir>/output.tmp.mp4` and `os.replace` → `<project_dir>/output.mp4` upon verification.

---

## 8. Proposed Directory Structure

```text
assets/
├── icon.ico                             [NEW] Multi-size Windows icon generated from logo.png
├── icon.icns                            [NEW] Multi-size macOS icon generated from logo.png
└── logo.png                             (existing source logo)
scripts/
└── generate_icons.py                    [NEW] Reproducible Pillow script to regenerate .ico & .icns
backend/
├── core/
│   └── jobs.py                          [MODIFY] Add cancel_event, cancel_job(), 'cancelled' terminal state
├── routers/
│   ├── events.py                        [MODIFY] Add POST /api/jobs/{job_id}/cancel
│   ├── narrator.py                      [MODIFY] Pass cancel_event to TTSManager & handle CancelledError
│   ├── story.py                         [MODIFY] Length-enforcing continuation loop + disconnect cancel + STT ffmpeg path
│   └── video.py                         [MODIFY] Pass cancel_event to composer, atomic output.tmp.mp4
├── providers/
│   ├── llm/
│   │   ├── base.py                      [MODIFY] Add continuation prompt builder & length target bands
│   │   ├── llama_server.py              [MODIFY] Support messages/continuation & explicit max_tokens
│   │   └── ollama.py                    [MODIFY] Support messages/continuation & explicit num_predict/num_ctx
│   ├── stt/
│   │   └── faster_whisper.py            [MODIFY] FFmpeg 16kHz mono WAV pre-normalization + VAD fallback guard
│   ├── tts/
│   │   └── manager.py                   [MODIFY] Check cancel_event between chunks & before merge
│   └── video/
│       └── ffmpeg.py                    [MODIFY] Threaded stderr drain, zero-B-frame mezzanine, concat demuxer loop, cancel_event, CREATE_NO_WINDOW
frontend/src/
├── types.ts                             [MODIFY] Add 'cancelled' to JobStatus
├── api/client.ts                        [MODIFY] Add cancelJob(jobId) helper
├── i18n/
│   ├── en.json                          [MODIFY] Add cancel / cancelled / story expansion strings
│   └── vi.json                          [MODIFY] Add Vietnamese equivalents
└── pages/
    ├── StoryStep.tsx                    [MODIFY] Derive recording ext from mimeType; functional setPromptText update
    ├── NarratorStep.tsx                 [MODIFY] Fix Date.now() audio replay bug; add sampleAudioRef; add Cancel button during generation
    └── RenderStep.tsx                   [MODIFY] Handle 'cancelled' status; add Cancel Render button during render
packaging/
├── looptalr.spec                        [MODIFY] Bundle faster_whisper/ctranslate2/onnxruntime/av; set EXE & BUNDLE icons
├── looptalr.wxs                         [MODIFY] Add <Icon>, ARPPRODUCTICON, Shortcut Icon
└── desktop_app.py                       [MODIFY] Verify faster_whisper silero_vad_v6.onnx in --smoke-test
tests/
├── test_phase3_story.py                 [MODIFY] Tests for length-enforcing continuation & STT WAV normalization
├── test_phase4_narrator.py              [MODIFY] Tests for narrator job cancellation
├── test_phase5_video.py                 [MODIFY] Tests for external audio-bearing clip render, seamless black-free loop, and render cancellation
└── test_phase6_report_and_packaging.py  [MODIFY] Tests for icon assets, spec/wxs icon wiring, and STT bundle smoke check
```

---

## 9. Phased Roadmap & Estimated Effort

| Phase | Scope (Issues) | Key Deliverables | Est. Effort |
| :--- | :--- | :--- | :--- |
| **Phase 1 (P0)** | **#1** (External video hang) + **#7** (Loop black screen) | Threaded stderr drain, zero-B-frame closed-GOP mezzanine, concat-demuxer stream-copy loop, `CREATE_NO_WINDOW`, atomic output write, `blackdetect` + external-with-audio tests. | ~2–3 hrs |
| **Phase 2 (P0)** | **#4** (Voice input broken) | `looptalr.spec` `faster_whisper` + `silero_vad_v6.onnx` bundling, FFmpeg 16 kHz mono WAV normalization in `FasterWhisperSTTProvider`, MIME-aware recording filename in `StoryStep.tsx`, `--smoke-test` STT check. | ~1.5–2 hrs |
| **Phase 3 (P1)** | **#5** (Story length enforcement) + **#2** (Sample audio replay bug) | Automatic sliding-window continuation loop in story generation + `max_tokens`/`num_ctx` settings; stable sample audio URL + `sampleAudioRef.pause()` in `NarratorStep.tsx`. | ~2–3 hrs |
| **Phase 4 (P2)** | **#6** (Cancel generation process) | `JobManager.cancel_job()`, `POST /api/jobs/{id}/cancel`, interruptible TTS chunks & FFmpeg subprocess termination, conditional Cancel buttons in `NarratorStep.tsx` & `RenderStep.tsx`, EN/VI i18n. | ~2 hrs |
| **Phase 5 (P3)** | **#3** (App icon branding) + Full Verification & Walkthrough | `scripts/generate_icons.py`, `assets/icon.ico` & `assets/icon.icns`, `looptalr.spec` & `looptalr.wxs` icon wiring, full test suite + live run-test + updated `docs/walkthrough.md` & screenshots. | ~1–1.5 hrs |

---

## 10. Verification Plan

### Automated Tests
1. **Backend Test Suite**:
   ```powershell
   .venv\Scripts\pytest.exe -v
   ```
   - **#1 & #7 (`tests/test_phase5_video.py`)**: Synthesize an external H.264 `.mp4` **with a stereo AAC audio track**, render a multi-loop output on both `keep_original` and `youtube_16_9`, assert it completes cleanly without hanging, assert output has narration audio only, and run `ffmpeg -vf blackdetect=d=0.02:pix_th=0.10` on the rendered MP4 to verify **0 black-frame seams**.
   - **#4 (`tests/test_phase3_story.py`)**: Unit-test `FasterWhisperSTTProvider` with WebM/MP4/WAV inputs verifying FFmpeg 16 kHz mono WAV normalization and graceful error/fallback handling.
   - **#5 (`tests/test_phase3_story.py`)**: Mock an LLM provider returning ~500 words per turn and verify `POST /api/projects/{id}/story/generate` with `length="medium"` automatically runs continuation turns until ≥2,125 words (and caps cleanly at ≤5,000 words).
   - **#6 (`tests/test_phase4_narrator.py` & `tests/test_phase5_video.py`)**: Trigger narration and video render jobs, call `POST /api/jobs/{job_id}/cancel` mid-flight, verify `status == "cancelled"`, SSE stream terminates cleanly, semaphore is released, and prior output files remain intact.
   - **#3 (`tests/test_phase6_report_and_packaging.py`)**: Verify `assets/icon.ico` and `assets/icon.icns` exist and are valid, `packaging/looptalr.spec` wires both icons and collects `faster_whisper`, `packaging/looptalr.wxs` includes `<Icon>` & `ARPPRODUCTICON`, and `run_smoke_test()` verifies `silero_vad_v6.onnx`.
2. **Frontend Typecheck & Production Build**:
   ```powershell
   cd frontend; npx tsc --noEmit; npm run build
   ```

### Manual & Live Verification
1. **Live Local Run-Test**: Boot the FastAPI + built SPA server on `127.0.0.1`, verify `/api/health`, `/api/tts/engines`, and browser rendering with 0 console/network errors.
2. **Manual QA Checklist**:
   - **#1 & #7**: Drag & drop an external `.mp4` with sound in Step 3 → Render in Step 4 → verify smooth completion past 92% and watch loop transition for zero black flicker.
   - **#2**: In Step 2, click *Hear Sample*, pause it, click *Confirm & Generate Narration* → confirm sample does NOT replay.
   - **#4**: In Step 1, record a 3-second Vietnamese prompt via *Voice Input* → confirm prompt textarea updates.
   - **#5**: In Step 1, select *Medium (~2,500 words)* and generate → confirm output approaches ~2,500 words.
   - **#6**: Start narration generation & video render → confirm *Cancel* button appears only while running and cleanly aborts on click.
   - **#3**: Verify `LoopTalr.exe` / MSI shortcut icon on Windows (and `.app` icon in macOS CI build).

---

## 11. Review Comments

<!-- Add your review notes, priority adjustments, or questions below before approving implementation -->
