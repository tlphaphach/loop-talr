# Step 2 Narrator: VieNeu-TTS Default, On-Demand Model Download/Replace & Crash Fix

## 1. Goal & Aligned Decisions

Resolve all four issues reported during **Step 2 (Narrator)** on both **Windows** and **macOS**:

| Decision Area | Choice & Rationale |
| :--- | :--- |
| **Default TTS Engine** | Switch the default TTS engine from `piper` to **VieNeu-TTS v3 Turbo (ONNX/CPU, 48 kHz)** using the official torch-free `vieneu` PyPI package (`onnxruntime`, zero PyTorch required), working identically on Windows x64 and macOS (Apple Silicon & Intel). Default voice: `Hải Đăng`, with all 25 built-in Vietnamese preset voices from `voices_v3_turbo.json`. |
| **On-Demand Download & Replace** | Bundle the lightweight `vieneu` and `piper-tts` Python runtimes in the desktop installer, while downloading and caching model weights on-demand into `<data_dir>/models/tts/<engine>/` (`~566 MB` for VieNeu v3 Turbo `fp32` ONNX + MOSS Audio Tokenizer ONNX; `~63 MB` per Piper voice). Never ask the user to run CLI install commands (`python scripts/setup_tts.py` or `pip install`). Provide an in-app **Download / Replace Model** flow with live SSE progress and automatic on-demand download when clicking **Hear Sample** or **Confirm & Generate Narration**. |
| **Valtec-TTS & Vbee TTS** | Mark `valtec` as `coming_soon` alongside `vbee` (since `valtec-tts` / `v-tts` has no torch-free PyPI wheel), ensuring no engine in Step 2 ever prompts the user to run a terminal command. |
| **Crash Root Cause & Fix** | Diagnosed from `C:\Users\Tuan Linh\AppData\Local\LoopTalr\logs\looptalr.log` and `_internal\piper_tts\`: `packaging/looptalr.spec` only bundled `espeakbridge.pyd` and omitted `piper_tts/espeak-ng-data/`. Calling `PiperVoice.load()` caused native `libespeak-ng` to immediately abort `LoopTalr.exe` with no Python traceback during both **Hear Sample** and **Narration Generation**. Fix by collecting all TTS package data files (`piper_tts`, `vieneu`, `vieneu_utils`, `sea_g2p`) in `packaging/looptalr.spec`, adding pre-load guards in `PiperTTSProvider` so a missing data directory raises a structured `AppError` instead of aborting, enforcing `PCM_16` WAV output for VieNeu, and adding bundle integrity checks to `packaging/desktop_app.py --smoke-test`. |

---

## 2. Functional Requirements

- **FR-1 (VieNeu Default Engine & Voices)**: List `vieneu` first in `GET /api/tts/engines` and select `vieneu` (default voice `Hải Đăng`) in `NarratorStep.tsx` whenever no project-level or session `default_tts_config` override exists. Expose all 25 built-in Vietnamese preset voices from VieNeu-TTS v3 Turbo.
- **FR-2 (Zero CLI Install Prompts)**: Remove the `"installable"` CLI guidance box (`python scripts/setup_tts.py`, `pip install ...`) from `NarratorStep.tsx` and eliminate CLI install instructions from Step 2 `AppError` suggestions.
- **FR-3 (On-Demand Download & Replace Endpoint)**: Add `POST /api/tts/engines/{engine_id}/download` accepting `{ voice?: string, force_replace?: boolean }`, returning a `202` `JobResponse` that streams live SSE progress (`downloaded_mb`, `total_mb`, `%`, current filename) using resumable `.part` downloads and atomic file replacement.
- **FR-4 (Automatic First-Run Download)**: Clicking **Hear Sample** or **Confirm & Generate Narration** when the selected engine/voice model is not cached automatically triggers the on-demand download job with a live progress bar in `NarratorStep.tsx`, then immediately proceeds to sample or full narration synthesis.
- **FR-5 (In-App Replace / Re-download Model)**: When a model is already cached, expose a **Replace / Re-download Model** action in `NarratorStep.tsx` that unloads any active TTS model from RAM, removes cached files under `<data_dir>/models/tts/<engine>/` (or the selected Piper voice files), and downloads a fresh copy on-demand.
- **FR-6 (Packaged Crash Fixes, Speed Parity & UI Polish)**: Bundle `piper_tts/espeak-ng-data`, `vieneu/assets`, `vieneu_utils`, and `sea_g2p` data in PyInstaller; guard `PiperVoice.load()` against missing `espeak-ng-data`; support `0.5x–2.0x` reading speed on VieNeu via FFmpeg `atempo`; write `PCM_16` WAV files for VieNeu; pass `CREATE_NO_WINDOW` on Windows subprocesses in `chunker.py`; and replace the native `<select>` arrow on the Step 2 Voice selector with a crisp custom `ChevronDown` icon (`appearance-none` + proper right padding).

---

## 3. Non-Functional Requirements

- **NFR-1 (Cross-Platform Parity)**: Full CPU-only ONNX Runtime execution on both Windows x64 and macOS (`arm64` / `x86_64`), with zero PyTorch dependency.
- **NFR-2 (Single-Model RAM Discipline)**: Unload the local LLM before any TTS synthesis/download, and unload any previously loaded TTS provider before loading or replacing another TTS model.
- **NFR-3 (Zero Unhandled Native Crashes)**: Missing runtime assets or network/disk errors must surface as structured `AppError` responses with a `trace_id`, never terminating the desktop process.
- **NFR-4 (Lean Installer Size)**: Exclude `gradio` and heavy optional extras from the PyInstaller bundle; keep all TTS model weights out of the installer and download them on-demand.
- **NFR-5 (Resumable, Symlink-Free Storage)**: Download model artifacts directly as plain files under `<data_dir>/models/tts/` with HTTP `Range` resume and `.part` -> `os.replace` atomicity, avoiding Hugging Face Windows symlink permission issues.

---

## 4. System Architecture

```mermaid
flowchart TD
    UI["NarratorStep.tsx (Step 2)"] -->|GET /api/tts/engines| API["narrator.py Router"]
    UI -->|POST /api/tts/engines/{id}/download| API
    UI -->|POST /narrator/sample & /narrator/generate| API

    API -->|SSE Job Events| UI
    API --> TM["TTSManager (Single-Model RAM Lock)"]

    TM -->|Unload LLM| LLM["AutoLLMProvider"]
    TM --> VN["VieNeuTTSProvider (v3 Turbo ONNX + MOSS Codec + FFmpeg atempo)"]
    TM --> PP["PiperTTSProvider (ONNX + espeak-ng-data guard)"]

    VN -->|Resumable HTTP Download / Replace| Store["<data_dir>/models/tts/vieneu/"]
    PP -->|Resumable HTTP Download / Replace| StoreP["<data_dir>/models/tts/piper/"]
```

### OS & Packaging Notes
- **Windows**: Direct HTTP downloads into `<data_dir>/models/tts/` avoid Hugging Face Hub symlink permission errors; FFmpeg concat/atempo subprocesses use `CREATE_NO_WINDOW` to prevent console flashes; `piper_tts/espeak-ng-data` is collected explicitly into `_internal/piper_tts/`.
- **macOS**: All bundled package data resolves via `sys._MEIPASS` when frozen; `sea-g2p` and `kaldi-native-fbank` provide native `arm64` and `x86_64` wheels for Python 3.12.

---

## 5. Key Design Evaluations

| Topic | Options Considered | Trade-offs | Recommendation |
| :--- | :--- | :--- | :--- |
| **VieNeu ONNX Precision** | `fp32` (`~566 MB`) vs `int8` (`~256 MB`) | `int8` is smaller/faster per frame but requires CPU VNNI support and can distort audio on older CPUs. `fp32` gives maximum fidelity on all Windows & macOS CPUs. | **`fp32` default** (`onnx_update` + MOSS codec). |
| **Model Download Mechanism** | Direct resumable HTTP download to `<data_dir>/models/tts/vieneu/` vs default `huggingface_hub` cache | `hf_hub_download` uses symlinks/snapshots that fail or duplicate on Windows and hide byte-level progress. Direct HTTP `.part` downloads give exact SSE byte progress, clean `Replace` deletion, and offline portability. | **Direct resumable HTTP download** into `<data_dir>/models/tts/`. |
| **VieNeu Speed Control (`0.5x–2.0x`)** | FFmpeg `atempo` filter vs `librosa` time-stretch | `librosa` is heavier and slower in pure Python; FFmpeg is already bundled in LoopTalr and processes short WAV chunks in milliseconds with clean pitch preservation. | **FFmpeg `atempo`** chained as needed for `0.5x–2.0x`. |

---

## 6. UX Flow & Progress Transparency

1. **Engine Cards**: Display `VieNeu-TTS` first (pre-selected by default), followed by `Piper TTS`, then `Valtec-TTS` and `Vbee TTS` (`Coming Soon`).
   - Status badges: `Ready · Offline` when weights are cached; `Downloads on First Use` when weights are not yet downloaded; `Coming Soon` for `valtec` and `vbee`.
2. **First-Run Sample or Narration**: User clicks **Hear Sample** or **Confirm & Generate Narration** -> if weights are missing, a live progress card displays `"Downloading VieNeu-TTS model... X MB / Y MB (Z%)"` -> once cached, synthesis starts immediately without another click.
3. **Cached Offline Usage**: Subsequent runs load directly from `<data_dir>/models/tts/` with zero network calls.
4. **Replace / Re-download Model**: When the selected engine's model is cached, a **Replace / Re-download Model** button appears in the Voice & Properties card, allowing users to refresh or repair local weights in-app with live SSE progress.

---

## 7. Data & Persistence Model

### Local Model Cache Layout (`<data_dir>/models/tts/`)
- `vieneu/onnx_update/`: `config.json`, `tokenizer.json`, `vieneu_acoustic_cached.onnx`, `vieneu_backbone_shared.data`, `vieneu_decode_step.onnx`, `vieneu_prefill.onnx`, `vieneu_v3_heads.npz`
- `vieneu/codec/`: `codec_browser_onnx_meta.json`, `moss_audio_tokenizer_decode_full.onnx`, `moss_audio_tokenizer_decode_shared.data`, `moss_audio_tokenizer_decode_step.onnx`, `moss_audio_tokenizer_encode.data`, `moss_audio_tokenizer_encode.onnx`
- `vieneu/manifest.json`: download metadata, precision, and completion timestamp
- `piper/<voice>.onnx` and `piper/<voice>.onnx.json`

### Extended `TTSEngineInfo` Fields
- `status`: `"ready" | "coming_soon"`
- `model_cached: bool`
- `model_size_mb: float`
- `supports_on_demand_download: bool`

---

## 8. Proposed Directory Structure

Files to modify or create:
- `pyproject.toml` (add `vieneu>=3.8.7` to core dependencies)
- `packaging/looptalr.spec` (collect data/binaries for `piper_tts`, `vieneu`, `vieneu_utils`, `sea_g2p`; exclude `gradio`)
- `packaging/desktop_app.py` (extend `--smoke-test` with bundle asset checks)
- `backend/providers/tts/base.py` (extend `TTSEngineInfo`)
- `backend/providers/tts/vieneu.py` (ONNX v3 Turbo provider, direct resumable download/replace, 25 voices, `PCM_16` WAV, FFmpeg `atempo`)
- `backend/providers/tts/piper.py` (pre-load `espeak-ng-data` guard, resumable download/replace, cache status)
- `backend/providers/tts/valtec.py` (set status to `coming_soon`, remove CLI hints)
- `backend/providers/tts/manager.py` (order `vieneu` first, expose `ensure_model` / `replace_model`)
- `backend/providers/tts/chunker.py` (`CREATE_NO_WINDOW` on Windows subprocesses)
- `backend/routers/narrator.py` (add `POST /api/tts/engines/{engine_id}/download` SSE job endpoint)
- `backend/schemas.py` (add `TTSDownloadRequest`)
- `frontend/src/types.ts`, `frontend/src/api/client.ts`
- `frontend/src/pages/NarratorStep.tsx` (default `vieneu`, remove CLI install box, auto-download on sample/generate, Replace Model UI)
- `frontend/src/i18n/en.json`, `frontend/src/i18n/vi.json`
- `tests/test_phase4_narrator.py`, `tests/test_vieneu_tts.py`
- `docs/walkthrough.md`

---

## 9. Phased Roadmap & Estimated Effort

- **Phase 1 — Packaging & Crash Fix (~1h)**: Update `packaging/looptalr.spec` data collection, add `PiperTTSProvider` `espeak-ng-data` pre-load guard, add `CREATE_NO_WINDOW` in `chunker.py`, and expand `--smoke-test`.
- **Phase 2 — VieNeu Default & On-Demand Download/Replace (~2.5h)**: Add `vieneu` dependency, implement `VieNeuTTSProvider` (ONNX v3 Turbo, resumable download/replace, 25 voices, `PCM_16`, `atempo`), mark `valtec` `coming_soon`, and add `POST /api/tts/engines/{engine_id}/download`.
- **Phase 3 — Frontend Step 2 UX (~1.5h)**: Switch default to `vieneu`, remove CLI install guidance, wire automatic on-demand download before Hear Sample / Narration, and add Replace / Re-download Model control with EN/VI copy.
- **Phase 4 — Verification & Walkthrough (~1h)**: Add unit/integration tests, run `pytest`, `tsc`, `vite build`, `--smoke-test`, live local synthesis checks, and update `docs/walkthrough.md`.

---

## 10. Verification Plan

### Automated Checks
- `.venv\Scripts\python.exe -m pytest -v` (all existing tests + `tests/test_vieneu_tts.py` covering VieNeu default ordering, on-demand download/replace, Piper missing-`espeak-ng-data` guard, `PCM_16` WAV output, and FFmpeg `atempo` speed).
- `cd frontend; npx tsc --noEmit; npm run build`.
- `.venv\Scripts\python.exe packaging\desktop_app.py --smoke-test`.

### Live Local Run-Test
- Boot the FastAPI server on `127.0.0.1`, verify `GET /api/tts/engines` returns `vieneu` first with 25 voices, and test **Hear Sample** and **Full Narration** end-to-end with both VieNeu and Piper.
- Verify packaged `_internal/` contents include `piper_tts/espeak-ng-data` and `vieneu/assets/voices_v3_turbo.json`.

---

## 11. Review Comments

<!-- Add any notes, questions, or requested adjustments below before approving. -->
