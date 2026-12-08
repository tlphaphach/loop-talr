from __future__ import annotations

import gc
import importlib.util
import logging
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

import httpx

from backend.core.errors import AppError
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

    def get_info(self) -> TTSEngineInfo:
        available = self.is_available()
        return TTSEngineInfo(
            id=self.engine_id,
            name="Piper TTS",
            tagline_en="Fast neural synthesis",
            tagline_vi="Tổng hợp neural siêu nhẹ",
            status="ready" if available else "installable",
            installed=available,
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
            install_hint_en="Install piper-tts via pip or run python scripts/setup_tts.py --engine piper."
            if not available
            else None,
            install_hint_vi="Cài đặt piper-tts qua pip hoặc chạy python scripts/setup_tts.py --engine piper."
            if not available
            else None,
            install_command="pip install piper-tts" if not available else None,
        )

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
                message_en="Piper TTS is not installed in this environment.",
                message_vi="Piper TTS chưa được cài đặt trong môi trường này.",
                suggestion_en="Run: pip install piper-tts",
                suggestion_vi="Hãy chạy: pip install piper-tts",
            )

        if self.is_loaded and self._loaded_voice == voice:
            return

        if self.is_loaded:
            self.unload()

        onnx_path, json_path = self._ensure_voice_files(voice)
        mod_name = _find_piper_module()
        if mod_name == "piper_tts":
            from piper_tts.voice import PiperVoice  # type: ignore[import-not-found]

            self._voice = PiperVoice.load(str(onnx_path), config_path=str(json_path), use_cuda=False)
        elif mod_name == "piper":
            from piper.voice import PiperVoice  # type: ignore[import-not-found]

            self._voice = PiperVoice.load(str(onnx_path), config_path=str(json_path), use_cuda=False)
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
        proc = subprocess.run(cmd, input=text, text=True, capture_output=True, encoding="utf-8", check=False)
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
