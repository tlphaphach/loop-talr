# Story Quality Upgrade: Outline-First Pipeline, Sampling Controls & Repetition Guardrails

## 1. Goal & Aligned Decisions

| Decision Area | Aligned Choice | Notes / Context |
|---|---|---|
| **Scope** | Implement **#1** (Outline-First Beat-by-Beat pipeline), **#2** (Sampling & DRY anti-repetition tuning), and **#4** (Streaming & cross-scene repetition guardrails + single retry with escalated penalty) | **#3** (larger default model / cloud BYOK selector) is explicitly out of scope for this phase. |
| **Target Providers** | `ManagedLlamaServerProvider` (`backend/providers/llm/llama_server.py`) & `OllamaLLMProvider` (`backend/providers/llm/ollama.py`) | Both share orchestration in `backend/providers/llm/base.py` via `StreamOnceFn`. |
| **Frontend Impact** | Additive non-breaking collapsible outline preview | `frontend/src/pages/StoryStep.tsx` renders dynamic `status` SSE events and surfaces the `outline` SSE event as a collapsible beat preview in the Story Editor. |
| **Backward Compatibility** | Preserve `LLMProvider` protocol, `POST /api/projects/{project_id}/story/generate` SSE contract, and `max_story_words` (`5000`) cap | Existing `AutoLLMProvider`, `story.py` router, and SQLite persistence remain intact. |

---

## 2. Functional Requirements

- **FR-1 (Outline-First Planning Pass)**: Before generating prose, run a short structured planning call (not streamed into the story text buffer; emits SSE `status` with `stage: "planning_outline"`). The planner generates numbered Vietnamese story beats with distinct plot events:
  - `short`: 3 beats (~300–350 words each, target ~1,000 words)
  - `medium`: 5 beats (~450–500 words each, target ~2,500 words)
  - `long`: 7 beats (~600–650 words each, target ~4,500 words)
  - Include a resilient parser supporting numbered lists (`1. ...`), bulleted lists, and JSON array fallback, plus a deterministic fallback beat template if a small model fails to emit valid beats.

- **FR-2 (Beat-by-Beat Scene Generation)**: Replace blind `stream_with_length_enforcement` continuation with beat-by-beat scene generation (`stream_outline_guided_story` in `backend/providers/llm/base.py`). Each beat pass receives:
  1. The original user prompt,
  2. The full compact beat outline (so the model knows both prior events and upcoming beats),
  3. Only the last ~200–250 words of the previous scene for smooth tonal continuity (replacing the current 700-word tail that causes echoing),
  4. Explicit instructions to write **only** Beat `k` of `N`, avoid repeating earlier events, and either keep the story open (`k < N`) or deliver a satisfying ending (`k == N`).
  - Emit SSE `writing_scene` status events with bilingual progress (`Writing scene k/N...` / `Đang viết cảnh k/N...`).

- **FR-3 (Provider Sampling & Anti-Repetition Tuning)**: Introduce a `SamplingConfig` dataclass in `backend/providers/llm/base.py` passed through `StreamOnceFn`, with dedicated presets:
  - **Outline pass**: `temperature=0.5`, `top_p=0.9`, `min_p=0.05`, `repeat_penalty=1.1`, `max_tokens=512`.
  - **Scene pass**: `temperature=0.75`, `top_p=0.9`, `min_p=0.05`, `repeat_penalty=1.12`, `repeat_last_n=256`, `presence_penalty=0.3`, `frequency_penalty=0.25`, plus `llama-server` DRY sampler fields (`dry_multiplier=0.8`, `dry_base=1.75`, `dry_allowed_length=3`, `dry_penalty_last_n=512`).
  - **Retry pass (when repetition triggers)**: `presence_penalty=0.55`, `frequency_penalty=0.45`, `repeat_penalty=1.18`, `temperature=0.82`.
  - Wire these parameters into `ManagedLlamaServerProvider._stream_chat_once` (OpenAI-compatible JSON payload + llama.cpp extension fields) and `OllamaLLMProvider._stream_chat_once` (`options` dict: `temperature`, `top_p`, `min_p`, `repeat_penalty`, `repeat_last_n`, `presence_penalty`, `frequency_penalty`).

- **FR-4 (In-Stream & Cross-Scene Repetition Guardrails)**: Add a lightweight, zero-dependency repetition detector (`backend/providers/llm/repetition.py`) that:
  - **Intra-scene loop detection**: Tracks consecutive duplicated words/phrases and rolling 5-grams within a scene; halts/trims the degenerate tail if a 5-gram repeats >= 4 times or consecutive word/phrase echoing occurs.
  - **Cross-scene duplication detection**: Computes sentence and 6-gram overlap against earlier committed scenes (threshold >= `0.35`).
  - **Sentence-buffered streaming + single retry**: Buffers chunks up to sentence boundaries (`[.!?…]` / newline) so duplicate sentences are suppressed before hitting SSE, while still streaming completed sentences in real time. If an entire beat finishes with excessive cross-scene overlap or degenerate repetition, trigger at most 1 retry of that beat with escalated penalties (emitting SSE `retrying_scene`) before committing.

- **FR-5 (Strict Word Cap & Clean Scene Transitions)**: Enforce `max_story_words` (`5000`) across all scenes, strip accidental markdown headings or scene labels (`# ...`, `Cảnh 1:`, `**...**`) that small models occasionally leak despite prompt instructions, and separate committed scenes cleanly with `\n\n`.

---

## 3. Non-Functional Requirements

- **NFR-1 (Latency & Streaming Feel)**: Outline generation is capped at `max_tokens=512` (~2–5s) before Scene 1 begins streaming; the UI immediately receives `planning_outline` status so it never appears frozen.
- **NFR-2 (Zero New Heavy Dependencies)**: Use only Python standard library modules (`re`, `dataclasses`, `collections`, `json`) for outline parsing, markdown cleanup, and repetition detection.
- **NFR-3 (8K Context Budget)**: Every LLM call (outline + each beat) must remain well inside the 8,192-token context window (`-c 8192` / `num_ctx: 8192`), targeting <= ~1,500 prompt tokens per beat.
- **NFR-4 (Deterministic Testability)**: All outline parsing, beat prompting, sampling config forwarding, and repetition detection logic must be unit-testable offline using fake stream functions (no live LLM required in CI).
- **NFR-5 (Cross-Platform & Packaged Desktop Compatibility)**: Must behave identically on Windows and macOS, including PyInstaller frozen builds (`dist/LoopTalr`).

---

## 4. System Architecture

```mermaid
flowchart TD
    A["User Prompt + Length (short/medium/long)"] --> B["POST /api/projects/{id}/story/generate"]
    B --> C["AutoLLMProvider (Ollama or Managed llama-server)"]
    C --> D["stream_outline_guided_story()"]
    D --> E["Pass 0: Planning Outline\n(SamplingConfig.for_outline)"]
    E --> F["parse_story_outline()\n+ Deterministic Fallback"]
    F --> G{"Beat k = 1..N"}
    G --> H["build_scene_messages()\n(Prompt + Full Outline + <=250w Tail)"]
    H --> I["_stream_chat_once()\n(SamplingConfig.for_scene + DRY)"]
    I --> J["RepetitionGuard\n(Sentence Buffer + Loop Cutoff + Overlap Check)"]
    J -->|"Severe overlap & retries == 0"| K["Retry Beat k Once\n(SamplingConfig.for_retry + SSE retrying_scene)"]
    K --> I
    J -->|"Clean / Trimmed"| L["Strip Markdown Artifacts\n& Emit SSE chunk"]
    L -->|"k < N and words < max_words"| G
    L -->|"k == N or word cap reached"| M["Persist story_text & step_metrics to SQLite\nEmit SSE done"]
```

### Provider Parameter Notes
- **`llama-server` (`ManagedLlamaServerProvider`)**: Accepts standard OpenAI fields (`temperature`, `top_p`, `presence_penalty`, `frequency_penalty`, `max_tokens`) alongside llama.cpp sampling extensions (`min_p`, `repeat_penalty`, `repeat_last_n`, `dry_multiplier`, `dry_base`, `dry_allowed_length`, `dry_penalty_last_n`) directly in the `/v1/chat/completions` JSON body.
- **`Ollama` (`OllamaLLMProvider`)**: Accepts `temperature`, `top_p`, `min_p`, `repeat_penalty`, `repeat_last_n`, `presence_penalty`, `frequency_penalty`, `num_ctx`, and `num_predict` inside the `/api/chat` `options` object.

---

## 5. Key Design Evaluations

| Design Area | Options Considered | Trade-offs | Recommendation |
|---|---|---|---|
| **1. Outline Format** | **A.** Numbered plain-text list (`1. ...`) with JSON fallback<br>**B.** Strict JSON schema | Small 3B models frequently break strict JSON with unescaped Vietnamese quotes or trailing text, whereas numbered lines are natural and reliable. | **Option A**: Prompt for a numbered Vietnamese beat list (`1. ...` .. `N. ...`), with JSON array parsing as a secondary fallback and deterministic beat templates if parsing yields too few beats. |
| **2. Streaming vs. Beat-Buffered Retry** | **A.** Unbuffered raw token streaming + post-hoc DB cleanup<br>**B.** Full-beat buffering (no live text until beat completes)<br>**C.** Sentence-buffered streaming + rolling loop cutoff | **A** leaks duplicate sentences into the live UI before cleanup; **B** makes the UI look stalled for 15–30s per scene; **C** streams completed sentences in real time while suppressing duplicate sentences and halting intra-scene loops early. | **Option C**: Sentence-buffered streaming (`RepetitionGuard`) for live UX, paired with intra-scene 5-gram loop cutoff and a single beat retry when cross-scene overlap exceeds `0.35`. |
| **3. Context Window Strategy** | **A.** Full story history + 700-word tail<br>**B.** Full compact outline + 200–250-word tail | **A** bloats prompt tokens and encourages small models to echo the 700-word tail; **B** keeps prompt size under ~1,500 tokens, preserves global plot awareness via the outline, and smooths transitions without echoing. | **Option B**: Pass the full compact outline + last ~200–250 words of the previous scene. |

---

## 6. UX Flow & Progress Transparency

The existing SSE contract in `backend/routers/story.py` and `frontend/src/pages/StoryStep.tsx` handles bilingual `status` events without frontend code changes:

1. **`generating` (`5%`)**: Initial job start from `story.py`.
2. **`planning_outline` (`10%`)**: `"Planning story outline..."` / `"Đang lập dàn ý câu chuyện..."` while Pass 0 generates beats.
3. **`writing_scene` (`15%` → `90%`)**: Scaled linearly across beats `1..N`, e.g. `"Writing scene 2/5..."` / `"Đang viết cảnh 2/5..."`, while sentences stream live via `chunk` events.
4. **`retrying_scene` (optional)**: `"Refining scene 2/5 to avoid repetition..."` / `"Đang viết lại cảnh 2/5 để tránh lặp nội dung..."` if the repetition guardrail triggers a single retry.
5. **`done` (`100%`)**: Final persisted `story_text`, token totals, and `step_metrics`.

---

## 7. Data & Persistence Model

- **SQLite Schema**: No schema migration required. The `projects` table already stores `story_text`, `prompt_text`, `llm_model`, `prompt_tokens`, `completion_tokens`, and `word_count`.
- **Observability (`step_metrics.metadata`)**: Enrich the `story` step metric metadata JSON with outline and guardrail telemetry (`beats_planned`, `beats_written`, `repetition_trims`) for diagnostics in `looptalr.log` and reporting.

---

## 8. Proposed Directory Structure

| File | Action | Purpose |
|---|---|---|
| `backend/providers/llm/repetition.py` | **Create** | `RepetitionGuard`, rolling 5-gram/6-gram loop detection, sentence-level deduplication, and markdown heading/label stripper (`# ...`, `Cảnh 1:`, `**...**`). |
| `backend/providers/llm/base.py` | **Modify** | Add `SamplingConfig`, `OutlineBeat`, `build_outline_messages`, `parse_story_outline`, `build_scene_messages`, and `stream_outline_guided_story` (replacing `stream_with_length_enforcement` while keeping compatibility if referenced). |
| `backend/providers/llm/llama_server.py` | **Modify** | Accept `SamplingConfig` in `_stream_chat_once` and forward sampling + llama.cpp DRY parameters. |
| `backend/providers/llm/ollama.py` | **Modify** | Accept `SamplingConfig` in `_stream_chat_once` and forward sampling options in `options`. |
| `tests/test_story_quality.py` | **Create** | Unit tests for outline parsing (numbered, bulleted, malformed fallback), beat prompting, sampling/DRY payload forwarding, intra-scene loop cutoff, cross-scene deduplication, and markdown stripping. |
| `tests/test_phase3_story.py` | **Modify** | Update `test_story_length_enforcement_continuation` to align with the new outline-guided beat pipeline. |

---

## 9. Phased Roadmap & Estimated Effort

1. **Phase 1 — Sampling Controls & Provider Payload Wiring (~1–2h)**: Implement `SamplingConfig` presets and wire them into `ManagedLlamaServerProvider` and `OllamaLLMProvider`.
2. **Phase 2 — Outline-First Beat Planner & Scene Orchestration (~2–3h)**: Implement `OutlineBeat`, `build_outline_messages`, `parse_story_outline`, `build_scene_messages`, and `stream_outline_guided_story`.
3. **Phase 3 — Repetition Guardrails & Markdown Artifact Cleanup (~1–2h)**: Implement `RepetitionGuard`, sentence-buffered streaming, cross-scene overlap retry, and markdown stripping.
4. **Phase 4 — Unit Tests, Live Verification & Walkthrough Update (~1–2h)**: Add `tests/test_story_quality.py`, update `tests/test_phase3_story.py`, run `pytest`, `tsc --noEmit`, `vite build`, test live Vietnamese generation, and update `docs/walkthrough.md` if user-facing behavior changes warrant it.

---

## 10. Verification Plan

### Automated Checks
- Run `pytest` (including `tests/test_story_quality.py` and `tests/test_phase3_story.py`) verifying:
  - Outline parsing across numbered lists, bulleted lists, JSON fallback, and malformed output fallback.
  - Exact sampling and DRY fields forwarded to `llama-server` and `ollama`.
  - Beat progression: each beat receives the full outline and a <= 250-word tail from the previous scene.
  - Intra-scene word/5-gram loop detection & tail cutoff.
  - Cross-scene duplicate sentence suppression and single-retry escalation.
  - `max_story_words` (`5000`) cap enforcement and markdown heading cleanup.
- Run frontend checks (`tsc --noEmit` and `vite build`) to confirm zero regressions.

### Manual Checks
- Boot the live local server on `127.0.0.1` and generate both a `short` and `medium` Vietnamese story with the local model.
- Inspect the generated stories to confirm clear plot progression across scenes, natural endings, and absence of duplicated words or repetitive paragraphs.
- If packaged Windows desktop files are affected, rebuild `dist/LoopTalr` and verify `--smoke-test` per `.agents/skills/windows-desktop-build-debug/SKILL.md`.

---

## 11. Review Comments

- *Reviewer decision*: Surfaced the generated beat outline as a collapsible preview in the Story Editor UI (`StoryStep.tsx`) with live active-beat highlighting.
- *Add any adjustments to target beat counts, sampling defaults, or repetition thresholds below before approval.*
