from __future__ import annotations

import asyncio
import gc
import importlib.util
import logging
from pathlib import Path
from typing import Any

from backend.core.errors import AppError
from backend.providers.stt.base import STTResult

logger = logging.getLogger("looptalr.stt.faster_whisper")


class FasterWhisperSTTProvider:
    """Offline Vietnamese speech-to-text using faster-whisper (int8 CPU)."""

    def __init__(self, model_size: str = "base", cache_dir: Path | None = None) -> None:
        self.model_size = model_size
        self.cache_dir = cache_dir
        self._model: Any = None

    def is_available(self) -> bool:
        return importlib.util.find_spec("faster_whisper") is not None

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        if not self.is_available():
            raise AppError(
                error_code="STT_NOT_INSTALLED",
                status_code=503,
                message_en="Offline voice input (faster-whisper) is not installed.",
                message_vi="Bộ nhận diện giọng nói offline (faster-whisper) chưa được cài đặt.",
                suggestion_en="Install faster-whisper or type your story prompt directly.",
                suggestion_vi="Hãy cài đặt faster-whisper hoặc nhập ý tưởng truyện bằng bàn phím.",
            )
        from faster_whisper import WhisperModel

        if self.cache_dir is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        download_root = str(self.cache_dir) if self.cache_dir is not None else None
        logger.info("Loading faster-whisper model '%s' (int8 CPU)", self.model_size)
        self._model = WhisperModel(
            self.model_size,
            device="cpu",
            compute_type="int8",
            download_root=download_root,
        )
        return self._model

    def _transcribe_sync(self, audio_path: Path, language: str) -> STTResult:
        model = self._ensure_model()
        segments, info = model.transcribe(
            str(audio_path),
            language=language,
            vad_filter=True,
            beam_size=1,
        )
        parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        text = " ".join(parts).strip()
        duration = float(getattr(info, "duration", 0.0) or 0.0)
        detected_lang = str(getattr(info, "language", language) or language)
        return STTResult(
            text=text,
            language=detected_lang,
            duration_sec=round(duration, 2),
            model=self.model_size,
        )

    async def transcribe(self, audio_path: Path, *, language: str = "vi") -> STTResult:
        try:
            return await asyncio.to_thread(self._transcribe_sync, audio_path, language)
        except AppError:
            raise
        except Exception as exc:
            logger.exception("faster-whisper transcription failed for %s", audio_path, exc_info=exc)
            raise AppError(
                error_code="STT_TRANSCRIPTION_FAILED",
                status_code=500,
                message_en="Failed to transcribe recorded audio.",
                message_vi="Không thể chuyển giọng nói thành văn bản.",
                suggestion_en="Speak clearly into your microphone and try recording again.",
                suggestion_vi="Hãy nói rõ vào micro và thử ghi âm lại.",
            ) from exc

    def unload(self) -> None:
        if self._model is not None:
            self._model = None
            gc.collect()
