from __future__ import annotations

import asyncio
import gc
import hashlib
import json
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

from backend.core.errors import AppError
from backend.core.storage import LocalStorageService
from backend.providers.tts.base import TTSProvider
from backend.providers.tts.chunker import concat_wav_chunks, get_wav_duration, split_into_chunks
from backend.providers.tts.piper import PiperTTSProvider
from backend.providers.tts.valtec import ValtecTTSProvider
from backend.providers.tts.vbee import VbeeTTSProvider
from backend.providers.tts.vieneu import VieNeuTTSProvider

logger = logging.getLogger("looptalr.tts.manager")

DEFAULT_SAMPLE_TEXT = "Xin chào! Đây là giọng đọc thử nghiệm từ LoopTalr, giúp câu chuyện của bạn thêm sống động."


ProgressCallback = Callable[[int, int, int, float], Awaitable[None]]


class TTSManager:
    """Single-model RAM manager & disk-backed chunked TTS orchestrator (NFR-4)."""

    def __init__(self, models_dir: Path, providers: dict[str, TTSProvider] | None = None) -> None:
        self.models_dir = models_dir
        if providers is not None:
            self.providers = providers
        else:
            self.providers = {
                "vieneu": VieNeuTTSProvider(models_dir),
                "piper": PiperTTSProvider(models_dir),
                "valtec": ValtecTTSProvider(models_dir),
                "vbee": VbeeTTSProvider(),
            }
        self.active_engine_id: str | None = None
        self.active_voice: str | None = None

    def list_engines(self) -> list[dict[str, Any]]:
        return [provider.get_info().to_dict() for provider in self.providers.values()]

    def get_provider(self, engine_id: str) -> TTSProvider:
        provider = self.providers.get(engine_id)
        if not provider:
            raise AppError(
                error_code="TTS_ENGINE_NOT_FOUND",
                status_code=404,
                message_en=f"TTS engine '{engine_id}' was not found.",
                message_vi=f"Không tìm thấy bộ đọc TTS '{engine_id}'.",
                suggestion_en="Choose Piper TTS or another listed engine.",
                suggestion_vi="Hãy chọn Piper TTS hoặc một bộ đọc trong danh sách.",
            )
        return provider

    def validate_engine_ready(self, engine_id: str) -> TTSProvider:
        provider = self.get_provider(engine_id)
        info = provider.get_info()
        if info.status == "coming_soon":
            raise AppError(
                error_code="TTS_ENGINE_COMING_SOON",
                status_code=501,
                message_en=f"{info.name} is coming in a future milestone.",
                message_vi=f"{info.name} sẽ ra mắt ở phiên bản tiếp theo.",
                suggestion_en="Please select Piper TTS (Ready Offline).",
                suggestion_vi="Vui lòng chọn Piper TTS (đã sẵn sàng offline).",
            )
        if not provider.is_available():
            raise AppError(
                error_code="TTS_ENGINE_NOT_INSTALLED",
                status_code=400,
                message_en=f"{info.name} is not installed yet.",
                message_vi=f"{info.name} chưa được cài đặt.",
                suggestion_en=info.install_hint_en or "Install the engine or switch to Piper TTS.",
                suggestion_vi=info.install_hint_vi or "Hãy cài đặt bộ đọc hoặc chuyển sang Piper TTS.",
            )
        return provider

    async def ensure_engine_model(
        self,
        engine_id: str,
        voice: str | None = None,
        *,
        force_replace: bool = False,
        on_progress: Callable[[int, int, str], Any] | None = None,
    ) -> TTSProvider:
        """Ensure the selected engine's on-demand model weights are cached (or replaced)."""
        provider = self.validate_engine_ready(engine_id)
        if force_replace:
            self.unload_all()
        await provider.ensure_model(
            voice,
            force_replace=force_replace,
            on_progress=on_progress,
        )
        return provider

    def prepare_engine(self, engine_id: str, voice: str) -> TTSProvider:
        """Ensure at most 1 TTS model is loaded in RAM at any time."""
        target = self.validate_engine_ready(engine_id)

        if self.active_engine_id and (self.active_engine_id != engine_id or self.active_voice != voice):
            prev = self.providers.get(self.active_engine_id)
            if prev and prev.is_loaded:
                logger.info("Unloading TTS engine %s (%s) before loading %s (%s)", self.active_engine_id, self.active_voice, engine_id, voice)
                prev.unload()
                gc.collect()
            self.active_engine_id = None
            self.active_voice = None

        # Also guarantee no stray provider remains loaded
        for pid, prov in self.providers.items():
            if pid != engine_id and prov.is_loaded:
                prov.unload()
                gc.collect()

        target.load(voice)
        self.active_engine_id = engine_id
        self.active_voice = voice
        return target

    def unload_all(self) -> None:
        for prov in self.providers.values():
            if prov.is_loaded:
                prov.unload()
        self.active_engine_id = None
        self.active_voice = None
        gc.collect()

    async def synthesize_sample(
        self,
        *,
        project_id: str,
        engine_id: str,
        voice: str,
        speed: float,
        options: dict[str, Any],
        sample_text: str | None,
        storage: LocalStorageService,
    ) -> tuple[Path, float, str]:
        text = (sample_text or "").strip() or DEFAULT_SAMPLE_TEXT
        safe_voice = "".join(c if c.isalnum() or c in "-_" else "_" for c in voice)
        out_wav = storage.ensure_project_dir(project_id) / f"sample_{engine_id}_{safe_voice}.wav"

        await self.ensure_engine_model(engine_id, voice)

        def _run() -> float:
            provider = self.prepare_engine(engine_id, voice)
            return provider.synthesize_chunk(text, out_wav, voice, speed, options)

        duration = await asyncio.to_thread(_run)
        return out_wav, duration, text

    async def synthesize_full(
        self,
        *,
        project_id: str,
        text: str,
        engine_id: str,
        voice: str,
        speed: float,
        options: dict[str, Any],
        storage: LocalStorageService,
        ffmpeg_path: str | None = None,
        on_progress: ProgressCallback | None = None,
        on_download_progress: Callable[[int, int, str], Any] | None = None,
        cancel_event: threading.Event | None = None,
        output_filename: str = "narration.wav",
        chunks_subdir: str = "tts_chunks",
    ) -> dict[str, Any]:
        chunks = split_into_chunks(text)
        if not chunks:
            raise AppError(
                error_code="STORY_EMPTY",
                status_code=400,
                message_en="Story text is empty. Add or generate a story first.",
                message_vi="Nội dung truyện đang trống. Hãy nhập hoặc tạo truyện trước.",
                suggestion_en="Go back to Step 1 and enter your story.",
                suggestion_vi="Quay lại Bước 1 để nhập hoặc tạo truyện.",
            )

        await self.ensure_engine_model(engine_id, voice, on_progress=on_download_progress)

        sig_payload = json.dumps(
            {
                "engine": engine_id,
                "voice": voice,
                "speed": round(float(speed), 3),
                "options": options,
                "text": text,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        config_hash = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:12]

        chunks_root = storage.project_tmp_dir(project_id) / chunks_subdir
        chunks_dir = chunks_root / config_hash
        chunks_dir.mkdir(parents=True, exist_ok=True)

        chunk_paths: list[Path] = []
        resumed_count = 0
        total = len(chunks)

        if cancel_event and cancel_event.is_set():
            raise asyncio.CancelledError("TTS synthesis cancelled")

        # Ensure provider is validated & loaded once before chunk loop
        await asyncio.to_thread(self.prepare_engine, engine_id, voice)

        for idx, chunk_text in enumerate(chunks, start=1):
            if cancel_event and cancel_event.is_set():
                raise asyncio.CancelledError("TTS synthesis cancelled")
            chunk_path = chunks_dir / f"chunk_{idx:04d}.wav"
            chunk_paths.append(chunk_path)

            t0 = time.perf_counter()
            if chunk_path.exists() and chunk_path.stat().st_size > 44 and get_wav_duration(chunk_path) > 0:
                resumed_count += 1
            else:
                provider = self.get_provider(engine_id)
                await asyncio.to_thread(
                    provider.synthesize_chunk,
                    chunk_text,
                    chunk_path,
                    voice,
                    speed,
                    options,
                )
            if cancel_event and cancel_event.is_set():
                raise asyncio.CancelledError("TTS synthesis cancelled")
            chunk_ms = (time.perf_counter() - t0) * 1000.0
            if on_progress is not None:
                await on_progress(idx, total, resumed_count, chunk_ms)

        if cancel_event and cancel_event.is_set():
            raise asyncio.CancelledError("TTS synthesis cancelled")

        out_wav = storage.ensure_project_dir(project_id) / output_filename
        duration_sec = await asyncio.to_thread(concat_wav_chunks, chunk_paths, out_wav, ffmpeg_path)

        # Clean up temporary chunks after successful merge
        shutil.rmtree(chunks_root, ignore_errors=True)

        return {
            "audio_path": str(out_wav),
            "audio_duration_sec": duration_sec,
            "chunks_total": total,
            "chunks_resumed": resumed_count,
            "engine": engine_id,
            "voice": voice,
        }
