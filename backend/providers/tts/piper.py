from __future__ import annotations

import gc
import importlib.util
import inspect
import logging
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any, Callable

import httpx

from backend.config import get_bundle_root
from backend.core.errors import AppError
from backend.providers.llm.downloads import download_file_resumable
from backend.providers.tts.base import TTSEngineInfo, TTSOptionSpec, TTSProvider, TTSVoiceInfo
from backend.providers.tts.chunker import get_wav_duration

logger = logging.getLogger("looptalr.tts.piper")

HF_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

PIPER_VOICES: dict[str, dict[str, str]] = {
    "vi_VN-vais1000-medium": {
        "label": "VAIS1000 (Nữ · Miền Bắc)",
        "gender": "female",
        "region": "Miền Bắc",
        "hf_path": "vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx",
    },
    "vi_VN-25hours_single-low": {
        "label": "25Hours Single (Nữ · Chuẩn)",
        "gender": "female",
        "region": "Chuẩn",
        "hf_path": "vi/vi_VN/25hours_single/low/vi_VN-25hours_single-low.onnx",
    },
}


def _find_piper_module() -> str | None:
    if importlib.util.find_spec("piper_tts") is not None:
        return "piper_tts"
    if importlib.util.find_spec("piper") is not None:
        return "piper"
    return None


def _resolve_espeak_data_dir() -> Path | None:
    """Locate bundled espeak-ng-data directory so libespeak-ng never aborts."""
    candidates: list[Path] = []
    for pkg_name in ("piper_tts", "piper"):
        spec = importlib.util.find_spec(pkg_name)
        if spec and spec.origin:
            candidates.append(Path(spec.origin).resolve().parent / "espeak-ng-data")
    bundle_root = get_bundle_root()
    candidates.append(bundle_root / "piper_tts" / "espeak-ng-data")
    candidates.append(bundle_root / "piper" / "espeak-ng-data")

    for candidate in candidates:
        if candidate.is_dir() and any(candidate.iterdir()):
            return candidate
    return None


class PiperTTSProvider(TTSProvider):
    """Offline Piper TTS provider with on-demand Vietnamese ONNX model caching."""

    engine_id = "piper"

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir / "piper"
        self.is_loaded = False
        self._voice: Any = None
        self._loaded_voice: str | None = None
        self._loaded_model_path: Path | None = None

    def is_available(self) -> bool:
        return _find_piper_module() is not None or shutil.which("piper") is not None

    def is_model_cached(self, voice: str | None = None) -> bool:
        voices_to_check = [voice] if voice else list(PIPER_VOICES.keys())
        for vid in voices_to_check:
            if vid not in PIPER_VOICES:
                continue
            onnx_path = self.models_dir / f"{vid}.onnx"
            json_path = self.models_dir / f"{vid}.onnx.json"
            if onnx_path.exists() and onnx_path.stat().st_size > 0 and json_path.exists() and json_path.stat().st_size > 0:
                return True
        return False

    def get_info(self) -> TTSEngineInfo:
        available = self.is_available()
        return TTSEngineInfo(
            id=self.engine_id,
            name="Piper TTS",
            tagline_en="Fast neural synthesis",
            tagline_vi="Tổng hợp neural siêu nhẹ",
            status="ready",
            installed=available,
            model_cached=self.is_model_cached(),
            model_size_mb=63.0,
            supports_on_demand_download=True,
            voices=[
                TTSVoiceInfo(
                    id=vid,
                    label=meta["label"],
                    language="vi",
                    gender=meta["gender"],
                    region=meta["region"],
                )
                for vid, meta in PIPER_VOICES.items()
            ],
            options=[
                TTSOptionSpec(
                    key="natural_pause",
                    label_en="Natural Pitch & Pause",
                    label_vi="Ngắt nghỉ tự nhiên",
                    type="boolean",
                    default=True,
                ),
                TTSOptionSpec(
                    key="noise_scale",
                    label_en="Expressiveness",
                    label_vi="Độ biểu cảm",
                    type="number",
                    default=0.667,
                    min_value=0.2,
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
        target_voice = voice if voice in PIPER_VOICES else next(iter(PIPER_VOICES))
        meta = PIPER_VOICES[target_voice]
        self.models_dir.mkdir(parents=True, exist_ok=True)
        onnx_path = self.models_dir / f"{target_voice}.onnx"
        json_path = self.models_dir / f"{target_voice}.onnx.json"

        if force_replace:
            self.unload()
            onnx_path.unlink(missing_ok=True)
            json_path.unlink(missing_ok=True)
            onnx_path.with_name(f"{onnx_path.name}.part").unlink(missing_ok=True)
            json_path.with_name(f"{json_path.name}.part").unlink(missing_ok=True)

        if self.is_model_cached(target_voice):
            return

        hf_rel = meta["hf_path"]
        onnx_url = f"{HF_BASE}/{hf_rel}"
        json_url = f"{HF_BASE}/{hf_rel}.json"
        logger.info("Downloading Piper voice %s into %s", target_voice, self.models_dir)

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(connect=20.0, read=120.0, write=20.0, pool=20.0), follow_redirects=True) as client:
                if not json_path.exists() or json_path.stat().st_size == 0:
                    await download_file_resumable(
                        json_url,
                        json_path,
                        client=client,
                        on_progress=(lambda d, t: on_progress(d, t, json_path.name)) if on_progress else None,
                    )
                if not onnx_path.exists() or onnx_path.stat().st_size == 0:
                    await download_file_resumable(
                        onnx_url,
                        onnx_path,
                        client=client,
                        on_progress=(lambda d, t: on_progress(d, t, onnx_path.name)) if on_progress else None,
                    )
        except Exception as exc:
            onnx_path.unlink(missing_ok=True)
            json_path.unlink(missing_ok=True)
            raise AppError(
                error_code="TTS_MODEL_DOWNLOAD_FAILED",
                status_code=503,
                message_en=f"Failed to download Piper voice '{target_voice}'.",
                message_vi=f"Không thể tải mô hình giọng đọc Piper '{target_voice}'.",
                suggestion_en="Check your internet connection for the first-time download, then Piper works 100% offline.",
                suggestion_vi="Kiểm tra kết nối mạng cho lần tải đầu tiên; sau đó Piper hoạt động hoàn toàn offline.",
                details={"voice": target_voice, "error": str(exc)},
            ) from exc

    def _ensure_voice_files(self, voice: str) -> tuple[Path, Path]:
        meta = PIPER_VOICES.get(voice)
        if not meta:
            raise AppError(
                error_code="TTS_VOICE_NOT_FOUND",
                status_code=400,
                message_en=f"Voice '{voice}' is not supported by Piper TTS.",
                message_vi=f"Giọng '{voice}' không được Piper TTS hỗ trợ.",
                suggestion_en="Select one of the available Vietnamese voices.",
                suggestion_vi="Hãy chọn một giọng tiếng Việt có sẵn trong danh sách.",
            )

        self.models_dir.mkdir(parents=True, exist_ok=True)
        onnx_path = self.models_dir / f"{voice}.onnx"
        json_path = self.models_dir / f"{voice}.onnx.json"

        if onnx_path.exists() and onnx_path.stat().st_size > 0 and json_path.exists() and json_path.stat().st_size > 0:
            return onnx_path, json_path

        hf_rel = meta["hf_path"]
        onnx_url = f"{HF_BASE}/{hf_rel}"
        json_url = f"{HF_BASE}/{hf_rel}.json"
        logger.info("Downloading Piper voice %s into %s", voice, self.models_dir)

        try:
            with httpx.Client(timeout=120.0, follow_redirects=True) as client:
                for url, target in ((json_url, json_path), (onnx_url, onnx_path)):
                    tmp_target = target.with_suffix(target.suffix + ".part")
                    with client.stream("GET", url) as resp:
                        resp.raise_for_status()
                        with tmp_target.open("wb") as f:
                            for chunk in resp.iter_bytes(chunk_size=65536):
                                if chunk:
                                    f.write(chunk)
                    tmp_target.replace(target)
        except Exception as exc:
            onnx_path.unlink(missing_ok=True)
            json_path.unlink(missing_ok=True)
            raise AppError(
                error_code="TTS_MODEL_DOWNLOAD_FAILED",
                status_code=503,
                message_en=f"Failed to download Piper voice '{voice}'.",
                message_vi=f"Không thể tải mô hình giọng đọc Piper '{voice}'.",
                suggestion_en="Check your internet connection for the first-time download, then Piper works 100% offline.",
                suggestion_vi="Kiểm tra kết nối mạng cho lần tải đầu tiên; sau đó Piper hoạt động hoàn toàn offline.",
                details={"voice": voice, "error": str(exc)},
            ) from exc

        return onnx_path, json_path

    def load(self, voice: str) -> None:
        if not self.is_available():
            raise AppError(
                error_code="TTS_ENGINE_NOT_INSTALLED",
                status_code=400,
                message_en="Piper TTS runtime is unavailable in this build.",
                message_vi="Trình chạy Piper TTS không khả dụng trong bản cài đặt này.",
                suggestion_en="Switch to VieNeu-TTS or reinstall LoopTalr.",
                suggestion_vi="Hãy chuyển sang VieNeu-TTS hoặc cài đặt lại LoopTalr.",
            )

        if self.is_loaded and self._loaded_voice == voice:
            return

        if self.is_loaded:
            self.unload()

        onnx_path, json_path = self._ensure_voice_files(voice)
        mod_name = _find_piper_module()
        if mod_name in ("piper_tts", "piper"):
            espeak_dir = _resolve_espeak_data_dir()
            if espeak_dir is None:
                raise AppError(
                    error_code="TTS_ENGINE_INIT_FAILED",
                    status_code=500,
                    message_en="Piper TTS voice data (espeak-ng-data) is missing in this build.",
                    message_vi="Thiếu dữ liệu phát âm Piper TTS (espeak-ng-data) trong bản cài đặt này.",
                    suggestion_en="Switch to VieNeu-TTS or reinstall the latest LoopTalr release.",
                    suggestion_vi="Hãy chuyển sang VieNeu-TTS hoặc cài đặt lại phiên bản LoopTalr mới nhất.",
                )
            if mod_name == "piper_tts":
                from piper_tts.voice import PiperVoice  # type: ignore[import-not-found]
            else:
                from piper.voice import PiperVoice  # type: ignore[import-not-found]

            load_kwargs: dict[str, Any] = {"config_path": str(json_path), "use_cuda": False}
            if "espeak_data_dir" in inspect.signature(PiperVoice.load).parameters:
                load_kwargs["espeak_data_dir"] = str(espeak_dir)
            self._voice = PiperVoice.load(str(onnx_path), **load_kwargs)
        else:
            self._voice = None

        self._loaded_voice = voice
        self._loaded_model_path = onnx_path
        self.is_loaded = True

    def unload(self) -> None:
        self._voice = None
        self._loaded_voice = None
        self._loaded_model_path = None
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
        if not self.is_loaded or self._loaded_voice != voice:
            self.load(voice)

        output_wav.parent.mkdir(parents=True, exist_ok=True)
        clamped_speed = max(0.5, min(2.0, float(speed)))
        length_scale = round(1.0 / clamped_speed, 3)
        natural_pause = bool(options.get("natural_pause", True))
        noise_scale = float(options.get("noise_scale", 0.667))
        sentence_silence = 0.25 if natural_pause else 0.0

        if self._voice is not None:
            mod_name = _find_piper_module()
            if mod_name == "piper_tts":
                from piper_tts.config import SynthesisConfig  # type: ignore[import-not-found]
            else:
                from piper.voice import SynthesisConfig  # type: ignore[import-not-found]

            syn_cfg = SynthesisConfig(
                length_scale=length_scale,
                noise_scale=noise_scale,
                sentence_silence=sentence_silence,
            )
            with wave.open(str(output_wav), "wb") as wav_file:
                self._voice.synthesize_wav(text, wav_file, syn_config=syn_cfg)
            return get_wav_duration(output_wav)

        piper_bin = shutil.which("piper")
        if not piper_bin or self._loaded_model_path is None:
            raise AppError(
                error_code="TTS_ENGINE_NOT_INSTALLED",
                status_code=400,
                message_en="Piper TTS runtime is unavailable.",
                message_vi="Không tìm thấy trình chạy Piper TTS.",
                suggestion_en="Install piper-tts via pip.",
                suggestion_vi="Hãy cài đặt piper-tts qua pip.",
            )

        cmd = [
            piper_bin,
            "--model",
            str(self._loaded_model_path),
            "--output_file",
            str(output_wav),
            "--length_scale",
            str(length_scale),
            "--noise_scale",
            str(noise_scale),
            "--sentence_silence",
            str(sentence_silence),
        ]
        run_kwargs: dict[str, Any] = {
            "input": text,
            "text": True,
            "capture_output": True,
            "encoding": "utf-8",
            "check": False,
        }
        if sys.platform == "win32" and hasattr(subprocess, "CREATE_NO_WINDOW"):
            run_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        proc = subprocess.run(cmd, **run_kwargs)
        if proc.returncode != 0 or not output_wav.exists():
            raise AppError(
                error_code="TTS_SYNTHESIS_FAILED",
                status_code=500,
                message_en="Piper CLI synthesis failed.",
                message_vi="Tổng hợp giọng nói Piper CLI thất bại.",
                suggestion_en="Check looptalr.log for Piper stderr output.",
                suggestion_vi="Kiểm tra tệp looptalr.log để xem chi tiết lỗi Piper.",
                details={"stderr": proc.stderr[:300]},
            )
        return get_wav_duration(output_wav)
