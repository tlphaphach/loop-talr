# On-Demand Managed Local LLM Runtime Plan

## 1. Goal & Aligned Decisions

| Decision Area | Choice & Rationale |
| :--- | :--- |
| **Problem Statement** | Packaged Windows/macOS users hit `OLLAMA_UNAVAILABLE` (*"Local Ollama server is not running"*) when using **Generate with AI (Offline)** because Ollama is not pre-installed, while the top-right badge displays `Offline Ready · RAM OK`. |
| **Chosen Architecture** | **Option 3 — Auto-Routed Hybrid `LLMProvider` (`AutoLLMProvider`)**: Uses existing `OllamaLLMProvider` if Ollama is already running on `127.0.0.1:11434`, and otherwise falls back to a new **`ManagedLlamaServerProvider`** that downloads official `llama-server` + `Qwen2.5-3B-Instruct-Q4_K_M.gguf` on demand on the first AI generation. |
| **Runtime Binary** | Pinned official release of `ggml-org/llama.cpp` (`llama-server`, ~25–45 MB). Windows: `bin-win-vulkan-x64.zip` with automatic fallback to `bin-win-cpu-x64.zip`; macOS: `bin-macos-arm64.tar.gz` (Metal) or `bin-macos-x64.tar.gz`; Linux: `bin-ubuntu-x64.tar.gz`. |
| **Default Model** | `Qwen/Qwen2.5-3B-Instruct-GGUF` (`qwen2.5-3b-instruct-q4_k_m.gguf`, ~1.93 GB), stored under `<data_dir>/models/llm/`. |
| **Installer Impact** | **+0 MB** added to `.msi`, `.zip`, or `.dmg` installers (neither the runtime binary nor the GGUF model is bundled). |
| **RAM & Lifecycle** | Managed subprocess bound to `127.0.0.1:<free_port>`, launched with `CREATE_NO_WINDOW` on Windows, stopped automatically before Step 2 TTS loads a model (Single-Model RAM Manager), after an idle timeout (default 5 min), and on FastAPI `lifespan` shutdown. |
| **Included Bonus Fixes** | Accurate Health Pill LLM status (`Ollama Ready`, `Built-in AI Ready`, or `AI Downloads on First Use`) and a Windows `--windowed` logging fix so Diagnostic IDs always persist to `looptalr.log`. |

---

## 2. Functional Requirements

- **FR-1 (Hybrid Auto-Routing)**: `AutoLLMProvider` checks whether local Ollama (`http://127.0.0.1:11434`) is reachable; if yes, it delegates to `OllamaLLMProvider`; otherwise it delegates to `ManagedLlamaServerProvider`. An optional environment override `LOOPTALR_LLM_BACKEND=auto|ollama|managed` allows forcing a specific backend.
- **FR-2 (On-Demand Runtime Binary Download)**: Downloads the pinned `llama.cpp` release archive for the current OS and CPU/GPU architecture into `<data_dir>/bin/llama-server/`, verifies archive integrity / SHA-256 checksum, and extracts `llama-server(.exe)` along with required shared DLLs/dylibs atomically.
- **FR-3 (On-Demand Resumable GGUF Model Download)**: Downloads `qwen2.5-3b-instruct-q4_k_m.gguf` (~1.93 GB) into `<data_dir>/models/llm/` using a `.part` temporary file with HTTP `Range` resume support and atomic rename on completion, emitting SSE `stage` and `progress` updates via existing `LLMChunk`.
- **FR-4 (Managed Subprocess Lifecycle & GPU Fallback)**: Spawns `llama-server -m <gguf> --host 127.0.0.1 --port <free_port> -c 8192 -ngl auto` (with `CREATE_NO_WINDOW` on Windows) and polls `/health` until ready. If the Vulkan binary fails to start (missing driver or crash), automatically falls back to `win-cpu-x64`. Terminates the subprocess cleanly on FastAPI `lifespan` shutdown, after idle timeout (default 5 min), and before Step 2 TTS loads a model.
- **FR-5 (OpenAI-Compatible Streaming Generation)**: Streams tokens from `POST /v1/chat/completions` (`stream: true`, `stream_options: {"include_usage": true}`), preserving the Vietnamese storytelling system prompt, 5,000-word cap, and `prompt_tokens`/`completion_tokens` metrics.
- **FR-6 (Accurate Health & Story Status Reporting)**: Extend `/api/health` and `/api/story/status` (backward-compatible) with `llm_backend` (`ollama` | `managed`), `llm_runtime_ready`, `llm_model_ready`, and `llm_on_demand_supported: true`; update `HealthPill.tsx` and VI/EN i18n strings to reflect actual AI readiness.
- **FR-7 (Pre-Flight Disk & Offline Guardrails)**: Before first-time downloads, verify `>= 2.5 GB` free disk space (`RESOURCE_LOW` if insufficient). If the machine is offline during first-time download, return a clear bilingual `LLM_DOWNLOAD_FAILED` error explaining that internet access is needed once for initial setup, or suggest switching to Paste Story mode.
- **FR-8 (Windows Desktop File Logging Fix)**: Ensure `backend/logging_config.py` safely skips `StreamHandler` when `sys.stderr is None` (PyInstaller `--windowed`) and flushes `looptalr.log` reliably, and ensure `packaging/desktop_app.py` does not override `looptalr` loggers via uvicorn's default `log_config`.

---

## 3. Non-Functional Requirements

- **NFR-1 (Zero Installer Bloat)**: `+0 MB` added to Windows `.msi`/`.zip` and macOS `.dmg` packages.
- **NFR-2 (Process Isolation)**: `llama-server` runs as an isolated child process; a native C++ crash or OOM inside `llama-server` cannot crash FastAPI or the desktop WebView window.
- **NFR-3 (Single-Model RAM Discipline)**: The LLM subprocess is stopped before Step 2 TTS synthesis loads a voice model, and auto-stops after 5 minutes of inactivity.
- **NFR-4 (Zero-Terminal Windows UX)**: Subprocess launch uses `CREATE_NO_WINDOW` on Windows so no console window flashes or stays open.
- **NFR-5 (Atomic & Resumable Downloads)**: Downloads write to `.part` files and atomically `os.replace` into place on completion, supporting safe recovery after cancellation or network drop.
- **NFR-6 (True Offline Operation After First Run)**: Zero outbound network requests once the runtime binary and GGUF model are cached locally.

---

## 4. System Architecture

```mermaid
flowchart TD
    UI["Step 1: StoryStep UI"] -->|"POST /api/projects/{id}/story/generate (SSE)"| Router["story.py Router"]
    Router --> Auto["AutoLLMProvider"]
    Auto -->|"Ollama reachable on 127.0.0.1:11434?"| Check{"Ollama Running?"}
    Check -->|"Yes"| Ollama["OllamaLLMProvider"]
    Check -->|"No (or backend=managed)"| Managed["ManagedLlamaServerProvider"]

    Managed --> RuntimeDL["RuntimeDownloader\n(llama.cpp release -> bin/llama-server/)"]
    Managed --> ModelDL["ModelDownloader\n(Resumable .part -> models/llm/*.gguf)"]
    Managed --> ProcMgr["SubprocessManager\n(127.0.0.1:free_port, CREATE_NO_WINDOW)"]

    ProcMgr -->|"Windows GPU"| Vulkan["llama-server (win-vulkan-x64)"]
    Vulkan -->|"Driver/startup failure"| CPU["Fallback: win-cpu-x64"]
    ProcMgr -->|"macOS"| Metal["llama-server (macos-arm64 Metal / x64)"]
    ProcMgr -->|"POST /v1/chat/completions (SSE)"| Stream["Token & Usage Stream"]

    TTS["Step 2: TTSManager / narrator.py"] -->|"Unload LLM before TTS"| ProcMgr
    AppExit["FastAPI lifespan shutdown / 5m idle"] -->|"Terminate subprocess"| ProcMgr
```

### OS & Lifecycle Notes
- **Windows**: `llama-server.exe` is launched with `creationflags=subprocess.CREATE_NO_WINDOW` and bound strictly to `127.0.0.1` on an ephemeral free port. Vulkan is attempted first (`-ngl auto`); if process startup or `/health` fails, `ManagedLlamaServerProvider` downloads/switches to `win-cpu-x64` automatically.
- **macOS**: `bin-macos-arm64.tar.gz` leverages Metal (`-ngl auto`) out of the box; Intel Macs use `bin-macos-x64.tar.gz`.
- **RAM & Shutdown Hooks**: `TTSManager` / `narrator.py` invokes `llm_provider.unload()` before loading Piper/VieNeu/Valtec models, and FastAPI `lifespan` shutdown terminates any active `llama-server` process cleanly.

---

## 5. Key Design Evaluations

### Runtime Choice

| Option | Download Size | Installer Impact | GPU Acceleration | Packaging Complexity | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`llama-server` (`ggml-org/llama.cpp`)** | ~25–45 MB | +0 MB | Vulkan / Metal / CPU | Low (official zip/tar) | **Recommended** |
| **Portable `ollama` archive** | ~1.2–1.7 GB | +0 MB | CUDA / ROCm / Metal | Medium (large download, tray/daemon) | Too heavy for first-run UX |
| **Embedded `llama-cpp-python`** | ~30–500 MB wheel | +30–500 MB | Hard to ship CUDA/Vulkan | High (PyInstaller native wheel issues) | High crash & CI risk |

### Windows GPU Strategy

| Strategy | Download Size | Compatibility | Speed | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| **`win-vulkan-x64` + `win-cpu-x64` fallback** | ~35–45 MB | Works on NVIDIA, AMD, Intel iGPUs + CPU fallback | Fast (GPU) / Reliable (CPU) | **Recommended** |
| **CPU-only (`win-cpu-x64`)** | ~25 MB | 100% | Slower on 2,500–4,500 word stories | Good fallback only |
| **CUDA (`win-cuda`)** | ~500+ MB | NVIDIA only | Fastest | Too large for on-demand UX |

### Routing Strategy

| Strategy | Behavior | Verdict |
| :--- | :--- | :--- |
| **Auto-route (Ollama-first, Managed fallback)** | Power users with Ollama keep their existing models; new users get zero-setup built-in AI | **Recommended** |
| **Managed-only** | Ignores existing Ollama installations | Unnecessary regression for existing Ollama users |

---

## 6. UX Flow & Progress Transparency

1. **First AI Generation (No Ollama Installed)**:
   - User clicks **Generate with AI (Offline)** in Step 1 (`StoryStep`).
   - Backend emits structured SSE `status` events consumed by the existing progress bar:
     - `downloading_runtime` (`0% → 15%`): *"Downloading local AI engine..."* / *"Đang tải bộ chạy AI cục bộ..."*
     - `downloading_model` (`15% → 90%`): *"Downloading Vietnamese story model (X / 1.93 GB)..."* / *"Đang tải mô hình viết truyện (X / 1,93 GB)..."*
     - `starting_runtime` (`90% → 95%`): *"Starting local AI engine..."* / *"Đang khởi động bộ chạy AI..."*
     - `generating` (`95% → 100%`): *"Generating Vietnamese story..."* / *"Đang tạo truyện tiếng Việt..."* (followed by live token streaming into the Story Editor).
2. **Subsequent Runs (Online or Completely Offline)**:
   - Runtime and GGUF model are already cached; skips directly to `starting_runtime` (if not warm) → `generating`.
3. **Offline First-Run Fallback**:
   - If the user is offline before the initial download completes, `LLM_DOWNLOAD_FAILED` displays a clear bilingual banner suggesting either connecting once for initial setup or switching to **Paste Pre-written Story**.
4. **Health Pill States**:
   - `Ollama Ready` (when local Ollama + model are ready)
   - `Built-in AI Ready` (when `llama-server` + GGUF model are cached locally)
   - `AI Downloads on First Use` (when neither is cached yet — informational, not an error)

---

## 7. Data & Persistence Model

### Local Storage Layout (`<data_dir>`)
```text
<data_dir>/
├── bin/
│   └── llama-server/
│       ├── manifest.json          # Installed release tag, variant (vulkan/cpu/metal), sha256
│       └── llama-server(.exe)     # Extracted binary + required shared libraries
├── models/
│   └── llm/
│       ├── qwen2.5-3b-instruct-q4_k_m.gguf
│       └── qwen2.5-3b-instruct-q4_k_m.gguf.part   # Temporary resumable download
└── logs/
    └── looptalr.log               # Now reliably written in Windows --windowed builds
```

### Configuration Additions (`backend/config.py`)
- `llm_backend: str = "auto"` (`LOOPTALR_LLM_BACKEND`: `auto` | `ollama` | `managed`)
- `llama_cpp_release: str` (pinned `ggml-org/llama.cpp` release tag)
- `llama_model_filename: str = "qwen2.5-3b-instruct-q4_k_m.gguf"`
- `llama_model_url: str` (official Hugging Face GGUF URL)
- `llama_idle_timeout_sec: int = 300`

### Backward-Compatible API Additions (`/api/health` & `/api/story/status`)
Existing `ollama_*` fields remain intact, alongside:
- `llm_backend`: `"ollama" | "managed"`
- `llm_runtime_ready`: `bool`
- `llm_model_ready`: `bool`
- `llm_on_demand_supported`: `true`

---

## 8. Proposed Directory Structure

### New Files
- `backend/providers/llm/downloads.py` — Resumable `.part` HTTP `Range` downloader, archive extraction, and SHA-256/integrity verification.
- `backend/providers/llm/llama_server.py` — `ManagedLlamaServerProvider` (subprocess lifecycle, Vulkan → CPU fallback, `/health` polling, `/v1/chat/completions` streaming, idle & explicit unload).
- `backend/providers/llm/auto.py` — `AutoLLMProvider` (Ollama-first detection + Managed fallback + `unload()` delegation).
- `tests/test_managed_llm.py` — Unit & integration tests for download resume, Vulkan-to-CPU fallback, subprocess lifecycle, and auto-routing.

### Modified Files
- `backend/config.py` — Add `LOOPTALR_LLM_BACKEND`, pinned `llama.cpp` release, GGUF URL/filename, and idle timeout settings.
- `backend/main.py` — Wire `AutoLLMProvider` in `lifespan` and call `llm_provider.unload()` on shutdown.
- `backend/core/health.py` — Report `llm_backend`, `llm_runtime_ready`, `llm_model_ready`, and `llm_on_demand_supported`.
- `backend/routers/story.py` — Expose new LLM readiness fields in `/api/story/status`.
- `backend/routers/narrator.py` — Unload managed LLM subprocess before loading Step 2 TTS models.
- `backend/logging_config.py` — Handle `sys.stderr is None` safely in `--windowed` mode and flush `looptalr.log`.
- `packaging/desktop_app.py` — Prevent uvicorn's default `log_config` from overriding `looptalr` loggers.
- `frontend/src/types.ts` — Add optional `llm_*` fields to `HealthStatus` and `StoryStatus`.
- `frontend/src/components/HealthPill.tsx` — Render `Ollama Ready`, `Built-in AI Ready`, or `AI Downloads on First Use`.
- `frontend/src/i18n/en.json` & `frontend/src/i18n/vi.json` — Add bilingual labels for new Health Pill & download states.

---

## 9. Phased Roadmap & Estimated Effort

| Phase | Scope | Estimated Effort |
| :--- | :--- | :--- |
| **Phase 1: Resumable Downloader & Managed `llama-server` Provider** | Implement `downloads.py` and `llama_server.py` with `.part` resume, archive extraction, `CREATE_NO_WINDOW`, Vulkan → CPU fallback, and `/v1/chat/completions` SSE streaming. | **~2 hrs** |
| **Phase 2: `AutoLLMProvider`, Lifecycle/RAM Hooks & Logging Fix** | Implement `auto.py`, wire `AutoLLMProvider` in `main.py`, unload LLM before TTS in `narrator.py`, and fix `--windowed` file logging in `logging_config.py` & `desktop_app.py`. | **~1 hr** |
| **Phase 3: Health Pill, Story Status & Bilingual UI** | Extend `/api/health` and `/api/story/status`, update `HealthPill.tsx`, `types.ts`, and VI/EN i18n strings. | **~1 hr** |
| **Phase 4: Automated Tests, Live Run-Test & Walkthrough Update** | Add `tests/test_managed_llm.py`, run `pytest`, `tsc --noEmit`, `vite build`, live Windows verification, capture updated screenshots, and update `docs/walkthrough.md`. | **~1 hr** |
| **Total** | | **~5 hrs** |

---

## 10. Verification Plan

### Automated Checks
- `pytest -v` (including `tests/test_managed_llm.py` covering mocked HTTP `Range` resume, Vulkan-to-CPU fallback, subprocess start/health/unload lifecycle, and `AutoLLMProvider` routing).
- `cd frontend && npx tsc --noEmit && npm run build`.

### Manual & Live Verification (Windows)
- Boot the app cleanly without Ollama running and verify the Health Pill displays **AI Downloads on First Use** (not an error).
- Click **Generate with AI (Offline)** and verify `downloading_runtime` → `downloading_model` → `starting_runtime` → `generating` progress stages stream smoothly and produce a Vietnamese story.
- Disconnect internet (or simulate offline) and run a second generation to verify 100% offline cached execution.
- Proceed to Step 2 (**Narrator**) and verify the managed `llama-server` process is terminated before TTS loads.
- Verify `looptalr.log` under `%LOCALAPPDATA%\LoopTalr\logs\` records structured JSON logs and Diagnostic IDs.
- Update `docs/walkthrough.md` and `docs/screenshots/` per workspace verification rules.

---

## 11. Review Comments

<!-- Add any inline comments, questions, or requested adjustments below before approving implementation. -->
