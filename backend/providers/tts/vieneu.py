from __future__ import annotations

import gc
import importlib.util
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from backend.core.errors import AppError
from backend.providers.llm.downloads import download_file_resumable
from backend.providers.tts.base import TTSEngineInfo, TTSOptionSpec, TTSProvider, TTSVoiceInfo
from backend.providers.tts.chunker import get_wav_duration

logger = logging.getLogger("looptalr.tts.vieneu")

VIENEU_HF_REPO = "pnnbao-ump/VieNeu-TTS-v3-Turbo"
VIENEU_ONNX_SUBFOLDER = "onnx_update"
VIENEU_GRAPH_FILES: tuple[str, ...] = (
    "config.json",
    "tokenizer.json",
    "vieneu_acoustic_cached.onnx",
    "vieneu_backbone_shared.data",
    "vieneu_decode_step.onnx",
    "vieneu_prefill.onnx",
    "vieneu_v3_heads.npz",
)

MOSS_CODEC_HF_REPO = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX"
MOSS_CODEC_FILES: tuple[str, ...] = (
    "codec_browser_onnx_meta.json",
    "moss_audio_tokenizer_decode_full.onnx",
    "moss_audio_tokenizer_decode_shared.data",
    "moss_audio_tokenizer_decode_step.onnx",
    "moss_audio_tokenizer_encode.data",
    "moss_audio_tokenizer_encode.onnx",
)

# Approximate file sizes (bytes) for smooth aggregate SSE progress before HEAD/GET responses
_ESTIMATED_FILE_BYTES: dict[str, int] = {
    "config.json": 2_048,
    "tokenizer.json": 250_000,
    "vieneu_acoustic_cached.onnx": 7_200_000,
    "vieneu_backbone_shared.data": 415_300_000,
    "vieneu_decode_step.onnx": 300_000,
    "vieneu_prefill.onnx": 300_000,
    "vieneu_v3_heads.npz": 52_200_000,
    "codec_browser_onnx_meta.json": 2_048,
    "moss_audio_tokenizer_decode_full.onnx": 700_000,
    "moss_audio_tokenizer_decode_shared.data": 44_200_000,
    "moss_audio_tokenizer_decode_step.onnx": 400_000,
    "moss_audio_tokenizer_encode.data": 44_500_000,
    "moss_audio_tokenizer_encode.onnx": 800_000,
}

VIENEU_MODEL_SIZE_MB = 566.0
DEFAULT_VIENEU_VOICE = "Hải Đăng"

_FALLBACK_VOICES: tuple[tuple[str, str, str, str], ...] = (
    ("Hải Đăng", "Hải Đăng (Nam · Bắc · Tự nhiên)", "male", "Bắc"),
    ("Ngọc Huyền", "Ngọc Huyền (Nữ · Bắc · Tự nhiên)", "female", "Bắc"),
    ("Thiện Minh", "Thiện Minh (Nam · Bắc · Kể chuyện)", "male", "Bắc"),
    ("Trúc Ly", "Trúc Ly (Nữ · Bắc · Tự nhiên)", "female", "Bắc"),
    ("Thùy Dung", "Thùy Dung (Nữ · Nam · Tin tức)", "female", "Nam"),
)


def _find_vieneu_module() -> str | None:
    if importlib.util.find_spec("vieneu") is not None:
        return "vieneu"
    return None


def _load_vieneu_preset_voices() -> list[TTSVoiceInfo]:
    """Load all 25 preset voices from vieneu/assets/voices_v3_turbo.json, sorted by featured rank."""
    spec = importlib.util.find_spec("vieneu")
    if spec and spec.origin:
        voices_path = Path(spec.origin).resolve().parent / "assets" / "voices_v3_turbo.json"
        if voices_path.is_file():
            try:
                raw = json.loads(voices_path.read_text(encoding="utf-8"))
                presets = raw.get("presets") or {}
                ordered = sorted(
                    presets.items(),
                    key=lambda kv: (
                        kv[0] != DEFAULT_VIENEU_VOICE,
                        kv[1].get("featured") is None,
                        kv[1].get("featured") or 0,
                    ),
                )
                voices: list[TTSVoiceInfo] = []
                for name, meta in ordered:
                    desc = str(meta.get("description") or "").strip()
                    label = f"{name} ({desc})" if desc else name
                    voices.append(
                        TTSVoiceInfo(
                            id=name,
                            label=label,
                            language="vi",
                            gender=str(meta.get("gender") or "female"),
                            region=str(meta.get("region") or ""),
                        )
                    )
                if voices:
                    return voices
            except Exception as exc:
                logger.warning("Failed to parse VieNeu voices_v3_turbo.json: %s", exc)

    return [
        TTSVoiceInfo(id=vid, label=label, language="vi", gender=gender, region=region)
        for vid, label, gender, region in _FALLBACK_VOICES
    ]


def _apply_ffmpeg_atempo(wav_path: Path, speed: float) -> None:
    """Apply pitch-preserving FFmpeg atempo filter (0.5x - 2.0x) to wav_path atomically."""
    clamped = max(0.5, min(2.0, float(speed)))
    if abs(clamped - 1.0) <= 0.01:
        return

    try:
        import imageio_ffmpeg  # type: ignore[import-not-found]

        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg_exe = shutil.which("ffmpeg") or ""

    if not ffmpeg_exe:
        logger.warning("FFmpeg not found for VieNeu speed adjustment; keeping 1.0x")
        return

    tmp_out = wav_path.with_name(f"{wav_path.stem}_tempo{wav_path.suffix}")
    cmd = [
        ffmpeg_exe,
        "-y",
        "-i",
        str(wav_path),
        "-filter:a",
        f"atempo={clamped:.3f}",
        "-c:a",
        "pcm_s16le",
        str(tmp_out),
    ]
    run_kwargs: dict[str, Any] = {"capture_output": True, "text": True, "check": False}
    if sys.platform == "win32" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        run_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

    proc = subprocess.run(cmd, **run_kwargs)  # type: ignore[arg-type]
    if proc.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 44:
        os.replace(tmp_out, wav_path)
    else:
        tmp_out.unlink(missing_ok=True)
        logger.warning("FFmpeg atempo failed (%s); keeping 1.0x audio", (proc.stderr or "")[:200])


class VieNeuTTSProvider(TTSProvider):
    """Default Vietnamese Natural TTS provider powered by VieNeu-TTS v3 Turbo (ONNX/CPU)."""

    engine_id = "vieneu"
    _fetch_patch_lock = threading.Lock()

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir / "vieneu"
        self.onnx_dir = self.models_dir / VIENEU_ONNX_SUBFOLDER
        self.codec_dir = self.models_dir / "codec"
        self.manifest_path = self.models_dir / "manifest.json"
        self.is_loaded = False
        self._engine: Any = None
        self._loaded_voice: str | None = None

    def is_available(self) -> bool:
        return _find_vieneu_module() is not None

    def is_model_cached(self, voice: str | None = None) -> bool:
        for fn in VIENEU_GRAPH_FILES:
            p = self.onnx_dir / fn
            if not p.is_file() or p.stat().st_size == 0:
                return False
        for fn in MOSS_CODEC_FILES:
            p = self.codec_dir / fn
            if not p.is_file() or p.stat().st_size == 0:
                return False
        return True

    def get_info(self) -> TTSEngineInfo:
        available = self.is_available()
        return TTSEngineInfo(
            id=self.engine_id,
            name="VieNeu-TTS",
            tagline_en="Vietnamese Natural · 48 kHz",
            tagline_vi="Giọng Việt tự nhiên · 48 kHz",
            status="ready",
            installed=available,
            model_cached=self.is_model_cached(),
            model_size_mb=VIENEU_MODEL_SIZE_MB,
            supports_on_demand_download=True,
            voices=_load_vieneu_preset_voices(),
            options=[
                TTSOptionSpec(
                    key="natural_pause",
                    label_en="Natural Pitch & Pause",
                    label_vi="Ngắt nghỉ tự nhiên",
                    type="boolean",
                    default=True,
                ),
                TTSOptionSpec(
                    key="temperature",
                    label_en="Voice Warmth",
                    label_vi="Độ ấm giọng",
                    type="number",
                    default=0.7,
                    min_value=0.3,
                    max_value=1.0,
                    step=0.05,
                ),
            ],
            install_hint_en=None,
            install_hint_vi=None,
            install_command=None,
        )

    async def ensure_model(
        self,
        voice: str | None = None,
        *,
        force_replace: bool = False,
        on_progress: Callable[[int, int, str], Any] | None = None,
    ) -> None:
        if force_replace:
            self.unload()
            shutil.rmtree(self.onnx_dir, ignore_errors=True)
            shutil.rmtree(self.codec_dir, ignore_errors=True)
            self.manifest_path.unlink(missing_ok=True)

        if self.is_model_cached(voice):
            return

        self.onnx_dir.mkdir(parents=True, exist_ok=True)
        self.codec_dir.mkdir(parents=True, exist_ok=True)

        targets: list[tuple[str, Path, int]] = []
        for fn in VIENEU_GRAPH_FILES:
            dest = self.onnx_dir / fn
            if not dest.is_file() or dest.stat().st_size == 0:
                url = f"https://huggingface.co/{VIENEU_HF_REPO}/resolve/main/{VIENEU_ONNX_SUBFOLDER}/{fn}"
                targets.append((url, dest, _ESTIMATED_FILE_BYTES.get(fn, 1_000_000)))
        for fn in MOSS_CODEC_FILES:
            dest = self.codec_dir / fn
            if not dest.is_file() or dest.stat().st_size == 0:
                url = f"https://huggingface.co/{MOSS_CODEC_HF_REPO}/resolve/main/{fn}"
                targets.append((url, dest, _ESTIMATED_FILE_BYTES.get(fn, 1_000_000)))

        total_estimated = sum(est for _, _, est in targets) or int(VIENEU_MODEL_SIZE_MB * 1024 * 1024)
        completed_bytes = 0

        try:
            timeout = httpx.Timeout(connect=20.0, read=120.0, write=20.0, pool=20.0)
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                for url, dest, est_size in targets:
                    def _file_progress(dl: int, file_total: int, *, _base: int = completed_bytes, _name: str = dest.name) -> None:
                        if on_progress is None:
                            return
                        overall = min(total_estimated, _base + dl)
                        on_progress(overall, total_estimated, _name)

                    await download_file_resumable(
                        url,
                        dest,
                        client=client,
                        on_progress=_file_progress,
                    )
                    completed_bytes += max(est_size, dest.stat().st_size)
                    if on_progress is not None:
                        on_progress(min(completed_bytes, total_estimated), total_estimated, dest.name)

            manifest = {
                "repo": VIENEU_HF_REPO,
                "subfolder": VIENEU_ONNX_SUBFOLDER,
                "codec_repo": MOSS_CODEC_HF_REPO,
                "precision": "fp32",
                "downloaded_at": datetime.now(timezone.utc).isoformat(),
            }
            self.manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        except AppError:
            raise
        except Exception as exc:
            logger.warning("VieNeu model download failed: %s", exc)
            raise AppError(
                error_code="TTS_MODEL_DOWNLOAD_FAILED",
                status_code=503,
                message_en="Failed to download VieNeu-TTS voice model.",
                message_vi="Không thể tải mô hình giọng đọc VieNeu-TTS.",
                suggestion_en="Check your internet connection for the first-time download, then VieNeu-TTS works 100% offline.",
                suggestion_vi="Kiểm tra kết nối mạng cho lần tải đầu tiên; sau đó VieNeu-TTS hoạt động hoàn toàn offline.",
                details={"error": str(exc)},
            ) from exc

    def load(self, voice: str) -> None:
        if not self.is_available():
            raise AppError(
                error_code="TTS_ENGINE_NOT_INSTALLED",
                status_code=500,
                message_en="VieNeu-TTS runtime is unavailable in this build.",
                message_vi="Trình chạy VieNeu-TTS không khả dụng trong bản cài đặt này.",
                suggestion_en="Switch to Piper TTS or reinstall the latest LoopTalr release.",
                suggestion_vi="Hãy chuyển sang Piper TTS hoặc cài đặt lại phiên bản LoopTalr mới nhất.",
            )

        if not self.is_model_cached(voice):
            raise AppError(
                error_code="TTS_MODEL_NOT_DOWNLOADED",
                status_code=400,
                message_en="VieNeu-TTS model weights have not been downloaded yet.",
                message_vi="Mô hình giọng đọc VieNeu-TTS chưa được tải về.",
                suggestion_en="Click Hear Sample or Download Model to download VieNeu-TTS automatically.",
                suggestion_vi="Nhấn Nghe thử hoặc Tải mô hình để tải VieNeu-TTS tự động.",
            )

        if self.is_loaded and self._engine is not None:
            self._loaded_voice = voice
            return

        from vieneu._v3_turbo_engine.onnx_runtime_lite import OnnxV3LiteEngine  # type: ignore[import-not-found]
        from vieneu.v3turbo import V3TurboVieNeuTTS  # type: ignore[import-not-found]

        codec_dir = self.codec_dir
        onnx_dir = self.onnx_dir

        with self._fetch_patch_lock:
            orig_fetch = OnnxV3LiteEngine._fetch

            @staticmethod  # type: ignore[misc]
            def _local_fetch(repo: str, files: list[str], subfolder: str | None) -> Path:
                if repo == MOSS_CODEC_HF_REPO:
                    return codec_dir
                if repo == VIENEU_HF_REPO and subfolder == VIENEU_ONNX_SUBFOLDER:
                    return onnx_dir
                return orig_fetch(repo, files, subfolder)

            OnnxV3LiteEngine._fetch = _local_fetch  # type: ignore[method-assign]
            try:
                self._engine = V3TurboVieNeuTTS(
                    backend="onnx",
                    precision="fp32",
                    onnx_dir=str(onnx_dir),
                )
            finally:
                OnnxV3LiteEngine._fetch = orig_fetch  # type: ignore[method-assign]

        self._loaded_voice = voice
        self.is_loaded = True

    def unload(self) -> None:
        self._engine = None
        self._loaded_voice = None
        self.is_loaded = False
        gc.collect()

    def synthesize_chunk(
        self,
        text: str,
        output_wav: Path,
        voice: str,
        speed: float,
        options: dict[str, Any],
    ) -> float:
        if not self.is_loaded or self._engine is None:
            self.load(voice)
        else:
            self._loaded_voice = voice

        import soundfile as sf

        output_wav.parent.mkdir(parents=True, exist_ok=True)
        resolved_voice = voice or DEFAULT_VIENEU_VOICE
        natural_pause = bool(options.get("natural_pause", True))
        temperature = float(options.get("temperature", 0.7))

        audio = self._engine.infer(
            text=text,
            voice=resolved_voice,
            temperature=temperature,
            silence_p=0.15 if natural_pause else 0.0,
            apply_watermark=False,
        )
        sample_rate = int(getattr(self._engine, "sample_rate", 48_000))
        sf.write(str(output_wav), audio, sample_rate, subtype="PCM_16")
        _apply_ffmpeg_atempo(output_wav, speed)
        return get_wav_duration(output_wav)
