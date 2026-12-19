# LoopTalr v2.0 — Multi-Channel Automated Content Factory Plan

## 1. Goal & Aligned Decisions

Evolve LoopTalr from a single-project, manual 5-step wizard (`v1.3.1`) into a **Multi-Channel Automated Content Factory** capable of managing multiple distinct YouTube/TikTok channels, ingesting batch ideas or AI-planned series, executing headless resumable pipelines, and delivering ready-to-publish video bundles—while preserving LoopTalr's 100% offline, zero-cost, consumer-hardware-safe foundation.

| Decision Area | Aligned Choice | Rationale & Constraints |
| :--- | :--- | :--- |
| **Compute & AI Model** | **Strict 100% Offline Local** | Single machine only, zero cloud AI APIs. All Story (`llama-server` + `Gemma 4 E4B` / Ollama), STT (`faster-whisper`), TTS (`VieNeu-TTS` / `Piper`), and Render (`FFmpeg`) workloads run locally. Network is only used for on-demand local model downloads and optional future publishing adapters. |
| **Automation & HITL Gates** | **Configurable Per-Channel Gates** | Each channel chooses its automation policy: `full_auto`, `review_after_story`, `review_before_render`, or `review_before_publish`. |
| **Intake Priority** | **Batch CSV/JSON + Topic Backlog & AI Series Planner** | Creators can bulk-import episode topics via CSV/JSON, maintain a prioritized per-channel Topic Backlog, or use the local LLM to plan cohesive multi-episode series. |
| **UX Evolution** | **Factory-First Redesign** | Replace the 5-step wizard with a unified **Channel & Episode Pipeline Board** (Kanban/Table + Episode Inspector Drawer + Channel Studio Drawer), while preserving every creative capability from `v1.3.1` (Story Harness, Voice Dictation, Unified Canvas Stickers, BGM, Thumbnail Intro). |
| **Baseline Reference** | [`docs/architecture/project-capture.md`](../architecture/project-capture.md) | Preserves all `v1.3.1` invariants: zero-B-frame mezzanine + concat-demuxer stream-copy, threaded `stderr` drain, atomic file writes, single-model RAM discipline, bilingual `VI | EN`, and `trace_id` observability. |

---

## 2. Functional Requirements

- **FR-1 (First-Class `Channel` Entity & Settings)**: Create, edit, clone, archive, and switch between multiple channels. Each channel owns:
  - **Story Profile**: default genre mode, narrative POV, tone, target word count (`300–100,000`), prompt/system style instructions, and optional intro hook template.
  - **Voice Profile**: TTS engine (`vieneu`, `piper`), voice ID, speed, and engine options.
  - **Brand & Visual Template**: full `VideoTemplateConfig` (bg fill mode, Unified Canvas Stickers, bundled Vietnamese fonts, Subscribe badge, thumbnail intro duration/fit, BGM volume/timing) + default export preset (`youtube_16_9`, `tiktok_9_16`, `keep_original`).
  - **Automation Policy**: HITL gate mode (`full_auto`, `review_after_story`, `review_before_render`, `review_before_publish`), max retries, and delivery folder path.
- **FR-2 (Channel Asset Library & Pooling)**: Each channel maintains reusable asset pools (background video loops, BGM tracks, sticker images/GIFs, thumbnail templates) with rotation policies (`fixed`, `round_robin`, `random`) so automated episodes vary visuals/audio without manual re-uploads.
- **FR-3 (Batch Intake, Topic Backlog & AI Series Planner)**:
  - **Batch CSV/JSON Import**: Upload/paste structured rows (`title`, `prompt`, `target_words`, `intro_text`, `priority`, `scheduled_for`, optional `story_text` for pre-written scripts) with validation preview before enqueueing.
  - **Topic Backlog**: Per-channel ordered queue of pending ideas that can be edited, prioritized, or triggered on demand / by schedule.
  - **AI Series Planner**: Local LLM workflow that takes a series premise + episode count (`N`) and generates a coherent `N`-episode arc with linked `StoryBible` continuity and individual episode prompts.
- **FR-4 (Headless Resumable Episode Pipeline)**: Every episode flows through deterministic stages:
  `queued → story → [gate:story] → narrator → [gate:render] → render → package → [gate:publish] → completed`
  Each stage records inputs, outputs, duration, and artifacts in `episode_stage_runs` so any failed or rejected episode can resume from its exact stage without re-running prior stages.
- **FR-5 (Per-Channel HITL Approval Gates)**: When a channel's policy includes a gate, the episode pauses in `awaiting_approval` state (`review_after_story`, `review_before_render`, or `review_before_publish`). Users can **Approve & Continue**, **Edit & Retry Stage** (e.g., tweak story text, regenerate a scene from a Story Harness checkpoint, swap BGM/thumbnail), or **Reject/Archive**.
- **FR-6 (Persistent SQLite Job Queue & Stage-Aware Scheduler)**: Persist all pipeline jobs in SQLite (`pipeline_jobs`) so server/app restarts recover interrupted jobs cleanly (`interrupted` → auto-requeue or manual resume). Support priority ordering, per-channel pause/resume, and cron/cadence scheduling (e.g., "produce 2 episodes/day for Channel A").
- **FR-7 (Factory-First Unified UI)**: Replace the 5-step wizard with a **Channel & Episode Pipeline Board**:
  - **Top Channel Switcher & Health Bar**: Switch channels, view active local model/RAM status, Pause/Resume Factory Queue.
  - **Pipeline Board / Table View**: Columns/filters by stage (`Backlog`, `Story`, `Needs Review`, `Narrator`, `Render`, `Ready / Published`, `Failed/DLQ`) with bulk actions (Enqueue, Approve, Retry, Cancel).
  - **Episode Inspector Drawer**: Slide-over editor exposing full `v1.3.1` controls for any episode (Story editor + Voice Dictation + Story Harness checkpoints, Narrator voice/sample/intro override, Background/Thumbnail/BGM override, Output preview & metrics).
  - **Channel Studio Drawer / Page**: Full `TemplatePreviewCanvas` (16:9 Unified Canvas Sticker Designer) + Asset Library + Automation Policy editor.
- **FR-8 (Structured Delivery Bundle & Local SEO Metadata)**: On completion, write a clean, self-contained delivery directory per episode containing `video.mp4`, `thumbnail_1280x720.jpg` (when configured), and `metadata.json` / `metadata.md` (local LLM-generated Vietnamese title variations, description, hashtags/tags, and chapter timestamps derived from `StoryBible`/scenes) ready for upload or external folder-drop automation.
- **FR-9 (Factory Analytics & Dead-Letter Retry)**: Provide a Factory Ops summary showing throughput (episodes completed/day), average stage durations, local LLM token usage, failure rates, and a Dead-Letter Queue (DLQ) view with `trace_id` inspection and 1-click retry from the failed stage.
- **FR-10 (Zero-Data-Loss Migration from `v1.3.1`)**: On first startup, automatically and idempotently migrate existing `projects`, `user_preferences` Brand Presets, `story_bibles`, `story_scene_checkpoints`, and `step_metrics` into the new `channels` and `episodes` tables without deleting or breaking legacy data.

---

## 3. Non-Functional Requirements

- **NFR-1 (Strict 100% Offline Local Execution)**: Zero outbound calls to cloud LLM, STT, or TTS APIs. All AI inference uses local `llama-server` (`Gemma 4 E4B`), local Ollama, `faster-whisper`, and `VieNeu-TTS`/`Piper`.
- **NFR-2 (8 GB+ RAM Safety via Stage-Batched Execution)**: Never load `llama-server` and `VieNeu-TTS` simultaneously. The scheduler must batch pending jobs by stage (`story` batch → unload LLM → `narrator` batch → unload TTS → `render` batch) to eliminate model-load thrashing and OOM crashes.
- **NFR-3 (Crash-Recoverable SQLite WAL Persistence)**: All queue items, stage checkpoints, and channel configs live in SQLite WAL. Abrupt shutdowns mark `running` jobs as `interrupted` on boot so they recover cleanly without duplicate side effects.
- **NFR-4 (Atomic File Writes & Clean Cancellation)**: Preserve `v1.3.1` atomic `.tmp` writes (`output.tmp.mp4`, `narration.tmp.wav`) and cooperative `cancel_event` / FFmpeg subprocess termination across all factory jobs.
- **NFR-5 (Bilingual `VI | EN` Parity)**: All new Factory UI views, status badges, gate prompts, and error payloads must be localized in `en.json` and `vi.json`.
- **NFR-6 (Cross-Platform Desktop Parity)**: Must run identically in Windows (`LoopTalr.exe` + `CREATE_NO_WINDOW` + threaded `stderr` drain) and macOS (`LoopTalr.app` + `libharfbuzz` ordering + `--smoke-test`).
- **NFR-7 (Full `trace_id` Observability)**: Every queued stage run generates and persists a `trace_id` in `episode_stage_runs` and `looptalr.log` for instant triage.

---

## 4. System Architecture

```mermaid
flowchart TD
    subgraph UI["Factory-First React UI"]
        BRD["Channel & Episode Pipeline Board<br/>(Kanban / Table / Bulk Actions)"]
        INS["Episode Inspector Drawer<br/>(Story Harness, Voice, Overrides, Preview)"]
        CHN["Channel Studio & Asset Library<br/>(16:9 Sticker Canvas, Voice, Gate Policy)"]
        INT["Intake Modal<br/>(CSV/JSON Batch, Backlog, AI Series Planner)"]
    end

    subgraph API["FastAPI Control Plane"]
        CR["channels.py & assets.py"]
        ER["episodes.py & intake.py"]
        QR["queue.py & events.py (SSE)"]
        AR["analytics.py & health.py"]
    end

    subgraph ORCH["Persistent Orchestrator & Scheduler"]
        PQ["SQLite Persistent Queue<br/>(pipeline_jobs + crash recovery)"]
        SB["Stage-Batched Scheduler<br/>(LLM Batch -> TTS Batch -> FFmpeg)"]
        PE["Resumable Pipeline Engine<br/>(Stage Checkpoints + HITL Gates)"]
    end

    subgraph PROV["100% Offline Local Providers"]
        LLM["AutoLLMProvider<br/>(llama-server Gemma 4 E4B / Ollama)"]
        STT["FasterWhisperSTTProvider<br/>(16kHz WAV + silero_vad)"]
        TTS["TTSManager<br/>(VieNeu-TTS / Piper, Single-Model RAM)"]
        FF["FFmpegVideoComposer<br/>(Mezzanine + Concat Stream-Copy)"]
        PKG["Delivery Packager<br/>(MP4 + 1280x720 Thumb + SEO JSON/MD)"]
    end

    DB[("SQLite WAL<br/>channels, channel_assets,<br/>episodes, episode_stage_runs,<br/>pipeline_jobs, story_bibles")]

    BRD --> ER
    BRD --> QR
    INS --> ER
    CHN --> CR
    INT --> ER

    CR --> DB
    ER --> DB
    QR --> PQ
    AR --> DB

    PQ --> SB
    SB --> PE
    PE --> DB
    PE --> LLM
    PE --> STT
    PE --> TTS
    PE --> FF
    PE --> PKG
```

### Stage-Batched Local Execution & OS Notes
On a single consumer machine (8–16 GB RAM), running `Episode 1 (Story → TTS → Render)` then `Episode 2 (Story → TTS → Render)` in strict FIFO order forces `llama-server` (~3–4 GB) and `VieNeu-TTS` (~600 MB–1.5 GB) to load and unload repeatedly for every episode.
- **Stage-Batched Local Execution**: When multiple episodes are queued, the scheduler groups work by resource affinity:
  1. **Story Batch (`resource = "llm"`)**: Run all pending `story` + `seo_metadata` jobs sequentially while `llama-server` is warm in RAM.
  2. **Unload LLM → Narrator Batch (`resource = "tts"`)**: Unload `llama-server`, then run all pending `narrator` jobs sequentially while `VieNeu-TTS` (or `Piper`) is warm in RAM.
  3. **Unload TTS → Render & Package Batch (`resource = "ffmpeg"`)**: Unload TTS, then run `FFmpegVideoComposer` + `DeliveryPackager` (which are CPU/I/O-bound and stream-copied).
- **Fairness & Urgency**: High-priority or single-episode manual runs can still preempt the batch cleanly between jobs; `heavy_job_semaphore` remains `1` (or `2` for CPU-only FFmpeg renders if configured) to guarantee zero OOMs on Windows and macOS.

---

## 5. Key Design Evaluations

### 5.1 Persistent Job Queue Architecture
| Option | Crash Recovery | Offline Single-Binary Simplicity | Cross-Platform (Win/macOS) | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Keep in-memory `JobManager` | None (lost on restart) | Simple | Good | **Rejected** |
| Redis + Celery / RQ | Good | Poor (requires external Redis daemon & extra packaging) | Complex | **Rejected** |
| **SQLite-backed `PersistentJobQueue` (`pipeline_jobs` table)** | **Full** (resumes `interrupted` jobs on boot) | **Zero extra dependencies** (reuses existing `aiosqlite` WAL DB) | **Identical on Win & macOS** | **Recommended** |

### 5.2 Single-Machine Resource Scheduling
| Option | Model Thrash | RAM Safety (8–16 GB) | Batch Throughput | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Strict FIFO per episode | High (swaps LLM ↔ TTS every episode) | Medium | Slow | **Rejected** |
| Unbounded parallel workers | None | Poor (OOM crash) | Unstable | **Rejected** |
| **Stage-Batched Model-Aware Scheduler** | **Minimal** (1 load per batch) | **High** (never holds LLM + TTS simultaneously) | **Fastest safe local throughput** | **Recommended** |

### 5.3 UI Architecture Transition
| Option | Multi-Channel Ops Visibility | Preserves `v1.3.1` Creative Power | Learning Curve | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Keep 5-step wizard as primary home | Poor (1 project at a time) | Yes | Low | **Rejected** |
| **Factory-First Pipeline Board + Inspector & Channel Studio Drawers** | **High** (see all channels, stages, gates, queue at a glance) | **100% preserved** inside Inspector & Channel Studio drawers | Clean & unified | **Recommended** |

### 5.4 Channel Asset Storage & Episode Isolation
| Option | Storage Efficiency | Reproducibility of Past Episodes | Verdict |
| :--- | :--- | :--- | :--- |
| Symlink / reference channel assets live | High | Risky (editing channel breaks old episode retries) | **Rejected** |
| **Channel Asset Library + Snapshot Config on Episode Run** | **High** (no duplicate uploads per episode) | **Safe** (episode records resolved asset IDs/paths + template snapshot at stage execution) | **Recommended** |

---

## 6. UX Flow & Progress Transparency

1. **Channel Onboarding & Studio Setup**:
   - User creates a Channel (e.g., *"Truyện Đêm Khuya"* for 16:9 YouTube, *"Chuyện Lạ 60s"* for 9:16 TikTok).
   - Inside **Channel Studio**, user configures Story Profile (genre, POV, target words), Voice Profile (VieNeu `Hải Đăng`, speed `1.0`), 16:9/9:16 Template + Unified Canvas Stickers, uploads reusable Background Loops & BGM tracks to the **Asset Library**, and selects the HITL Gate Policy (e.g., `review_after_story`).
2. **Batch Intake & AI Series Planning**:
   - **CSV/JSON Import**: User drops a CSV of 10 story topics → previews parsed rows → clicks **Add to Backlog** or **Enqueue All**.
   - **AI Series Planner**: User enters a series premise + `5 episodes` → local LLM generates 5 connected episode briefs + shared `StoryBible` → user edits any brief and clicks **Enqueue Series**.
3. **Automated Factory Execution & HITL Gates**:
   - The top **Queue Status Pill** shows real-time stage-batching transparency: e.g., `Batching Story (2/5) · Gemma 4 E4B loaded` → `Switching to Narrator · Unloading LLM...` → `Rendering (4/5)`.
   - Episodes in `review_after_story` pause in the **Needs Review** column. Clicking an episode opens the **Episode Inspector Drawer** where the user can read/edit the story, dictate changes, retry from a Story Harness scene checkpoint, and click **Approve & Continue**.
4. **Delivery & Ops**:
   - Completed episodes show a green badge, previewable MP4 + `1280×720` thumbnail, generated SEO title/description/tags, and **Open Delivery Folder**. Failed episodes land in **Failed / DLQ** with their `trace_id` and a **Retry from Failed Stage** button.

---

## 7. Data & Persistence Model

New & migrated SQLite tables in [`backend/db/database.py`](file:///d:/Software/VibeProjects/loop-talr/backend/db/database.py):

- **`channels`**: `id`, `name`, `slug`, `description`, `status` (`active`/`archived`), `story_profile_json` (genre, POV, tone, target_words, prompt_template, intro_template), `voice_profile_json` (engine, voice, speed, options), `video_template_json`, `export_preset`, `gate_policy` (`full_auto` | `review_after_story` | `review_before_render` | `review_before_publish`), `schedule_cron`, `delivery_dir`, `created_at`, `updated_at`.
- **`channel_assets`**: `id`, `channel_id` (FK), `asset_type` (`bg_video` | `bgm` | `thumbnail_template` | `sticker_image` | `sticker_gif`), `filename`, `file_path`, `metadata_json` (duration, dimensions, rotation_weight), `created_at`.
- **`episodes`** (evolves `projects`): `id`, `channel_id` (FK), `batch_id` (nullable FK), `series_index` (nullable), `title`, `status` (`backlog` | `queued` | `running` | `awaiting_approval` | `completed` | `failed` | `cancelled`), `current_stage` (`intake` | `story` | `narrator` | `render` | `package` | `done`), `approval_gate` (nullable), `priority` (int), `story_source`, `prompt_text`, `story_text`, `word_count`, `target_words`, `intro_text`, `audio_path`, `intro_audio_path`, `bgm_audio_path`, `thumbnail_path`, `bg_video_path`, `video_template_json`, `export_preset`, `output_video_path`, `output_thumbnail_path`, `seo_metadata_json`, `delivery_path`, `created_at`, `updated_at`.
- **`episode_stage_runs`**: `id`, `episode_id` (FK), `stage_name`, `attempt`, `status`, `trace_id`, `started_at`, `ended_at`, `duration_ms`, `metrics_json` (tokens, audio_sec, file_size), `error_json`.
- **`pipeline_jobs`**: `id`, `episode_id` (FK), `channel_id` (FK), `stage_name`, `resource_type` (`llm` | `tts` | `ffmpeg` | `io`), `priority`, `status` (`queued` | `running` | `interrupted` | `completed` | `failed` | `cancelled`), `attempts`, `max_attempts`, `scheduled_for`, `trace_id`, `created_at`, `updated_at`.
- **`intake_batches`**: `id`, `channel_id` (FK), `source_type` (`csv` | `json` | `series_planner` | `manual`), `name`, `total_items`, `created_at`.

### Zero-Data-Loss Migration (`v1.3.1` → `v2.0`)
1. Create a default `"Personal Studio"` channel (and convert any saved `BrandPreset` in `user_preferences` into additional Channels with their copied sticker assets).
2. Migrate all existing `projects` rows into `episodes` linked to `"Personal Studio"` (mapping `current_step` and `status` cleanly), preserving `story_bibles`, `story_scene_checkpoints`, `story_scene_fts`, and `step_metrics` references by `episode_id` (same UUIDs).

---

## 8. Proposed Directory Structure

```text
backend/
├── db/
│   ├── database.py                      [MODIFY] Add v2.0 factory tables + idempotent v1.3.1 migration
│   └── repositories/
│       ├── channels.py                  [NEW] Channel & ChannelAsset CRUD
│       ├── episodes.py                  [NEW] Episode, StageRun & IntakeBatch CRUD
│       └── queue.py                     [NEW] Persistent pipeline_jobs repository
├── core/
│   ├── pipeline.py                      [NEW] Headless resumable stage runner + HITL gate logic
│   ├── scheduler.py                     [NEW] Stage-Batched Model-Aware Scheduler + cron cadence
│   ├── packager.py                      [NEW] Delivery bundle writer + local LLM SEO metadata generator
│   └── jobs.py                          [MODIFY] Bridge SSE event streaming with PersistentJobQueue
├── providers/
│   └── publish/                         [NEW] Pluggable Publisher interface + LocalFolderDropPublisher
├── routers/
│   ├── channels.py                      [NEW] /api/channels, assets, presets, schedule
│   ├── episodes.py                      [NEW] /api/episodes, stage retry, HITL approve/reject
│   ├── intake.py                        [NEW] /api/intake (CSV/JSON batch, AI Series Planner)
│   ├── queue.py                         [NEW] /api/queue (pause/resume, priority, DLQ retry)
│   └── analytics.py                     [NEW] /api/analytics (throughput, tokens, stage timings)
frontend/src/
├── pages/
│   ├── FactoryBoard.tsx                 [NEW] Unified Channel & Episode Pipeline Board (Kanban + Table)
│   ├── ChannelStudio.tsx                [NEW] Channel settings, Asset Library, Gate Policy & Sticker Canvas
│   └── FactoryAnalytics.tsx             [NEW] Throughput, token usage & DLQ ops view
├── components/
│   ├── EpisodeInspectorDrawer.tsx       [NEW] Slide-over editor (Story Harness, Voice, Overrides, Output)
│   ├── BatchIntakeModal.tsx             [NEW] CSV/JSON import + AI Series Planner modal
│   ├── QueueStatusBar.tsx               [NEW] Live stage-batching & local model RAM indicator
│   └── TemplatePreviewCanvas.tsx        [REUSE] Reused inside ChannelStudio & EpisodeInspectorDrawer
tests/
├── test_v2_migration.py                 [NEW] v1.3.1 -> v2.0 zero-data-loss migration tests
├── test_v2_channels_assets.py           [NEW] Channel CRUD, asset pooling & rotation tests
├── test_v2_queue_scheduler.py           [NEW] Persistent queue, crash recovery & stage-batching tests
├── test_v2_pipeline_gates.py            [NEW] Headless pipeline, HITL gates & stage-resume tests
└── test_v2_intake_packaging.py          [NEW] CSV/JSON batch, AI Series Planner & delivery bundle tests
```

---

## 9. Phased Roadmap & Estimated Effort

| Phase | Scope | Key Deliverables | Est. Effort |
| :--- | :--- | :--- | :--- |
| **Phase 1: Domain & Migration** | `channels`, `channel_assets`, `episodes`, `v1.3.1` migration | SQLite v2.0 schema + idempotent migration from `projects`/`BrandPreset`, Channel & Asset Library CRUD APIs, asset rotation resolver. | ~3–4 hrs |
| **Phase 2: Persistent Queue & Pipeline** | `pipeline_jobs`, `StageBatchedScheduler`, `PipelineEngine`, HITL Gates | Crash-recoverable SQLite queue, LLM→TTS→FFmpeg stage batching, headless Story/Narrator/Render/Package execution, approve/reject/retry endpoints, SSE updates. | ~4–5 hrs |
| **Phase 3: Batch Intake & Series Planner** | CSV/JSON intake, Topic Backlog, AI Series Planner | Batch validation & enqueue APIs, local LLM multi-episode series planner linked to `StoryBible`, cron/cadence channel scheduler. | ~3 hrs |
| **Phase 4: Factory-First UI Redesign** | `FactoryBoard`, `ChannelStudio`, `EpisodeInspectorDrawer`, `BatchIntakeModal` | Replace 5-step wizard with unified Pipeline Board + Inspector & Channel drawers, `QueueStatusBar`, bilingual `VI | EN` i18n. | ~5–6 hrs |
| **Phase 5: Delivery, Analytics & Desktop QA** | `DeliveryPackager`, SEO metadata, `FactoryAnalytics`, Desktop verification | Self-contained delivery folders + local SEO metadata, ops/DLQ analytics view, full `pytest` + `tsc` + live browser QA + `docs/walkthrough.md` & Windows/macOS `--smoke-test`. | ~3–4 hrs |

---

## 10. Verification Plan

### Automated Tests
1. **Backend Test Suite (`.venv\Scripts\pytest.exe -v`)**:
   - **Migration (`test_v2_migration.py`)**: Seed a `v1.3.1` SQLite DB with `projects`, `BrandPreset` preferences, `story_bibles`, `story_scene_checkpoints`, and `step_metrics`; run v2.0 startup migration and assert 100% data preservation and idempotency.
   - **Queue & Stage Batching (`test_v2_queue_scheduler.py`)**: Enqueue 3 episodes across 2 channels; verify `StageBatchedScheduler` executes all `story` jobs before unloading LLM and switching to `narrator` jobs; simulate mid-run restart (`running` → `interrupted`) and verify clean recovery.
   - **Headless Pipeline & HITL Gates (`test_v2_pipeline_gates.py`)**: Run `full_auto` and `review_after_story` channels end-to-end with mocked LLM/TTS/FFmpeg providers; verify pause at `awaiting_approval`, resume on approve, and retry from failed stage.
   - **Intake & Packaging (`test_v2_intake_packaging.py`)**: Validate CSV/JSON batch import, AI Series Planner output, and `DeliveryPackager` output (`video.mp4`, `thumbnail_1280x720.jpg`, `metadata.json`).
2. **Frontend Typecheck & Production Build**:
   ```powershell
   cd frontend; npx tsc --noEmit; npm run build
   ```

### Live & Manual Verification
- Boot the FastAPI + built SPA server on `127.0.0.1`, verify `/api/health`, `/api/channels`, `/api/episodes`, and `/api/queue` with 0 console/network errors.
- Create 2 distinct channels (16:9 YouTube + 9:16 TikTok), import a 3-episode CSV batch, run the factory queue, approve a `review_after_story` episode in the Inspector Drawer, and verify both final delivery bundles and `docs/walkthrough.md` screenshots.

---

## 11. Review Comments

<!-- Add your review notes, priority adjustments, or questions below before approving implementation -->
