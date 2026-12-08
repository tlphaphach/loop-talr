from __future__ import annotations

import asyncio
import gc
import importlib.util
import logging
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np

from backend.core.errors import AppError
from backend.providers.stt.base import STTResult

logger = logging.getLogger("looptalr.stt.faster_whisper")


def _resolve_ffmpeg() -> str | None:
    which_ff = shutil.which("ffmpeg")
    if which_ff:
        return which_ff
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _normalize_to_wav(audio_path: Path) -> Path:
    """Decode any browser recording (webm/mp4/ogg/wav) to 16 kHz mono PCM WAV via FFmpeg."""
    ffmpeg = _resolve_ffmpeg()
    if not ffmpeg:
        raise AppError(
            error_code="FFMPEG_MISSING",
            status_code=500,
            message_en="FFmpeg binary was not found to decode recorded audio.",
            message_vi="Không tìm thấy FFmpeg để giải mã đoạn ghi âm.",
            suggestion_en="Ensure FFmpeg / imageio-ffmpeg is available and try again.",
            suggestion_vi="Hãy kiểm tra FFmpeg / imageio-ffmpeg và thử lại.",
        )
    wav_path = audio_path.with_name(f"{audio_path.stem}.norm16k.wav")
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(audio_path),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **kwargs,
    )
    if proc.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size <= 44:
        wav_path.unlink(missing_ok=True)
        tail = (proc.stderr or "").strip()[-200:]
        logger.warning("FFmpeg WAV normalization failed for %s: %s", audio_path, tail)
        raise AppError(
            error_code="STT_DECODE_FAILED",
            status_code=422,
            message_en="Could not decode the recorded audio format.",
            message_vi="Không thể giải mã định dạng âm thanh vừa ghi.",
            suggestion_en="Speak into your microphone for at least 1 second and try again.",
            suggestion_vi="Hãy nói vào micro ít nhất 1 giây rồi thử lại.",
        )
    return wav_path


def _load_wav_as_float32(wav_path: Path) -> np.ndarray:
    """Load a 16 kHz mono PCM16 WAV file as a 1D float32 numpy array in [-1.0, 1.0]."""
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    if not raw:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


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

    @staticmethod
    def _has_vad_asset() -> bool:
        try:
            import faster_whisper

            vad_path = Path(faster_whisper.__file__).resolve().parent / "assets" / "silero_vad_v6.onnx"
            return vad_path.is_file()
        except Exception:
            return False

    def _transcribe_sync(self, audio_path: Path, language: str) -> STTResult:
        model = self._ensure_model()
        norm_wav = _normalize_to_wav(audio_path)
        use_vad = self._has_vad_asset()

        try:
            audio_array = _load_wav_as_float32(norm_wav)

            def _run(vad: bool) -> tuple[str, float, str]:
                segments, info = model.transcribe(
                    audio_array,
                    language=language,
                    vad_filter=vad,
                    beam_size=1,
                )
                parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
                txt = " ".join(parts).strip()
                dur = float(getattr(info, "duration", 0.0) or 0.0)
                det = str(getattr(info, "language", language) or language)
                return txt, dur, det

            text = ""
            duration = 0.0
            detected_lang = language
            if use_vad:
                try:
                    text, duration, detected_lang = _run(True)
                except Exception as vad_exc:
                    logger.warning("VAD-filtered transcription failed (%s); retrying without VAD", vad_exc)
                    text, duration, detected_lang = _run(False)
                if not text:
                    text, duration, detected_lang = _run(False)
            else:
                logger.warning("silero_vad_v6.onnx not found; transcribing without VAD filter")
                text, duration, detected_lang = _run(False)

            return STTResult(
                text=text,
                language=detected_lang,
                duration_sec=round(duration, 2),
                model=self.model_size,
            )
        finally:
            norm_wav.unlink(missing_ok=True)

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
