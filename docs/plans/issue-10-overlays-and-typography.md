# Issue #10 Follow-Up: Unified Canvas Sticker System (Text, Image & GIF)

> **Source**: [Issue #10 Comments #7670677689 & #7670705069](https://github.com/tlphaphach/loop-talr/issues/10) + User Streamlining Direction

## 1. Goal & Aligned Decisions

Replace hardcoded channel-name positioning rules with a single, empowering **Unified Sticker System** on LoopTalr's 16:9 YouTube Video Template canvas—allowing creators to freely create, style, resize, position, and auto-save **Text, Image, and GIF** stickers for any brand layout (including the `MÂY MÂY AUDIO` reference style).

| Area | Aligned Decision | Rationale |
| :--- | :--- | :--- |
| **Unified Sticker Concept** | Replace the hardcoded `channel_name` overlay with **`stickers: list[StickerItem]`** (up to **8** stickers per project). Users create their channel badge, callout text, cat/heart stickers, and looping GIFs all through one consistent tool. | Eliminates rigid channel-name overlap rules and empowers creators to design any brand layout freely. |
| **3 Sticker Types** | **`text`** (multi-line branded text / channel pill), **`image`** (`.png`, `.jpg`, `.jpeg`, `.webp` preserving transparency), and **`gif`** (`.gif` or short `.mp4`/`.webm`/`.mov`, muted, looping continuously, preserving transparency). | Covers Comment #1 (GIF/short video) and Comment #2 (4–5 images/stickers/GIFs/texts) with zero UI clutter. |
| **Text Sticker Properties** | **`text`** (content), **`font_size`** (`18–96px`), **`font_family`** (5 bundled Vietnamese OFL fonts: `Baloo 2 ExtraBold` default, `Be Vietnam Pro Bold`, `Nunito Black`, `Patrick Hand`, `Playfair Display Bold`), **`text_color`**, **`shape`** (`none` \| `pill` \| `rounded_rect` \| `circle`), and **`sticker_color`** (shape fill color). | Gives full typography & pill-badge control matching the `MÂY MÂY AUDIO` reference out of the box. |
| **Default Size & Resizing** | Every sticker is resizable (drag corner handle on canvas or width slider, `5%–60%` of canvas width). **Default width = `20%` (1/5 of the 1920px canvas = `384px`)**. | Clean, predictable default proportion that fits comfortably inside vertical-video sidebars without overlapping the center video. |
| **Common Sticker Properties** | Every sticker (`text`, `image`, `gif`) has **`opacity`** (`0.1–1.0`, default `1.0`), **`rotation`** (`-180°..180°`, default `0°`), and **`mirror`** (`false` default). | Consistent controls across all 3 sticker types. |
| **Project-Scope Auto-Save** | Every sticker creation, drag, resize, property edit, or deletion **auto-saves** automatically to the project (`projects.video_template_json` via debounced `PATCH /api/projects/{id}`), synced with the top-bar `Auto-saved ✓` badge. | Zero manual Save clicks; reloading or reopening the project restores the exact sticker layout. |
| **Background Fill + Presets** | Extend `bg_fill_mode` to **`blur` \| `black` \| `solid`** (pastel/custom color swatches like `#FDE4EA`). **Saved Brand Presets** save the complete sticker set (copying image/GIF assets to `data/channel_presets/<preset_id>/`) + background fill + Subscribe style for 1-click channel switching. | Supports pastel sidebar layouts and lets multi-channel creators reuse full brand templates without re-uploading GIFs/images. |
| **Backward Compatibility** | Existing `v1.2.0` projects with a legacy `channel_name` and empty `stickers` automatically migrate `channel_name` into a top-left `text` sticker on load. | Zero breaking changes for existing projects. |

---

## 2. Functional Requirements

- **FR-1 (Create, Place & Resize Stickers on 16:9 Canvas)**:
  - Users can add up to **8** stickers (`+ Text Sticker`, `+ Image Sticker`, `+ GIF / Video Sticker`), drag any sticker freely on the live 16:9 canvas (`TemplatePreviewCanvas`), and resize it via an interactive corner handle or width slider (`5%–60%`, default **`20%`** = 1/5 of canvas width).
- **FR-2 (Text Sticker Properties)**:
  - Text stickers support: multi-line `text`, `font_size` (`18–96px`), `font_family` (5 bundled Vietnamese OFL fonts), `text_color`, `shape` (`none`, `pill`, `rounded_rect`, `circle`), and `sticker_color` (fill color when `shape != "none"`).
  - Auto-wraps long lines cleanly inside the sticker's bounding width so text stays neatly contained within its shape.
- **FR-3 (Image & GIF Stickers)**:
  - `image`: upload `.png`, `.jpg`, `.jpeg`, `.webp` preserving alpha transparency.
  - `gif`: upload `.gif` (or short `.mp4`/`.webm`/`.mov`), muted, looping continuously throughout the video, preserving GIF/WebM transparency.
- **FR-4 (Common Sticker Properties)**:
  - Every sticker exposes:
    - `opacity` (`10%–100%`, default `100%`)
    - `rotation` (`-180°` to `+180°`, default `0°`)
    - `mirror` (toggle, default `false` — flips sticker horizontally, or mirrors on opposite side of canvas; see Section 11 confirmation)
- **FR-5 (Automatic Project-Scope Persistence)**:
  - All sticker edits (position, size, text, color, shape, opacity, rotation, mirror, add/delete) auto-save to `projects.video_template_json` (~350ms debounce) without a manual save button.
- **FR-6 (Solid Color Fill & Brand Presets)**:
  - Support `solid` background fill (pastel swatches + hex picker) alongside `blur` and `black`.
  - Allow saving the current template (all stickers + uploaded image/GIF files + fill mode + Subscribe style) as a reusable **Brand Preset** and applying it to any project in 1 click.

---

## 3. Non-Functional Requirements

- **NFR-1 (Fast Stream-Copy Export Speed)**:
  - Render all static stickers (`text` + `image`) into **one single `1920×1080` RGBA PNG (`static_stickers.png`)** via Pillow (`< 0.15s`).
  - Composite animated `gif` stickers + animated English Subscribe badge during the **short mezzanine preframe pass** only, then concat-demux stream-copy (`-c:v copy`) for the full video length.
- **NFR-2 (1:1 Visual Parity Between Canvas & Rendered MP4)**:
  - Store coordinates as normalized percentages (`x_pct`, `y_pct`, `width_pct` relative to `1920×1080`) so dragging/resizing in the React preview matches the FFmpeg/Pillow output accurately.
- **NFR-3 (Cross-Platform Offline Reliability)**:
  - Bundle all 5 OFL Vietnamese TTF fonts in `assets/fonts/` (picked up automatically by `packaging/looptalr.spec`). Pass all GIF/video files as `-i` inputs to FFmpeg (never raw Windows paths inside `-filter_complex`).
- **NFR-4 (Bilingual UI)**:
  - Localize all Sticker controls in both `frontend/src/i18n/vi.json` and `frontend/src/i18n/en.json`.

---

## 4. System Architecture

```mermaid
flowchart TD
    subgraph Frontend["Step 3: BackgroundStep & Sticker Canvas"]
        CANVAS["TemplatePreviewCanvas.tsx<br/>(Live 16:9 Canvas: Drag-to-Move,<br/>Corner Resize Handle, Opacity/Rotate/Mirror)"]
        PANEL["TemplateControlsPanel.tsx<br/>(Solid/Blur/Black Fill, Subscribe Style,<br/>Sticker List: +Text / +Image / +GIF,<br/>Inspector + Brand Presets)"]
    end

    subgraph Backend["FastAPI Backend"]
        API["routers/video.py<br/>PATCH /projects/{id} (auto-save stickers)<br/>POST/GET/DELETE /video/stickers/upload<br/>POST /channel-presets & /apply"]
        STORE["Local Storage<br/>projects/<id>/stickers/<asset><br/>channel_presets/<preset_id>/<asset>"]
    end

    subgraph Render["Pillow + FFmpeg Pipeline"]
        STATIC["template_overlay.py<br/>Compose all Text + Image stickers<br/>(shapes, fonts, opacity, rotate, mirror)<br/>-> 1x static_stickers.png (1920x1080 RGBA)"]
        ANIM["ffmpeg.py Mezzanine Pass<br/>bg (solid/blur/black) + centered video<br/>+ static_stickers.png<br/>+ looped muted GIF/video inputs (rgba, hflip/rotate/opacity)<br/>+ English Subscribe frames"]
        CONCAT["Concat Demuxer (-c:v copy)<br/>thumb_intro.mp4 + mezzanine.mp4 x N + mixed_audio"]
    end

    PANEL --> CANVAS
    CANVAS -->|auto-save| API
    PANEL --> API
    API --> STORE
    STORE --> STATIC
    STORE --> ANIM
    STATIC --> ANIM
    ANIM --> CONCAT
```

---

## 5. Key Design Evaluations

### 5.1 Unified Sticker Layer vs Hardcoded Channel Name
| Approach | Flexibility | Overlap Risk | Maintenance | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| Hardcoded `channel_name` + separate `gif` slot + separate `callout_text` | Rigid; breaks on unusual layouts | Requires complex aspect-ratio heuristics | 3 separate code paths | **Rejected** |
| **Unified `StickerItem` (`text` \| `image` \| `gif`) on draggable/resizable canvas** | **Full creative freedom** (channel pill, callouts, cats, hearts, GIFs all use 1 model) | **User sees & places visually** on live 16:9 canvas | **1 clean model** in schema, Pillow, FFmpeg & React | **Recommended** |

### 5.2 Static vs Animated Sticker Compositing
- **`text` & `image` stickers** → rendered together into a single `1920×1080` RGBA PNG via Pillow (supports rounded `pill` / `rounded_rect` / `circle` shapes, Vietnamese fonts, exact rotation, horizontal flip/mirror, and alpha opacity in `< 0.15s`).
- **`gif` stickers** → passed as `-ignore_loop 0` (for `.gif`) or `-stream_loop -1` (for `.mp4`/`.webm`/`.mov`) FFmpeg inputs with `format=rgba`, `scale`, optional `hflip` (mirror), `rotate`, `colorchannelmixer=aa=<opacity>`, and `overlay=...:shortest=1` onto the short mezzanine clip—keeping full-length `-c:v copy` export fast.

---

## 6. UX Flow & Progress Transparency

1. **Background Fill**: Choose **Blur**, **Black**, or **Solid Color** (pastel swatches + hex picker).
2. **Stickers Toolbar**: Click **`+ Text`**, **`+ Image`**, or **`+ GIF / Video`** (default size = **20% = 1/5 of canvas width**, placed cleanly in the left sidebar).
3. **Direct Canvas Manipulation**:
   - Click any sticker on the 16:9 preview (or in the sticker list) to select it.
   - **Drag** to move anywhere on the canvas; **drag the bottom-right corner handle** (or adjust the **Size** slider) to resize.
4. **Contextual Sticker Inspector** (shows only for the selected sticker):
   - **Text Sticker**: Text input (multi-line), Font dropdown (5 Vietnamese fonts), Text Size slider, Text Color, Shape (`None` / `Pill` / `Rounded Box` / `Circle`), Sticker Color.
   - **All Stickers**: Size (`5%–60%`), Opacity (`10%–100%`), Rotation (`-180°..180°`), Mirror toggle, Duplicate, Delete.
5. **Auto-Save**: Changes automatically persist to the project (`Auto-saved ✓`).
6. **Brand Presets**: Click **`Save Brand Preset`** to save the entire template + stickers (including uploaded images/GIFs) for 1-click reuse on future videos.

---

## 7. Data & Persistence Model

### `StickerItem` & Streamlined `VideoTemplateConfig` (`backend/schemas.py`)
```python
StickerKind = Literal["text", "image", "gif"]
StickerShape = Literal["none", "pill", "rounded_rect", "circle"]
FontFamily = Literal["baloo2", "be_vietnam_pro", "nunito", "patrick_hand", "playfair"]

class StickerItem(BaseModel):
    id: str
    kind: StickerKind
    # Position & size (normalized to 1920x1080 canvas; default width = 20% = 1/5 canvas)
    x_pct: float = Field(default=16.0, ge=0.0, le=100.0)
    y_pct: float = Field(default=15.0, ge=0.0, le=100.0)
    width_pct: float = Field(default=20.0, ge=5.0, le=60.0)
    # Common properties
    opacity: float = Field(default=1.0, ge=0.1, le=1.0)
    rotation: float = Field(default=0.0, ge=-180.0, le=180.0)
    mirror: bool = False
    # Asset for image / gif (stored under projects/<id>/stickers/)
    asset_filename: str | None = None
    # Text sticker properties
    text: str = Field(default="", max_length=300)
    font_size: int = Field(default=38, ge=18, le=96)
    font_family: FontFamily = "baloo2"
    text_color: str = "#5C1624"
    shape: StickerShape = "pill"
    sticker_color: str = "#C9A6AC"
```

Updated `VideoTemplateConfig`:
- `enabled: bool = False`
- `bg_fill_mode: Literal["black", "blur", "solid"] = "blur"`
- `bg_solid_color: str = "#FDE4EA"`
- `blur_strength: int = Field(default=28, ge=5, le=60)`
- `stickers: list[StickerItem] = Field(default_factory=list, max_length=8)`
- `subscribe_style: Literal["state_toggle", "bounce", "pulse", "none"] = "state_toggle"`
- `subscribe_scale`, `subscribe_margin_x`, `subscribe_margin_y`
- `thumbnail_intro_enabled`, `thumbnail_intro_sec`, `thumbnail_fit_mode`
- `bgm_volume`, `bgm_start_mode`
- *(Legacy `channel_name` kept optional for backward-compatible auto-migration into a `text` sticker on load.)*

### New API Endpoints (`backend/routers/video.py`)
- `POST /api/projects/{project_id}/video/stickers/upload` — Upload `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.mp4`, `.webm`, `.mov` into `projects/<id>/stickers/<id><ext>`, returning `{ asset_filename, kind, preview_url, width, height }`.
- `GET /api/projects/{project_id}/video/stickers/{filename}` — Serve sticker asset for live preview.
- `DELETE /api/projects/{project_id}/video/stickers/{filename}` — Remove unused sticker asset.
- `POST /api/channel-presets` & `POST /api/projects/{project_id}/channel-presets/{preset_id}/apply` — Save/apply Brand Presets including copied sticker image/GIF files.

---

## 8. Proposed Directory Structure

```text
assets/fonts/
├── BeVietnamPro-Bold.ttf                   (existing)
├── Baloo2-ExtraBold.ttf                    [NEW] Cute rounded Vietnamese OFL font (default)
├── Nunito-Black.ttf                        [NEW] Bold rounded Vietnamese OFL font
├── PatrickHand-Regular.ttf                 [NEW] Handwritten Vietnamese OFL font
└── PlayfairDisplay-Bold.ttf                [NEW] Story serif Vietnamese OFL font
backend/
├── schemas.py                              [MODIFY] Add StickerItem, StickerKind, StickerShape, FontFamily; streamline VideoTemplateConfig
├── providers/video/
│   ├── template_overlay.py                 [MODIFY] Multi-font loader + Pillow renderer for text stickers (with pill/rounded_rect/circle shapes) & image stickers (opacity, rotation, mirror) into 1x static_stickers.png
│   └── ffmpeg.py                           [MODIFY] Support bg_fill_mode="solid", composite static_stickers.png + looped muted GIF/video stickers (scale, mirror, rotate, opacity)
└── routers/
    └── video.py                            [MODIFY] Add sticker upload/serve/delete & brand preset save/apply endpoints
frontend/src/
├── types.ts                                [MODIFY] Add StickerItem, StickerKind, StickerShape, FontFamily; update VideoTemplateConfig
├── api/client.ts                           [MODIFY] Add uploadStickerAsset, deleteStickerAsset, getStickerAssetUrl, brand preset helpers
├── i18n/
│   ├── en.json                             [MODIFY] Add Sticker canvas & inspector strings
│   └── vi.json                             [MODIFY] Add Vietnamese equivalents
└── components/
    ├── TemplatePreviewCanvas.tsx           [MODIFY] Solid bg + interactive 16:9 Sticker Canvas (drag-to-move, corner resize handle, live shape/font/opacity/rotation/mirror)
    └── TemplateControlsPanel.tsx           [MODIFY] Streamlined Sticker Manager (+Text/+Image/+GIF, inspector, auto-save) + Brand Presets (replacing hardcoded Channel Name form)
tests/
└── test_video_template.py                  [MODIFY] Tests for text/image/gif stickers (default 1/5 width, shapes, fonts, opacity, rotation, mirror), solid bg, auto-save persistence, max-8 limit, brand preset roundtrip with GIF/image assets
```

---

## 9. Phased Roadmap & Estimated Effort

| Phase | Scope | Key Deliverables | Est. Effort |
| :--- | :--- | :--- | :--- |
| **Phase 1: Fonts, Schemas & Sticker Asset APIs** | Bundle 4 OFL Vietnamese fonts, `StickerItem` schema, sticker upload/serve/delete & brand preset asset APIs | 5 bundled fonts, `StickerItem`, `/video/stickers/*`, `/channel-presets` asset persistence. | ~1.5 hrs |
| **Phase 2: Pillow Sticker Composer & FFmpeg GIF Layering** | `template_overlay.py` + `ffmpeg.py` | `static_stickers.png` (text shapes + image stickers with opacity/rotation/mirror), `solid` bg fill, looped muted alpha-preserving GIF/video FFmpeg compositing. | ~2 hrs |
| **Phase 3: Interactive 16:9 Sticker Canvas & Auto-Save UI** | `TemplatePreviewCanvas`, `TemplateControlsPanel`, `BackgroundStep`, VI/EN i18n | Drag-to-move & corner resize handle (default 1/5 canvas), Text/Image/GIF inspector, auto-save to project, Brand Presets UI. | ~2.5 hrs |
| **Phase 4: Tests, Live Verification & Walkthrough** | `tests/test_video_template.py`, `pytest`, `tsc`/`vite build`, live server probe, `docs/walkthrough.md` | Full automated verification + updated walkthrough. | ~1 hr |

---

## 10. Verification Plan

### Automated Tests
1. `.venv\Scripts\pytest.exe tests/test_video_template.py -v`:
   - Verify `StickerItem` defaults (`width_pct == 20.0`, `opacity == 1.0`, `rotation == 0.0`, `mirror == False`) and max-8 validation.
   - Verify Pillow rendering of `text` stickers across all 4 shapes (`none`, `pill`, `rounded_rect`, `circle`), all 5 bundled Vietnamese fonts, opacity, rotation, and mirror.
   - Verify `image` sticker (transparent `.png`) and animated `gif` sticker (transparent `.gif` / short `.mp4`) render cleanly onto `1920×1080` MP4 over `solid` (`#FDE4EA`), `blur`, and `black` backgrounds with `0` `blackdetect` seams.
   - Verify project auto-save (`PATCH /api/projects/{id}` with `video_template.stickers`) persists & reloads identically, and Brand Preset save/apply copies sticker assets cleanly.
2. `cd frontend; npx tsc --noEmit; npm run build` — 0 errors.

### Manual & Live Verification
- Boot local server (`127.0.0.1`), upload a `9:16` video, choose `Solid Color` (`#FDE4EA`), create a `Text` sticker (`"MÂY MÂY AUDIO"`, pill shape, Baloo 2 font), an `Image` cat sticker, and a `GIF` sticker; drag & resize on canvas (confirming 1/5 default width), toggle opacity/rotation/mirror, reload page to verify auto-save, render MP4, and inspect output.

---

## 11. Review Comments

> [!IMPORTANT]
> **1 Quick Clarification on `mirror`**:
> When `mirror` is toggled ON for a sticker, should it:
> - **(A) Flip horizontally** (mirror the sticker artwork left-to-right, e.g., facing a cat sticker the opposite way), **or**
> - **(B) Mirror-duplicate on the opposite side of the canvas** (e.g., placing an identical copy at `100% - x_pct`, like `MÂY MÂY AUDIO` on both top-left and top-right)?
> *(Or both — e.g., `Flip` + `Mirror to opposite side`?)*
