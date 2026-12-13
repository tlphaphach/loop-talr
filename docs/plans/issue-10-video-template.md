# Issue #10: Automated YouTube Video Template, Intro Voice-Over & Background Music

> **Source Issue**: [tlphaphach/loop-talr#10 — Video template](https://github.com/tlphaphach/loop-talr/issues/10)

## 1. Goal & Aligned Decisions

Extend LoopTalr's 5-step pipeline into a reusable, automated **YouTube 16:9 Video Template** builder for multi-channel creators—combining **Step 2 Intro Voice-Over**, **Step 3 YouTube Video Template (any aspect-ratio video, black/blur fill, auto-fit channel name with saved presets, animated English Subscribe badge, 1–10s thumbnail intro + 1280×720 export, and mixable background music)**, and **fast stream-copy MP4 rendering**.

| Area | Aligned Decision | Rationale |
| :--- | :--- | :--- |
| **Workflow Integration** | Integrated seamlessly across **Step 2 (`NarratorStep`)**, **Step 3 (`BackgroundStep`)**, **Step 4 (`RenderStep`)**, and **Step 5 (`ReportPage`)**, with an optional custom main-audio upload path for users who already have a voice-over file. | Keeps LoopTalr's single intuitive 5-step flow where Step 2 produces TTS narration (+ optional intro voice-over) and Step 3 configures the full YouTube video template, thumbnail intro, and background music. |
| **Step 2 Intro Voice-Over** | Optional **Intro Text** input (max **100 words**). If non-empty, Step 2 synthesizes `intro_narration.wav` using the same selected TTS engine/voice/speed alongside `narration.wav`. | Gives every video a punchy spoken hook played directly over the Step 3 thumbnail intro without leaving the TTS workflow. |
| **Step 3 Background Music (BGM)** | Optional BGM audio upload (`.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg`, `.flac`) with **volume slider 1%–50%** (default `15%`) and **2 start modes**: `from_start` (**Start from beginning**, default) or `after_intro` (**Start after thumbnail intro**). | Adds atmosphere without overpowering TTS narration (hard-capped at 50%, mixed with `normalize=0` so voice stays at 100%). |
| **Step 3 Thumbnail Intro & Export** | Optional thumbnail image upload (`.jpg`, `.png`, `.webp`). Intro duration adjustable from **1s to 10s** via **both a slider and numeric text input**. Uses Step 2's `intro_narration.wav` as the thumbnail intro audio when present; simultaneously exports **`thumbnail_1280x720.jpg`** for YouTube upload. | Delivers both an engaging 1–10s spoken/visual opening card and a ready-to-upload `1280×720` YouTube thumbnail. |
| **Output Format & Aspect Ratio** | Standard YouTube **16:9 (`1920×1080`) MP4** (`H.264 / yuv420p / AAC 192k / +faststart`). Source video (9:16, 1:1, 4:3, 16:9) is centered without distortion/cropping; empty margins filled with selectable **`black`** or **`blur`** (zoomed, cropped & Gaussian-blurred copy of the source video). | Preserves original video framing across all aspect ratios while supporting both requested background styles. |
| **Channel Name Overlay & Presets** | Rendered via **Pillow (`PIL`)** to a transparent RGBA PNG using bundled Vietnamese OFL font `assets/fonts/BeVietnamPro-Bold.ttf`, then composited via FFmpeg `overlay`. Auto-shrinks & wraps (up to 2 lines) with stroke + drop shadow. Saved reusable channel presets persisted in `user_preferences["channel_presets"]`. | Avoids FFmpeg `drawtext` cross-platform escaping/diacritic issues and lets multi-channel creators switch channels in 1 click. |
| **Animated Subscribe Button** | Procedurally rendered via **Pillow** as a compact transparent RGBA frame sequence in **YouTube English only** (`"Subscribe"` / `"Subscribed"`), supporting `state_toggle` (Subscribe → Subscribed + bell), `bounce`, `pulse`, or `none`. Phase-locked to divide mezzanine clip duration evenly. | Loops 100% seamlessly across concat-demuxer stream-copy boundaries with zero jumps while preserving fast `-c:v copy` export speed. |

---

## 2. Functional Requirements

- **FR-1 (Step 2 Intro Text & Intro Voice-Over)**:
  - Add an optional **Intro Text** textarea in Step 2 (`NarratorStep.tsx`) with a live word counter capped at **100 words** (enforced in both UI and backend with `422 INTRO_TEXT_TOO_LONG`).
  - When generating narration, if `intro_text` is non-empty, synthesize `intro_narration.wav` using the same TTS engine, voice, speed, and options, persist `intro_audio_path` & `intro_audio_duration_sec`, and display an inline audio preview player. If `intro_text` is cleared, delete stale `intro_narration.wav` and clear its DB fields.
- **FR-2 (Step 3 Background Music Upload, Volume & Start Mode)**:
  - Allow uploading/removing a background music file (`.mp3`, `.wav`, `.m4a`, `.aac`, `.ogg`, `.flac`) in Step 3 (`BackgroundStep.tsx`).
  - Provide a **BGM Volume** slider + numeric readout constrained to **1%–50%** (default `15%`).
  - Provide a **BGM Start Mode** selector with 2 options:
    1. **Start from beginning** (`from_start`, default): BGM plays from `0.0s` (including during the thumbnail intro).
    2. **Start after thumbnail intro** (`after_intro`): BGM begins immediately after the thumbnail intro finishes, synchronized with the main story narration.
  - BGM loops automatically if shorter than the total video and fades out gently at the end.
- **FR-3 (Step 3 Thumbnail Upload, 1–10s Intro Duration & 1280×720 Export)**:
  - Allow uploading/removing a thumbnail image (`.jpg`, `.jpeg`, `.png`, `.webp`) in Step 3.
  - Provide a **Thumbnail Intro Duration** control adjustable from **1s to 10s** via **both a range slider and a synchronized numeric text input** (default `2.0s`, step `0.5s`, plus toggle to disable intro if user only wants the exported `1280×720` thumbnail).
  - If Step 2 generated an intro voice-over (`intro_narration.wav`), automatically use it as the thumbnail intro's audio track. If the intro voice-over duration exceeds the configured intro length, extend the effective intro duration to match the intro voice-over (with a clear UI badge so speech is never clipped mid-sentence); if shorter, pad the remainder of the intro with silence before the main narration starts.
  - Export **`thumbnail_1280x720.jpg`** into the project folder and expose preview + Download button on Step 4 (`RenderStep`) and Step 5 (`ReportPage`).
- **FR-4 (YouTube 16:9 Template Framing & Background Fill)**:
  - Output `1920×1080` MP4 with any source video (9:16, 1:1, 4:3, 16:9) centered without distortion or cropping.
  - Fill empty margins with user-selected **`black`** or **`blur`** (zoomed, center-cropped, Gaussian-blurred & slightly dimmed video background, with adjustable blur strength).
- **FR-5 (Auto-Fitting Top-Left Channel Name & Saved Presets)**:
  - Render user-entered channel name (e.g., `"Milky không muốn đi làm"`) at a fixed top-left canvas position regardless of source video aspect ratio, with customizable font size, text color, stroke/outline color & width, shadow toggle, and margins.
  - Automatically shrink font size and wrap up to 2 lines if the channel name is long so it never overflows.
  - Allow saving, 1-click selecting, and deleting reusable channel presets (`channel_presets`).
- **FR-6 (Animated Bottom-Right Subscribe Button — English Only)**:
  - Render an animated YouTube-style **`"Subscribe"` / `"Subscribed"`** badge anchored to the bottom-right corner regardless of source aspect ratio, looping continuously throughout the main video.
  - Support selectable animation styles: `state_toggle` (`Subscribe` → press → `Subscribed` + bell), `bounce`, `pulse`, and `none`, plus adjustable scale and margins.
- **FR-7 (Audio-Synced Video Length)**:
  - Main video segment duration matches main narration duration: shorter background video loops seamlessly; longer background video is trimmed cleanly.
  - Total output duration = `effective_intro_sec + main_narration_duration_sec`.
- **FR-8 (Live 16:9 WYSIWYG Preview)**:
  - Step 3 displays an interactive 16:9 preview reflecting `black`/`blur` fill, centered video, top-left channel name styling, animated bottom-right `"Subscribe"` badge, and a toggle to preview the uploaded thumbnail intro / `1280×720` crop.

---

## 3. Non-Functional Requirements

- **NFR-1 (Fast Stream-Copy Export Speed)**: Encode only the single short branded mezzanine clip (+ optional 1–10s thumbnail intro clip) once, then concat-demux stream-copy (`-c:v copy`) for the full video length so 10–30 minute exports complete in seconds.
- **NFR-2 (Voice-Over Audio Clarity)**: Mix voice-over at 100% loudness (`normalize=0`) and cap BGM strictly to `1%–50%` (`0.01–0.50` linear gain) so TTS narration is always intelligible.
- **NFR-3 (Cross-Platform Offline Parity)**: Bundle `assets/fonts/BeVietnamPro-Bold.ttf` (included automatically via `assets/` in `packaging/looptalr.spec`), declare `pillow>=10.0` in `pyproject.toml`, and pass `CREATE_NO_WINDOW` on all Windows subprocesses.
- **NFR-4 (Backward Compatibility)**: Existing projects with `video_template.enabled = false`, no intro text, no thumbnail, and no BGM render identically to current behavior.
- **NFR-5 (Atomic Outputs & Cooperative Cancellation)**: Write `output.tmp.mp4` → atomic `replace` to `output.mp4`, honor `cancel_event` across all FFmpeg and TTS stages, and clean up `tmp/` on completion or cancellation.
- **NFR-6 (Bilingual UI)**: Localize all new UI controls, labels, hints, and error messages in both `frontend/src/i18n/vi.json` and `frontend/src/i18n/en.json` (while keeping the video overlay Subscribe badge strictly English `"Subscribe"` / `"Subscribed"`).

---

## 4. System Architecture

```mermaid
flowchart TD
    subgraph Step2["Step 2: NarratorStep.tsx & routers/narrator.py"]
        IT["Optional Intro Text (<=100 words)"]
        ST["Story Text (from Step 1)"]
        TTS["TTSManager"]
        IT --> TTS
        ST --> TTS
        TTS --> IA["intro_narration.wav"]
        TTS --> MA["narration.wav"]
    end

    subgraph Step3["Step 3: BackgroundStep.tsx & routers/video.py"]
        BGV["Background Video (any ratio)"]
        TH["Thumbnail Image + 1-10s Slider/Input"]
        BGM["Background Music (1-50% vol, from_start | after_intro)"]
        CH["Channel Name + Saved Presets + Style Controls"]
        PREV["TemplatePreviewCanvas.tsx (Live 16:9 WYSIWYG)"]
    end

    subgraph Pipeline["Video & Audio Composition Pipeline"]
        OVL["template_overlay.py (Pillow)<br/>1. Auto-fit Channel PNG<br/>2. Phase-locked English Subscribe RGBA Frames<br/>3. 1280x720 Thumbnail JPG + 1920x1080 Intro PNG"]
        AMIX["Audio Timeline Builder (FFmpeg)<br/>Voice = [intro_narration.wav (padded to T_intro)] + [narration.wav]<br/>BGM = looped, volume 0.01-0.50, optional adelay(T_intro)<br/>Mix = amix(normalize=0) -> final_audio.m4a"]
        FF["ffmpeg.py (FFmpegVideoComposer)<br/>Stage A: 1920x1080 Thumbnail Intro MP4 (T_intro)<br/>Stage B: 1920x1080 Branded Mezzanine MP4 (black/blur + overlays)<br/>Stage C: Concat Demuxer (-c:v copy) + final_audio"]
    end

    subgraph Output["Step 4 Render & Step 5 Report"]
        MP4["output.mp4 (1920x1080 16:9)"]
        THOUT["thumbnail_1280x720.jpg (1280x720)"]
    end

    IA --> AMIX
    MA --> AMIX
    BGM --> AMIX
    BGV --> FF
    TH --> OVL
    CH --> OVL
    OVL --> FF
    AMIX --> FF
    FF --> MP4
    OVL --> THOUT
```

### Audio & Video Timeline Alignment
```text
Time:      0s                      T_intro (1-10s)                          T_intro + T_main
Video:     [   Thumbnail Intro MP4   ] [   Looped/Trimmed Branded Video MP4 (1920x1080)   ]
Voice:     [ intro_narration + pad   ] [               Main TTS narration.wav             ]
BGM (A):   [========= BGM (from_start, vol 1-50%, looped + tail fade-out) ================]
BGM (B):   (silent during intro)       [==== BGM (after_intro, adelay=T_intro, 1-50%) ====]
```

### OS & Packaging Notes
- **Font Bundling**: `assets/fonts/BeVietnamPro-Bold.ttf` (SIL OFL) is bundled automatically by `packaging/looptalr.spec` (`datas.append((str(ASSETS_DIR), "assets"))`).
- **Stream-Copy Concat Parity**: Both `thumb_intro.mp4` and `mezzanine.mp4` are encoded with identical `1920×1080`, `yuv420p`, `setsar=1`, normalized `fps=30`, `-bf 0`, `-flags +cgop`, `-video_track_timescale 90000`, and `h264` profile/level so concat demuxer stream-copy produces zero seam glitches.

---

## 5. Key Design Evaluations

### 5.1 Channel Name Rendering
| Option | Vietnamese Diacritics | Auto-Shrink & Wrap | Cross-Platform Escaping | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| FFmpeg `drawtext` | Inconsistent across libfreetype builds | Manual & brittle | Error-prone on Windows paths/quotes | **Rejected** |
| **Pillow RGBA PNG + FFmpeg `overlay`** | **100% accurate** (`BeVietnamPro-Bold.ttf`) | **Exact pixel measurement** (`textbbox`) + 2-line wrap | **Zero escaping issues** | **Recommended** |

### 5.2 Animated Subscribe Badge & Stream-Copy Speed
| Option | Loop Seamlessness | Export Speed (20-min video) | Customization | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Full re-encode of entire output | Good | Very slow (minutes) | High | **Rejected** (violates NFR-1) |
| **Phase-locked Pillow RGBA animation (`Subscribe`/`Subscribed`) on short mezzanine + concat `-c:v copy`** | **Seamless** (`cycle_dur = clip_dur / max(1, round(clip_dur / 3.0))`) | **Blazing fast** (encodes 1 short clip + stream-copy) | **High** (3 styles, scale, margin) | **Recommended** |

### 5.3 Intro Duration vs Intro Voice-Over Duration
| Scenario | Behavior | Rationale |
| :--- | :--- | :--- |
| `intro_audio_duration_sec <= thumbnail_intro_sec` | Thumbnail displays for `thumbnail_intro_sec`; intro voice plays from `0s` and pads silence until `thumbnail_intro_sec`, then main narration starts. | Honors user's exact 1–10s slider/input value. |
| `intro_audio_duration_sec > thumbnail_intro_sec` | Auto-extend `effective_intro_sec = ceil_to_0.1(intro_audio_duration_sec)` and display a live info badge in Step 3. | Prevents cutting off the intro voice-over mid-word. |
| No intro voice-over, thumbnail intro enabled | Thumbnail displays for `thumbnail_intro_sec` (with BGM if `from_start`, else silent); main narration starts at `t = thumbnail_intro_sec`. | Keeps thumbnail intro cleanly separated from the main story audio. |

### 5.4 Audio Mixing (`amix` Normalization Pitfall)
- FFmpeg's `amix` defaults to `normalize=1`, which divides every input's amplitude by the number of active inputs (cutting TTS voice-over volume in half whenever BGM is active!).
- **Solution**: Always pass `normalize=0` to `amix` and apply `volume=<bgm_volume/100.0>` solely to the BGM branch, plus `alimiter` safety guard (`limit=0.98`) so voice stays at 100% loudness without clipping.

---

## 6. UX Flow & Progress Transparency

1. **Step 2 (`NarratorStep.tsx`)**:
   - New **"Intro Voice-Over (Optional)"** card above/alongside generation controls:
     - Textarea with live word count badge (`0 / 100 words`, turns coral if > 100 words and blocks submit).
     - When **Confirm & Generate Narration** runs, progress stages smoothly show synthesizing intro voice-over (if provided) → synthesizing main story narration.
     - Displays an inline preview player for the generated intro voice-over (`intro_narration.wav`) + duration badge.
2. **Step 3 (`BackgroundStep.tsx`)**:
   - **Left Column**:
     - Interactive **16:9 Live Preview Canvas** (`TemplatePreviewCanvas.tsx`) with tabs: **Main Video Preview** (live `black`/`blur` fill, centered video, top-left channel text, animated bottom-right `"Subscribe"` badge) and **Thumbnail Intro Preview** (1280×720 / intro card view).
     - Live timeline summary pill (e.g., `Intro 3.5s (with intro voice-over) + Main 4m 12s (loops 21×) · BGM 15% from start`).
   - **Right Column**:
     - **Background Video Source** (existing Default + Custom Upload).
     - **YouTube Video Template Card** (enable/disable toggle, auto-sets `youtube_16_9` when enabled):
       - **Channel Name & Saved Presets**: Text input + saved channel chips + Save/Delete preset.
       - **Background Fill**: `Blur` (with blur strength slider) vs `Black`.
       - **Channel Text & Subscribe Controls**: Position, font size, text/stroke color, shadow toggle, Subscribe style (`Subscribe → Subscribed`, `Bounce`, `Pulse`, `Off`), scale & margins.
     - **Thumbnail Intro Card**:
       - Drag-and-drop image upload (`.jpg/.png/.webp`) + preview + remove button.
       - **Intro Length (1s – 10s)**: Synchronized **range slider** (`min=1, max=10, step=0.5`) AND **numeric text input** (`1`–`10` seconds).
       - Status badge showing whether Step 2's intro voice-over will play over this intro (and its duration).
     - **Background Music (BGM) Card**:
       - Drag-and-drop audio upload (`.mp3/.wav/.m4a/.aac/.ogg/.flac`) + inline preview player + remove button.
       - **Volume Slider (1% – 50%)** with live `%` readout (default `15%`).
       - **Start Mode Radio/Pills**: `Start from beginning` (default) | `Start after thumbnail intro`.
3. **Step 4 (`RenderStep.tsx`) & Step 5 (`ReportPage.tsx`)**:
   - Live SSE stages: `validating_inputs` → `generating_overlays` → `mixing_audio` → `preframing` → `rendering_video` → `verifying_output`.
   - Displays both the rendered **1920×1080 MP4** (stream + Download MP4) and the exported **1280×720 YouTube Thumbnail** (preview + Download JPG), plus **Open Output Folder**.

---

## 7. Data & Persistence Model

### SQLite Migration (`backend/db/database.py` — idempotent `ALTER TABLE`)
Add columns to `projects`:
- `intro_text TEXT NOT NULL DEFAULT ''`
- `intro_audio_path TEXT`
- `intro_audio_duration_sec REAL`
- `bgm_audio_path TEXT`
- `bgm_audio_duration_sec REAL`
- `thumbnail_path TEXT`
- `output_thumbnail_path TEXT`
- `video_template_json TEXT NOT NULL DEFAULT '{}'`

### `VideoTemplateConfig` Schema (`backend/schemas.py`)
```python
class VideoTemplateConfig(BaseModel):
    enabled: bool = False
    channel_name: str = ""
    bg_fill_mode: Literal["black", "blur"] = "blur"
    blur_strength: int = Field(default=28, ge=5, le=60)
    channel_position: Literal["top_left", "top_right", "bottom_left"] = "top_left"
    channel_font_size: int = Field(default=48, ge=20, le=96)
    channel_text_color: str = "#FFFFFF"
    channel_stroke_color: str = "#000000"
    channel_stroke_width: int = Field(default=4, ge=0, le=12)
    channel_shadow: bool = True
    channel_margin_x: int = Field(default=48, ge=16, le=200)
    channel_margin_y: int = Field(default=40, ge=16, le=200)
    subscribe_style: Literal["state_toggle", "bounce", "pulse", "none"] = "state_toggle"
    subscribe_scale: float = Field(default=1.0, ge=0.6, le=1.6)
    subscribe_margin_x: int = Field(default=48, ge=16, le=200)
    subscribe_margin_y: int = Field(default=44, ge=16, le=200)
    thumbnail_intro_enabled: bool = True
    thumbnail_intro_sec: float = Field(default=2.0, ge=1.0, le=10.0)
    thumbnail_fit_mode: Literal["cover", "contain_blur", "contain_black"] = "cover"
    bgm_volume: int = Field(default=15, ge=1, le=50)
    bgm_start_mode: Literal["from_start", "after_intro"] = "from_start"
```

### Channel Presets (`user_preferences["channel_presets"]`)
Stored as a JSON list via existing `/api/preferences/channel_presets`:
```json
[
  {
    "id": "preset_abc123",
    "channel_name": "Milky không muốn đi làm",
    "bg_fill_mode": "blur",
    "channel_font_size": 48,
    "channel_text_color": "#FFFFFF",
    "channel_stroke_color": "#000000",
    "subscribe_style": "state_toggle"
  }
]
```

### New / Updated API Endpoints
- **Step 2 (`backend/routers/narrator.py`)**:
  - `POST /api/projects/{project_id}/narrator/generate` — Accept optional `intro_text` (or read persisted `project.intro_text`), enforce `<= 100 words`, synthesize `intro_narration.wav` when non-empty alongside `narration.wav`.
  - `GET /api/projects/{project_id}/narrator/intro-audio` — Stream/download `intro_narration.wav`.
- **Step 3 (`backend/routers/video.py`)**:
  - `POST /api/projects/{project_id}/video/thumbnail` & `DELETE /api/projects/{project_id}/video/thumbnail`
  - `GET /api/projects/{project_id}/video/thumbnail/file` (source preview) & `GET /api/projects/{project_id}/video/thumbnail/export?download=true` (`1280×720` JPG)
  - `POST /api/projects/{project_id}/video/bgm` & `DELETE /api/projects/{project_id}/video/bgm` — Upload/remove background music (`.mp3/.wav/.m4a/.aac/.ogg/.flac`) & probe duration.
  - `GET /api/projects/{project_id}/video/bgm/file` — Stream uploaded BGM for preview in Step 3.
  - `POST /api/projects/{project_id}/video/render` — Accept optional `video_template` config, compose intro voice + main narration + BGM + thumbnail intro + branded 16:9 mezzanine.
- **Step 5 (`backend/routers/report.py`)**:
  - Include `output_thumbnail_url`, `output_thumbnail_download_url`, and `output_thumbnail_path` in `OutputVideoInfo`.

---

## 8. Proposed Directory Structure

```text
assets/
└── fonts/
    └── BeVietnamPro-Bold.ttf               [NEW] Bundled Vietnamese-safe OFL bold font
backend/
├── db/
│   ├── database.py                         [MODIFY] Idempotent migrations for intro_text, intro_audio_*, bgm_audio_*, thumbnail_*, video_template_json
│   └── repositories.py                     [MODIFY] Serialize/deserialize video_template_json & new columns; validate intro_text <= 100 words
├── schemas.py                              [MODIFY] Add VideoTemplateConfig, ChannelPreset, ThumbnailInfoResponse, BgmInfoResponse; extend Project/Narrator/Report schemas
├── providers/video/
│   ├── base.py                             [MODIFY] Extend RenderResult with output_thumbnail_path & effective_intro_sec
│   ├── template_overlay.py                 [NEW] Pillow generator for auto-fit channel PNG, phase-locked English Subscribe RGBA frames, 1280×720 JPG & 1920×1080 intro PNG
│   └── ffmpeg.py                           [MODIFY] Audio timeline mixer (intro voice + main voice + BGM 1-50% with from_start/after_intro), blur/black 1920×1080 filter_complex, overlay compositing, 1-10s thumbnail intro MP4, longer-video trim
└── routers/
    ├── narrator.py                         [MODIFY] Synthesize intro_narration.wav when intro_text non-empty; add GET /narrator/intro-audio
    ├── video.py                            [MODIFY] Add thumbnail & BGM upload/delete/preview/export endpoints; wire full template+audio render
    └── report.py                           [MODIFY] Include 1280×720 thumbnail metadata & download URL
frontend/src/
├── types.ts                                [MODIFY] Add VideoTemplateConfig, ChannelPreset, ThumbnailInfo, BgmInfo, and new Project fields
├── api/client.ts                           [MODIFY] Add intro audio URL, thumbnail & BGM upload/delete helpers, channel preset preference helpers
├── i18n/
│   ├── en.json                             [MODIFY] Add Step 2 intro text & Step 3 template/thumbnail/BGM strings
│   └── vi.json                             [MODIFY] Add Vietnamese equivalents
├── components/
│   ├── TemplatePreviewCanvas.tsx           [NEW] Live 16:9 WYSIWYG preview (blur/black bg, auto-fit channel text, animated English Subscribe badge, thumbnail intro tab)
│   └── TemplateControlsPanel.tsx           [NEW] Channel presets, fill mode, text styling, Subscribe styling, Thumbnail 1-10s slider+input, BGM 1-50% volume & start mode
└── pages/
    ├── NarratorStep.tsx                    [MODIFY] Add optional Intro Text box (max 100 words) + generated intro voice-over player
    ├── BackgroundStep.tsx                  [MODIFY] Integrate TemplatePreviewCanvas, TemplateControlsPanel, Thumbnail Intro card, and BGM upload card
    ├── RenderStep.tsx                      [MODIFY] Add generating_overlays/mixing_audio stages + 1280×720 thumbnail download card
    └── ReportPage.tsx                      [MODIFY] Display & download exported 1280×720 YouTube thumbnail
packaging/
└── looptalr.spec                           [MODIFY] Ensure PIL is cleanly bundled alongside assets/fonts/
pyproject.toml                              [MODIFY] Declare pillow>=10.0 explicitly
tests/
└── test_video_template.py                  [NEW] End-to-end tests for Step 2 intro TTS, Step 3 BGM mixing (1-50%, both start modes), 1-10s thumbnail intro + 1280×720 export, 9:16/1:1/4:3/16:9 black & blur renders, Vietnamese channel wrap, English Subscribe animation, channel presets
```

---

## 9. Phased Roadmap & Estimated Effort

| Phase | Scope | Key Deliverables | Est. Effort |
| :--- | :--- | :--- | :--- |
| **Phase 1: Data, Step 2 Intro TTS & Step 3 Media APIs** | DB migrations, schemas, bundled font, Step 2 intro voice-over, Step 3 thumbnail & BGM upload APIs | SQLite columns, `VideoTemplateConfig`, `intro_text` (≤100w) TTS generation + `/narrator/intro-audio`, `/video/thumbnail` (+ `1280×720` export), `/video/bgm`, `assets/fonts/BeVietnamPro-Bold.ttf`. | ~2 hrs |
| **Phase 2: Pillow Overlays, Audio Mixer & FFmpeg Pipeline** | `template_overlay.py` + `ffmpeg.py` template & audio timeline composition | Auto-fit Vietnamese channel PNG, phase-locked English `"Subscribe"`/`"Subscribed"` RGBA frames, 1–10s thumbnail intro MP4, `black`/`blur` 1920×1080 filter graph, voice+BGM mixer (`1–50%`, `from_start`/`after_intro`, `normalize=0`), longer-video trim. | ~2.5 hrs |
| **Phase 3: Frontend Step 2, Step 3 Studio & Report UI** | `NarratorStep`, `BackgroundStep`, `TemplatePreviewCanvas`, `TemplateControlsPanel`, `RenderStep`, `ReportPage`, VI/EN i18n | Step 2 Intro Text (100w limit) + player, Step 3 live 16:9 WYSIWYG preview, Channel Presets CRUD, 1–10s Thumbnail slider+input, BGM 1–50% slider & start mode, MP4 + `1280×720` thumbnail downloads. | ~2.5 hrs |
| **Phase 4: Automated Tests, Live Verification & Walkthrough** | `tests/test_video_template.py`, full suite, live run-test, screenshots, `docs/walkthrough.md` | Full `pytest` + `tsc`/`vite build`, live server browser verification (0 errors), screenshots, updated `docs/walkthrough.md`. | ~1.5 hrs |

---

## 10. Verification Plan

### Automated Tests
1. **Backend Test Suite**:
   ```powershell
   .venv\Scripts\pytest.exe -v
   ```
   - `tests/test_video_template.py`:
     - **Step 2 Intro Voice-Over**: Verify `intro_text` > 100 words returns `422 INTRO_TEXT_TOO_LONG`; valid `intro_text` generates `intro_narration.wav` alongside `narration.wav`; clearing `intro_text` removes stale `intro_narration.wav`.
     - **Step 3 BGM Mixing**: Verify BGM volume outside `1..50` is rejected (`422`); test both `from_start` and `after_intro` modes and verify mixed output audio duration equals `effective_intro_sec + main_narration_duration_sec` and has non-zero audio energy during intro in `from_start` mode.
     - **Thumbnail Intro & 1280×720 Export**: Verify `thumbnail_intro_sec` bounds (`1.0..10.0`), verify intro voice-over plays during thumbnail intro, verify `thumbnail_1280x720.jpg` is exactly `1280×720`.
     - **Aspect Ratios & Fill Modes**: Synthesize `9:16`, `1:1`, `4:3`, and `16:9` clips; render with `black` and `blur` → assert `1920×1080` MP4, `0` black-frame loop seams (`blackdetect`), shorter-video loop & longer-video trim.
     - **Overlays & Presets**: Verify long Vietnamese channel name wraps cleanly within safe bounds; verify English `"Subscribe"` / `"Subscribed"` animation renders cleanly; verify channel presets save/load/delete via `/api/preferences/channel_presets`.
2. **Frontend Typecheck & Build**:
   ```powershell
   cd frontend; npx tsc --noEmit; npm run build
   ```

### Manual & Live Verification
1. Boot FastAPI + built SPA on `127.0.0.1` and verify 0 console/network errors in browser.
2. End-to-end QA:
   - Step 2: Enter a ~25-word intro text → Generate Narration → play both intro voice-over and main narration.
   - Step 3: Upload a `9:16` video, a thumbnail image (adjust slider & text input to `4.5s`), a background music `.mp3` (set volume to `20%`, test both `Start from beginning` and `Start after thumbnail intro`), enter `"Milky không muốn đi làm"` and save preset, toggle `Blur` vs `Black` and preview live.
   - Step 4 & 5: Render and verify smooth `1920×1080` MP4 playback (thumbnail intro with intro voice-over → centered video + blur + top-left channel name + continuously animated English Subscribe badge + BGM) and download `thumbnail_1280x720.jpg`.

---

## 11. Review Comments

<!-- Add any review notes, tweaks, or approval below before starting Phase 1 implementation -->
