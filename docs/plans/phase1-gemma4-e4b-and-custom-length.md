# Phase 1 Implementation Plan: Gemma 4 E4B Upgrade, Anti-Leakage Controls & Custom Word Count

> **Status**: Draft for User Review  
> **Scope**: Phase 1 — Model upgrade to Gemma 4 E4B, anti-leakage sampling & CJK guardrails, user-defined `target_words`, and dynamic flat / 2-tier outline planning.  
> **Deferred to Phase 2**: Full Story Harness (SQLite World State Snapshots, JSON Delta Reducer, FTS5 Entity Recall, and Continuity Gate).

---

## 1. Goal & Aligned Decisions

| Decision Area | Aligned Choice | Notes / Context |
| :--- | :--- | :--- |
| **Default Managed Model** | `unsloth/gemma-4-E4B-it-GGUF` (`gemma-4-E4B-it-Q4_K_M.gguf`, ~4.98 GB, Apache 2.0) | Ungated Hugging Face download; replaces `qwen2.5-3b-instruct-q4_k_m.gguf` as the default managed GGUF. |
| **`llama-server` Launch Flags** | `--jinja`, `-c 8192` (scalable to `12288` if free RAM > 8 GB), `--cache-type-k q8_0`, `--cache-type-v q8_0`, `-ngl auto`, plus `cache_prompt: true` in `/v1/chat/completions` | `--jinja` is required for Gemma 4's chat template and thinking tags; `q8_0` KV cache keeps RAM footprint safe on 16 GB machines. |
| **Thinking Mode Control** | Disable thinking (`chat_template_kwargs: {"enable_thinking": false}`) on prose streaming passes; optional concise planning on Pass 0 | Prevents raw reasoning traces from leaking into prose streams and preserves streaming speed. |
| **Anti-Leakage Sampling & Guardrails** | Un-stack token penalties (`presence_penalty=0.0`, `frequency_penalty=0.0`, `repeat_penalty=1.04` on `llama-server` / `1.07` on Ollama, `temperature=0.65`, `min_p=0.08`, DRY `dry_multiplier=0.8`, `dry_allowed_length=3`), explicit 100% Vietnamese prompt rule, and CJK script detection (`[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f]`) in `SentenceStreamGuard` | Eliminates Chinese/English token fallback caused by stacked penalties while keeping DRY anti-repetition active. |
| **User-Defined Target Word Count** | Remove hard 5,000-word cap in Step 1 (`max_story_words = 0` for unlimited; preserve backward compatibility when an explicit positive cap is passed), add optional `target_words` (`300–100,000`) to `StoryGenerateRequest` alongside `short/medium/long` quick presets (`1000 / 2500 / 4500`) | Lets creators generate any story length while keeping quick-select presets for 1-click convenience. |
| **Dynamic Hierarchical Outline** | `<= 2,500` words → 3–6 flat beats; `2,500–8,000` words → 6–16 flat beats; `> 8,000` words → 2-tier **Chapter → Scene Beats** (~2,500 words/chapter, 4–6 scenes/chapter, expanded just-in-time per chapter) | Keeps every prompt cleanly inside the 8K context budget regardless of total story length. |
| **Disk & Downstream Safety** | Raise `MIN_DOWNLOAD_DISK_MB` in `backend/providers/llm/llama_server.py` from `2560.0` to `6144.0` (6 GB); keep NFR-4 disk/RAM checks in Step 2 (TTS) & Step 3 (Render) and show a soft duration warning in Step 1 when `wordCount > 5000` | Covers the ~4.98 GB GGUF + `.part` download headroom and protects long-form TTS/FFmpeg stages. |
| **Scope Boundary** | Phase 2 (Full Story Harness, SQLite World State Snapshots, FTS5 Entity Recall, Continuity Gate) is deferred to a separate plan after Phase 1 is verified | Reduces delivery risk and validates Gemma 4 E4B quality/speed in production first. |

---

## 2. Functional Requirements

- **FR-1 (Gemma 4 E4B Runtime & Thinking Control)**: Update `Settings` (`backend/config.py`) and `ManagedLlamaServerProvider` (`backend/providers/llm/llama_server.py`) to default to `gemma-4-E4B-it-Q4_K_M.gguf` (`unsloth/gemma-4-E4B-it-GGUF`). Launch `llama-server` with `--jinja`, `-c 8192` (or `12288` when `psutil.virtual_memory().available > 8 GB`), `--cache-type-k q8_0`, `--cache-type-v q8_0`, and `-ngl auto`. Forward `cache_prompt: true` and `chat_template_kwargs: {"enable_thinking": false}` on prose streaming passes.
- **FR-2 (Anti-Leakage Sampling, Vietnamese-Only Prompt & CJK Guardrail)**:
  - Un-stack token-level penalties in `SamplingConfig` (`backend/providers/llm/base.py`): `presence_penalty=0.0`, `frequency_penalty=0.0`, `repeat_penalty=1.04` (`llama-server`) / `1.07` (`ollama`), `temperature=0.65`, `min_p=0.08`, and `dry_multiplier=0.8`, `dry_allowed_length=3`.
  - Add explicit *"100% Vietnamese only, no Chinese/English words"* rules to `build_vietnamese_story_prompt`, `build_outline_messages`, `build_scene_messages`, and `build_beat_expansion_messages`.
  - Add CJK script detection (`[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f]`) to `SentenceStreamGuard` (`backend/providers/llm/repetition.py`) to drop/trim leaked CJK sentences, increment `cjk_trims`, and trigger beat retry when needed.
- **FR-3 (User-Defined `target_words` & Removal of Hard 5,000-Word Cap)**:
  - Add `target_words: int | None = Field(default=None, ge=300, le=100000)` to `StoryGenerateRequest` (`backend/schemas.py`). When `target_words` is provided, it overrides the `length` preset (`short=1000`, `medium=2500`, `long=4500`).
  - Set `Settings.max_story_words = 0` (`0` = unlimited in Step 1). Both `ProjectRepository.update()` and `story.py` / `stream_outline_guided_story()` enforce a hard word cap **only** when `max_story_words > 0`, preserving backward compatibility for tests or configs that pass a positive cap.
- **FR-4 (Dynamic Flat / 2-Tier Chapter Outline Planning)**:
  - `<= 2,500` words: 3–6 flat beats (~400–500 words/beat).
  - `2,500–8,000` words: 6–16 flat beats (~450–550 words/beat).
  - `> 8,000` words: 2-tier **Chapter → Scene Beats** (~2,500 words/chapter, 4–6 scenes/chapter). Pass 0 plans the high-level chapters, and each chapter's scene beats are expanded just-in-time before writing that chapter, emitting `planning_chapter` SSE status and updating the collapsible outline preview.
- **FR-5 (Capability-Aware `OllamaLLMProvider` Parity)**: `OllamaLLMProvider` (`backend/providers/llm/ollama.py`) continues sharing `stream_outline_guided_story()`, receives the un-stacked `SamplingConfig` (`repeat_penalty=1.07`, `presence_penalty=0.0`, `frequency_penalty=0.0`, `temperature=0.65`, `min_p=0.08`), and gracefully ignores `llama-server`-only fields (`dry_*`, `cache_prompt`, `chat_template_kwargs`).
- **FR-6 (Pre-Flight 6 GB Disk Guardrail & Downstream Warnings)**: Raise `MIN_DOWNLOAD_DISK_MB` to `6144.0` (6 GB) in `llama_server.py` with updated VI/EN messages. In Step 1 UI (`StoryStep.tsx`), display a non-blocking soft duration/disk warning when `wordCount > 5000` or `targetWords > 5000`, while keeping existing NFR-4 disk/RAM checks in Step 2 (TTS) and Step 3 (Render).
- **FR-7 (Accurate SSE & Token Accounting)**: Emit `planning_outline`, `planning_chapter` (for `> 8,000` words), `writing_scene`, `retrying_scene`, and `outline` SSE events, and accumulate `prompt_tokens` and `completion_tokens` across all outline, chapter, scene, and expansion passes into `step_metrics`.

---

## 3. Non-Functional Requirements

- **NFR-1 (RAM & Context Safety)**: Keep `-c 8192` (max `12288` when free RAM > 8 GB) with `--cache-type-k q8_0 --cache-type-v q8_0` so Gemma 4 E4B fits comfortably alongside OS overhead on 16 GB RAM machines.
- **NFR-2 (Zero New Heavy Dependencies)**: Implement all outline parsing, 2-tier chapter expansion, and CJK/repetition filtering using Python standard library modules (`re`, `json`, `dataclasses`, `collections`).
- **NFR-3 (Streaming Latency & Prompt Caching)**: Enable `cache_prompt: true` on `llama-server` requests and disable thinking on prose passes so TTFT remains fast across multi-scene generation.
- **NFR-4 (Clutter-Free, Low-Vision-Friendly UI)**: Preserve the Step 1 wizard layout, `≥ 18px` typography, `≥ 48px` interactive targets, and high-contrast `#1E1B3A` on `#FFFDF5` palette; add only a clean numeric `target_words` input alongside existing `short/medium/long` pills.
- **NFR-5 (Cross-OS Compatibility)**: Maintain identical behavior on macOS (`Metal` / `x64`), Windows (`Vulkan` / `CPU` fallback with `CREATE_NO_WINDOW`), and Linux, including PyInstaller frozen builds (`dist/LoopTalr`).
- **NFR-6 (Deterministic Offline Testability)**: All new sampling configs, CJK filtering, custom `target_words` validation, `max_story_words = 0` semantics, and 2-tier chapter outline planning must be unit-testable offline using fake async streams.

---

## 4. System Architecture

```mermaid
flowchart TD
    UI["Step 1: StoryStep UI\n(Presets + Custom target_words + Soft >5k Warning)"] -->|"POST /api/projects/{id}/story/generate"| Router["story.py Router"]
    Router --> Auto["AutoLLMProvider"]
    Auto -->|"Ollama running?"| Ollama["OllamaLLMProvider\n(repeat_penalty=1.07, temp=0.65)"]
    Auto -->|"Managed fallback"| Managed["ManagedLlamaServerProvider\n(gemma-4-E4B-it-Q4_K_M.gguf, --jinja, -c 8192/12288, q8_0 KV)"]

    Ollama --> Orch["stream_outline_guided_story()"]
    Managed --> Orch

    Orch -->|"<= 8,000 words"| Flat["Pass 0: Flat Beats (3..16)\nVietnamese-only + SamplingConfig.for_outline"]
    Orch -->|"> 8,000 words"| Tier2["Pass 0: Chapters (~2.5k words/ch)\n+ Just-in-Time Chapter Beat Expansion"]

    Flat --> Loop["Beat k = 1..N\n(enable_thinking=false, cache_prompt=true, DRY)"]
    Tier2 --> Loop
    Loop --> Guard["SentenceStreamGuard\n(Repetition + CJK Script Filter + Overlap Retry)"]
    Guard -->|"Clean SSE chunks"| DB["SQLite (unlimited Step 1 when max_story_words=0)\n+ step_metrics"]
```

### Provider & OS Notes
- **`ManagedLlamaServerProvider`**: Downloads `gemma-4-E4B-it-Q4_K_M.gguf` (~4.98 GB) resumptively into `<data_dir>/models/llm/` after checking `>= 6144 MB` free disk. Passes `--jinja`, `--cache-type-k q8_0`, `--cache-type-v q8_0`, `-ngl auto`, and adaptive `-c` (`8192` default, `12288` if free RAM > 8 GB).
- **`OllamaLLMProvider`**: Preserves full compatibility for users running local Ollama, applying un-stacked sampling options without `llama-server`-specific payload keys.

---

## 5. Key Design Evaluations

| Design Area | Options Considered | Trade-offs | Recommendation |
| :--- | :--- | :--- | :--- |
| **1. Gemma 4 E4B Quant** | **A.** `Q4_K_M` (~4.98 GB)<br>**B.** `Q3_K_M` / `IQ4_XS` (~3.8–4.2 GB) | **A** preserves Vietnamese nuance and Per-Layer Embedding accuracy cleanly; **B** saves ~0.8–1.0 GB disk at the cost of higher phrasing degradation. | **Option A (`Q4_K_M`)** with `MIN_DOWNLOAD_DISK_MB = 6144.0`. |
| **2. Context Window Size** | **A.** `-c 8192` (adaptive `12288`) + `q8_0` KV cache<br>**B.** `-c 32768` | **A** keeps total RAM around ~3.5–4.0 GB on 16 GB machines and works seamlessly with compact beat prompts; **B** risks OOM on 8–16 GB laptops. | **Option A (`-c 8192` / `12288` + `q8_0` KV)**. |
| **3. Long-Form Planning (`> 8,000` words)** | **A.** Flat list of 20–40 beats upfront<br>**B.** 2-Tier Chapter → Scene Beats expanded per chapter | **A** overflows outline `max_tokens` and causes later beats to lose focus; **B** keeps each planning call compact (~4–6 beats/chapter) and coherent. | **Option B (2-Tier Chapter → Scene)** for `target_words > 8000`. |
| **4. Word Limit Enforcement** | **A.** Hard 5,000-word cap everywhere<br>**B.** Unlimited Step 1 (`max_story_words = 0`) + soft UI warning + downstream Step 2/3 disk/RAM checks | **A** blocks user request for custom lengths; **B** unlocks arbitrary lengths while protecting TTS/FFmpeg stability under NFR-4. | **Option B**. |

---

## 6. UX Flow & Progress Transparency

1. **Length Selection in `StoryStep.tsx`**:
   - Quick-select preset pills: **Short (~1,000)**, **Medium (~2,500)**, **Long (~4,500)**.
   - Editable numeric `target_words` input (`300–100,000`, step `500`) synced with presets when clicked or customized freely.
   - Non-blocking soft info/warning banner when `targetWords > 5000` or `wordCount > 5000` (noting longer AI generation, TTS synthesis, and video render time).
2. **Real-Time SSE Progress & Collapsible Outline**:
   - `planning_outline` → `planning_chapter` (if `> 8,000` words) → `writing_scene` → `retrying_scene` (if overlap or CJK drift triggers retry) → `done`.
   - Collapsible Story Outline panel displays all planned beats (and dynamically appends expanded chapter beats for `> 8,000`-word stories) with live `Writing` / `Done` badges.

---

## 7. Data & Persistence Model

- **SQLite Schema**: No breaking migration required; `projects` already stores `story_text`, `word_count`, `prompt_tokens`, `completion_tokens`, and `llm_model`.
- **`max_story_words = 0` Semantics**:
  - `Settings.max_story_words` defaults to `0` (meaning unlimited in Step 1).
  - `ProjectRepository.update()` and `story.py` / `stream_outline_guided_story()` only enforce the cap when `max_story_words > 0`.
- **Telemetry (`step_metrics.metadata`)**: Track `target_words`, `chapters_planned`, `beats_planned`, `beats_written`, `cjk_trims`, `repetition_trims`, `beat_retries`, and `scene_expansions`.

---

## 8. Proposed Directory Structure

| File | Action | Purpose |
| :--- | :--- | :--- |
| `backend/config.py` | **Modify** | Switch default managed GGUF to `gemma-4-E4B-it-Q4_K_M.gguf` (`unsloth/gemma-4-E4B-it-GGUF`) and set `max_story_words = 0`. |
| `backend/schemas.py` | **Modify** | Add `target_words: int \| None` (`300–100000`) to `StoryGenerateRequest`. |
| `backend/db/repositories.py` | **Modify** | Allow unlimited `story_text` word count when `max_story_words <= 0`. |
| `backend/routers/story.py` | **Modify** | Resolve `target_words` from request/preset and enforce `max_story_words` only when `> 0`. |
| `backend/providers/llm/repetition.py` | **Modify** | Add CJK script detection (`has_cjk_leakage`), strip/drop CJK sentences, and track `cjk_trims`. |
| `backend/providers/llm/base.py` | **Modify** | Un-stack `SamplingConfig`, add 100% Vietnamese prompt rules, support custom `target_words` + dynamic beat counts + 2-tier chapter outline for `> 8,000` words, and track `cjk_trims` / `chapters_planned`. |
| `backend/providers/llm/llama_server.py` | **Modify** | Update default model, raise `MIN_DOWNLOAD_DISK_MB` to `6144.0`, add `--jinja`, `--cache-type-k q8_0`, `--cache-type-v q8_0`, adaptive `-c`, `cache_prompt: true`, and `chat_template_kwargs` (`enable_thinking: false` for prose). |
| `backend/providers/llm/ollama.py` | **Modify** | Pass `target_words` to `stream_outline_guided_story()` and align un-stacked `SamplingConfig` options. |
| `frontend/src/types.ts` & `frontend/src/api/client.ts` | **Modify** | Add `target_words?: number` to `generateStoryStream` request payload. |
| `frontend/src/pages/StoryStep.tsx` | **Modify** | Add custom `target_words` input alongside `short/medium/long` pills, remove hard `5000` save block, and show soft warning when `> 5000` words. |
| `frontend/src/i18n/en.json` & `frontend/src/i18n/vi.json` | **Modify** | Add bilingual labels for custom word count and soft `> 5,000`-word duration/disk notice. |
| `tests/test_story_quality.py`, `tests/test_managed_llm.py`, `tests/test_phase3_story.py` | **Modify** | Update and add offline unit tests for Gemma 4 E4B flags, 6 GB disk check, un-stacked sampling, CJK filter, custom `target_words`, `max_story_words = 0`, and 2-tier chapter planning. |

---

## 9. Phased Roadmap & Estimated Effort

| Sub-Phase | Scope | Est. Effort |
| :--- | :--- | :--- |
| **1A — Model, Sampling & CJK Guard** | `config.py`, `llama_server.py`, `ollama.py`, `repetition.py`, `SamplingConfig` & Vietnamese-only prompts in `base.py` | ~0.5 day |
| **1B — Custom `target_words` & 2-Tier Outline** | `schemas.py`, `repositories.py`, `story.py`, dynamic flat + chapter-based outline planner in `base.py` | ~0.5 day |
| **1C — Frontend, Tests & Verification** | `StoryStep.tsx`, i18n, `types.ts`, `client.ts`, unit tests, live `127.0.0.1` probe, `docs/walkthrough.md` + screenshots, Windows rebuild & `--smoke-test` | ~0.5 day |

---

## 10. Verification Plan

1. **Automated Tests (outside sandbox on Windows)**:
   - `.venv\Scripts\python.exe -m pytest tests/test_story_quality.py tests/test_managed_llm.py tests/test_phase3_story.py -q`
   - Full `pytest` suite check.
   - `npx tsc --noEmit` and `npm run build` (`vite build`) in `frontend/`.
2. **Live Local Server & Desktop Verification**:
   - Boot `uvicorn backend.main:app --host 127.0.0.1 --port 8765`, probe `/api/health`, `/api/story/status`, `/`, and capture updated UI screenshots into `docs/screenshots/`.
   - Update `docs/walkthrough.md` in place.
   - Rebuild `dist/LoopTalr/LoopTalr.exe` via `.\packaging\build_windows.ps1` and verify `.\dist\LoopTalr\LoopTalr.exe --smoke-test` exits with code `0`.
3. **Manual E2E Quality Checks**:
   - Generate 1,000-word, 4,500-word, and 10,000-word Vietnamese stories with Gemma 4 E4B and verify: (a) zero Chinese/English leakage, (b) matched target word counts, and (c) smooth streaming without thinking-tag leakage.

---

## 11. Review Comments

> **Open Questions for Reviewer**:
> 1. **Gemma 4 E4B `Q4_K_M` Download Size (~4.98 GB)**: Because Gemma 4 E4B includes Per-Layer Embeddings, `gemma-4-E4B-it-Q4_K_M.gguf` is ~4.98 GB on disk and requires raising `MIN_DOWNLOAD_DISK_MB` to `6144 MB` (6 GB). Please confirm this disk footprint is acceptable for first-run download on target machines.
> 2. **Soft Warning vs. Hard Cap at 5,000 Words**: Removing the hard 5,000-word cap in Step 1 (`max_story_words = 0`) allows arbitrarily long stories, with a non-blocking duration/disk warning above 5,000 words while Step 2 (TTS) and Step 3 (Render) retain NFR-4 pre-flight disk/RAM checks. Please confirm this behavior matches your expectation.
