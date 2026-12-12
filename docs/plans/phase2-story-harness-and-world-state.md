# Phase 2 Implementation Plan: Lightweight Story Harness, World State & 4-Tier Long-Term Memory

> **Status**: Approved (with adaptive critique cadence & per-beat UI retry)  
> **Scope**: Phase 2 — Python-native Lightweight Story Harness, genre-adaptive `StoryBible` & `WorldRules`, 4-tier fixed-budget memory, evidence-backed `WorldState` reducer, 2-layer continuity gate, and scene-level SQLite checkpoints/resume.  
> **Prerequisite**: Phase 1 (`Gemma 4 E4B` + custom `target_words` + 2-tier chapter outline) completed and verified.

---

## 1. Goal & Aligned Decisions

| Decision Area | Aligned Choice | Notes / Context |
| :--- | :--- | :--- |
| **Architecture** | Lightweight Python-native Story Harness inside `backend/providers/llm/harness/` | **0 new external dependencies**; built on Python stdlib + Pydantic + SQLite (`aiosqlite` / FTS5). |
| **Pass 0a (`StoryBible` + `WorldRules` + `NarrativeBridge`)** | Pre-outline analysis deriving genre-adaptive rules (`allow_resurrection`, `strict_linear_timeline`, `unreliable_narrator`, `require_plot_threads`), canonical character/alias registry, and an explicit narrative bridge when user premise and requested ending conflict | Ensures the harness supports any genre (realism, mystery, fantasy, time-loop, slice-of-life) and resolves contradictory user prompts coherently before prose generation. |
| **4-Tier Hierarchical Memory** | Fixed **~3,500–4,500 token budget** per scene: Tier 1 immutable `StoryBible` (static KV-cache prefix), Tier 2 current `WorldState` snapshot, Tier 3 rolling summaries + SQLite entity-triggered recall, Tier 4 verbatim ~220-word sliding tail | Prevents "Lost in the Middle" degradation and keeps latency/RAM flat at 10,000–50,000+ words inside `-c 8192`. |
| **Code-Owned State Reducer + Evidence-Backed JSON Delta** | Single compact post-scene pass (`max_tokens=256`, `enable_thinking=False`, capability-aware JSON mode on `llama-server` with graceful text fallback on Ollama); requires verbatim `evidence_quote` for major transitions (`dead`, `item_lost`), resolves entity aliases canonically, and enforces only invariants enabled by `WorldRules` | Eliminates state drift and metaphor misreads (e.g., *"chết lặng"* != `dead`). |
| **2-Layer Post-Scene Continuity Gate** | Deterministic Python checks (0ms) on every scene; targeted LLM critique **only** when Python flags a suspicion or at chapter boundaries (every 5 scenes) | Protects story logic while keeping CPU generation fast. |
| **Versioned SQLite Checkpoints & Rollback** | `story_bibles` and `story_scene_checkpoints` tables (`ON DELETE CASCADE`) storing per-scene `world_state_json` snapshots, enabling safe resume or regeneration from any scene (`resume_from_scene`) | Supports FR-2 session resume and rollback without corrupting later world state. |
| **UI Discipline (NFR-2)** | Keep Step 1 clutter-free: surface `narrative_bridge` (when present) inside the existing collapsible Story Outline preview and add optional scene regeneration/resume without exposing raw JSON state in the main editor | Preserves low-vision-friendly, distraction-free Step 1 UX. |

---

## 2. Functional Requirements

- **FR-1 (Pass 0a `StoryBible`, `WorldRules` & `NarrativeBridge`)**: Before generating the outline, analyze the user prompt to extract a `StoryBible` (`genre_mode`, `world_rules`, `immutable_facts`, `canonical_characters` with `aliases`, `narrative_bridge`). When the prompt's starting premise and desired ending conflict, synthesize a concrete `narrative_bridge` (e.g., time travel, dream/hallucination, reconstruction, alternate reality) and anchor it in the outline.
- **FR-2 (4-Tier `ContextAssembler` with Fixed Token Budget)**: Assemble each scene prompt within ~3,500–4,500 tokens from:
  1. **Tier 1 (`StoryBible`)**: Static KV-cache-friendly prefix (`cache_prompt: true`).
  2. **Tier 2 (`WorldState` Snapshot)**: Current locations, statuses, inventory, `known_facts`, `open_threads`.
  3. **Tier 3 (`Rolling Summary + Entity Recall`)**: Compressed older chapter summaries + last 3–5 scene summaries + SQLite FTS5/entity recall of past scenes mentioning entities present in the upcoming beat.
  4. **Tier 4 (`Verbatim Tail`)**: Last ~220 words of the immediately preceding scene.
- **FR-3 (Single-Pass Post-Scene Summary & Evidence-Backed JSON Delta)**: Run one compact non-streamed pass (`max_tokens=256`, `enable_thinking=False`) after each scene to extract a 1–2 sentence summary and `SceneDelta`. Use capability-aware structured JSON on `llama-server` and graceful JSON/text fallback on `OllamaLLMProvider` (never failing generation if JSON parsing fails).
- **FR-4 (Python `WorldStateReducer` with Canonical Aliasing & `WorldRules` Invariants)**:
  - Resolve character/item names through `canonical_characters` + `aliases` so duplicate IDs are never created.
  - Require a non-empty `evidence_quote` matching the scene text before applying heavy transitions (`dead`, `item_lost`, `betrayal`), using `tentative` flags for ambiguous transitions.
  - Enforce invariants conditionally based on `WorldRules` (e.g., block `dead -> alive` only when `allow_resurrection` is `False`; enforce unique item ownership; preserve `immutable_facts`).
- **FR-5 (2-Layer Continuity Gate & SSE `scene_replace`)**:
  - **Layer 1 (Python, 0ms)**: Check dead-character reappearance (when `allow_resurrection=False`), CJK leakage, repetition loops, and budget compliance.
  - **Layer 2 (Conditional / Chapter-Boundary LLM Critique)**: Run a 3-question JSON check only when Layer 1 flags an anomaly or every 5 scenes. If a scene must be rewritten after partial streaming, emit `scene_replace` SSE so the frontend cleanly replaces that scene's text without duplication.
- **FR-6 (Versioned SQLite Persistence & Cleanup)**: Persist `story_bibles` and `story_scene_checkpoints` (plus FTS5 virtual table or indexed entity tokens) in SQLite with `FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE`.
- **FR-7 (Scene-Level Resume & Rollback)**: Support `resume_from_scene: int | None` on `POST /api/projects/{id}/story/generate` (rolling back `world_state_json` to checkpoint `k - 1`) and expose `GET /api/projects/{id}/story/memory` for diagnostics/inspection.
- **FR-8 (Full Token Accounting & Bilingual SSE Transparency)**: Accumulate `prompt_tokens` and `completion_tokens` from Pass 0a, Delta Extractor, and Continuity Critique into `step_metrics`, and emit localized `analyzing_premise`, `updating_memory`, and `checking_continuity` SSE status events.

---

## 3. Non-Functional Requirements

- **NFR-1 (8K Context & RAM Discipline)**: Keep every assembled prompt inside ~4,500 tokens so `-c 8192` + `q8_0` KV cache remains safe on 16 GB RAM machines.
- **NFR-2 (Zero New Heavy Dependencies)**: Use only Python stdlib, Pydantic, and SQLite (`aiosqlite` + built-in FTS5 if available, with `LIKE`/JSON fallback).
- **NFR-3 (Amortized Latency on CPU)**: Combine summary + delta into 1 short pass (`max_tokens=256`), keep `StoryBible` as a static prefix for `cache_prompt: true`, and skip LLM critique on routine scenes between chapter boundaries.
- **NFR-4 (Graceful Degradation)**: Malformed delta JSON or critique timeout must fall back to a 2-sentence summary + previous snapshot without aborting story generation.
- **NFR-5 (Clutter-Free, Low-Vision-Friendly UI)**: Keep Step 1 clean; surface `narrative_bridge` and optional scene retry controls only inside the existing collapsible Outline panel.
- **NFR-6 (Deterministic Offline Testability)**: Every harness component (`StoryBible`, `WorldStateReducer`, `ContextAssembler`, `ContinuityGate`, SQLite checkpoints) must be unit-testable offline with fake streams.

---

## 4. System Architecture

```mermaid
flowchart TD
    Prompt["User Prompt + target_words + resume_from_scene"] --> Pass0a["Pass 0a: Premise Analyzer\n(StoryBible + WorldRules + NarrativeBridge)"]
    Pass0a --> Planner["Outline / Chapter Planner"]
    Planner --> Assembler["4-Tier ContextAssembler (~3.5k-4.5k tokens)\n1. StoryBible | 2. WorldState | 3. Summary + FTS5 Recall | 4. 220w Tail"]
    Assembler --> Writer["Scene Writer (Gemma 4 E4B / Ollama)\nStream + SentenceStreamGuard"]
    Writer --> Delta["Single-Pass Summary & Delta Extractor\n(max_tokens=256, evidence_quote)"]
    Delta --> Reducer["Python WorldStateReducer\n(Alias Resolution + WorldRules Invariants)"]
    Reducer --> Gate{"2-Layer Continuity Gate\n(0ms Python + Conditional/5-Scene Critique)"}
    Gate -->|"Retry scene"| Writer
    Gate -->|"Commit"| DB["SQLite: story_bibles + story_scene_checkpoints + FTS5"]
    DB -->|"Next scene"| Assembler
```

---

## 5. Key Design Evaluations

| Design Area | Options Considered | Trade-offs | Recommendation |
| :--- | :--- | :--- | :--- |
| **1. State Maintenance** | **A.** Full World State rewrite by LLM each scene<br>**B.** Compact JSON Delta + Python `WorldStateReducer` | **A** drifts and drops old facts after 5–10 scenes on 4B models; **B** keeps Python/SQLite as Source of Truth with deterministic invariants. | **Option B (Delta + Python Reducer)**. |
| **2. Long-Range Recall** | **A.** External Vector DB (`chromadb`/`faiss`)<br>**B.** SQLite entity tags + FTS5 recall | **A** adds heavy dependencies and packaging risk; **B** is zero-dependency, offline, exact for names/items, and built into SQLite. | **Option B (SQLite Entity/FTS5 Recall)**. |
| **3. Critique Frequency** | **A.** LLM critique after every single scene<br>**B.** 0ms Python rules every scene + LLM critique on flag or every 5 scenes | **A** doubles CPU latency; **B** catches hard contradictions immediately while amortizing LLM critique cost. | **Option B (Conditional + 5-Scene Boundary)**. |
| **4. Genre Invariants** | **A.** Hardcoded realism rules (no resurrection, strict linear time)<br>**B.** Dynamic `WorldRules` profile per story | **A** breaks fantasy, horror, and time-loop stories; **B** enforces strict logic only where the genre requires it. | **Option B (`WorldRules` Dynamic Profile)**. |

---

## 6. UX Flow & Progress Transparency

1. **Bilingual SSE Stages**:
   - `analyzing_premise` (`Analyzing story premise & rules...` / `Đang phân tích bối cảnh & luật truyện...`)
   - `planning_outline` / `planning_chapter`
   - `writing_scene`
   - `updating_memory` (`Updating story memory...` / `Đang cập nhật trí nhớ truyện...`)
   - `checking_continuity` (only when triggered)
   - `scene_replace` (if a retry occurs after partial flush, cleanly replacing that scene's text in the editor)
2. **Collapsible Outline Panel Enhancements**:
   - Displays a compact **Narrative Bridge** badge/note at the top of the outline when Pass 0a resolves a conflicting premise & ending.
   - Optionally lets the user trigger **"Regenerate from Scene k"** (if checkpoints exist) without cluttering the main editor.

---

## 7. Data & Persistence Model

### SQLite Tables (`backend/db/database.py`)
```sql
CREATE TABLE IF NOT EXISTS story_bibles (
    project_id TEXT PRIMARY KEY,
    genre_mode TEXT NOT NULL DEFAULT 'general',
    world_rules_json TEXT NOT NULL DEFAULT '{}',
    bible_json TEXT NOT NULL DEFAULT '{}',
    narrative_bridge TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS story_scene_checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    scene_index INTEGER NOT NULL,
    beat_summary TEXT NOT NULL DEFAULT '',
    scene_text TEXT NOT NULL DEFAULT '',
    scene_summary TEXT NOT NULL DEFAULT '',
    entities_json TEXT NOT NULL DEFAULT '[]',
    world_state_json TEXT NOT NULL DEFAULT '{}',
    word_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, scene_index),
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
```
Plus an FTS5 virtual table (`story_scene_fts`) or indexed entity lookup helper in `memory.py` with automatic fallback if FTS5 is unavailable in a given SQLite build.

### Core Pydantic Models (`backend/providers/llm/harness/models.py`)
- `WorldRules`: `genre_mode`, `allow_resurrection`, `strict_linear_timeline`, `unreliable_narrator`, `require_plot_threads`.
- `CharacterState`: `id`, `name`, `aliases`, `status` (`alive | injured | dead | unknown`), `location`, `inventory`, `known_facts`.
- `StoryBible`: `premise`, `tone`, `world_rules`, `immutable_facts`, `canonical_characters`, `narrative_bridge`.
- `WorldState`: `time_marker`, `current_location`, `characters`, `unique_items`, `open_threads`, `resolved_threads`.
- `SceneDelta`: `scene_summary`, `time_advance`, `location`, `entities_present`, `character_updates`, `new_knowledge`, `new_threads`, `resolved_threads`, `evidence_quotes`.

---

## 8. Proposed Directory Structure

| File | Action | Purpose |
| :--- | :--- | :--- |
| `backend/providers/llm/harness/__init__.py` | **Create** | Package exports for Story Harness components. |
| `backend/providers/llm/harness/models.py` | **Create** | Pydantic schemas (`WorldRules`, `StoryBible`, `WorldState`, `SceneDelta`, `ContinuityResult`). |
| `backend/providers/llm/harness/prompts.py` | **Create** | Pass 0a premise/bridge prompt, single-pass delta extractor prompt, and 3-question continuity critique prompt. |
| `backend/providers/llm/harness/reducer.py` | **Create** | `WorldStateReducer` with alias resolution, `evidence_quote` verification, and `WorldRules`-aware invariants. |
| `backend/providers/llm/harness/memory.py` | **Create** | 4-tier `ContextAssembler` + SQLite entity/FTS5 recall + checkpoint save/rollback helpers. |
| `backend/providers/llm/harness/continuity.py` | **Create** | 2-layer `ContinuityGate` (0ms Python checks + conditional/5-scene LLM critique). |
| `backend/db/database.py` & `backend/db/repositories.py` | **Modify** | Add `story_bibles`, `story_scene_checkpoints`, and checkpoint CRUD/rollback methods. |
| `backend/schemas.py` & `backend/routers/story.py` | **Modify** | Add `resume_from_scene` to `StoryGenerateRequest`, `GET /api/projects/{id}/story/memory`, and `scene_replace` SSE handling. |
| `backend/providers/llm/base.py`, `llama_server.py`, `ollama.py`, `auto.py` | **Modify** | Integrate Story Harness into `stream_outline_guided_story()` with capability-aware JSON mode and resume support. |
| `frontend/src/types.ts`, `client.ts`, `StoryStep.tsx`, `en.json`, `vi.json` | **Modify** | Handle `scene_replace` SSE, render `narrative_bridge` in collapsible Outline, and support `resume_from_scene` action. |
| `tests/test_story_harness.py` | **Create** | Offline unit & API tests for reducer invariants, metaphor rejection, genre `WorldRules`, conflicting premise bridge, entity recall, rollback/resume, and JSON fallback. |

---

## 9. Phased Roadmap & Estimated Effort

| Sub-Phase | Scope | Est. Effort |
| :--- | :--- | :--- |
| **2A — Harness Models, Reducer & SQLite Memory** | `harness/models.py`, `harness/reducer.py`, `harness/memory.py`, `database.py`, `repositories.py` | ~1 day |
| **2B — Prompts, Continuity Gate & Orchestration** | `harness/prompts.py`, `harness/continuity.py`, `base.py`, `llama_server.py`, `ollama.py`, `auto.py` | ~1 day |
| **2C — Router, Frontend, Tests & Verification** | `schemas.py`, `story.py`, frontend SSE `scene_replace` + outline bridge/resume, `tests/test_story_harness.py`, live probe, `walkthrough.md`, Windows build | ~1 day |

---

## 10. Verification Plan

1. **Automated Tests (outside sandbox on Windows)**:
   - `.venv\Scripts\python.exe -m pytest tests/test_story_harness.py tests/test_story_quality.py tests/test_managed_llm.py tests/test_phase3_story.py -q`
   - Full `pytest` suite check.
   - `npx tsc --noEmit` and `npm run build` in `frontend/`.
2. **Live Local Server & Desktop Verification**:
   - Boot `uvicorn backend.main:app --host 127.0.0.1 --port 8765`, probe `/api/health`, `/api/story/status`, `/api/projects/{id}/story/memory`, and `/`.
   - Update `docs/walkthrough.md` and `docs/screenshots/` if UI changed.
   - Rebuild `dist/LoopTalr/LoopTalr.exe` and verify `--smoke-test` exits with `0`.
3. **Manual E2E Quality Checks**:
   - 10,000-word mystery story (verify consistent clues, character locations, and zero state drift).
   - Fantasy/supernatural story with resurrection (`allow_resurrection=true` succeeds).
   - Contradictory premise + ending prompt (verify Pass 0a generates a coherent `narrative_bridge` and reaches the requested ending).

---

## 11. Review Comments

> **Approved Decisions**:
> 1. **Per-Beat Retry UI**: Include a compact **"Retry from here"** button next to each completed beat in the collapsible Story Outline panel when SQLite checkpoints exist.
> 2. **Adaptive LLM Continuity Critique**: Run 0ms deterministic Python checks after every scene; run the 3-question LLM Continuity Critique whenever Python flags an anomaly, OR on every scene `>= 2` when `total_beats < 10`, OR every 5 scenes (`scene_index % 5 == 0`) plus the final scene when `total_beats >= 10`.
