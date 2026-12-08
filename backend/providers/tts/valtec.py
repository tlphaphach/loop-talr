from __future__ import annotations

import gc
import importlib
import importlib.util
from pathlib import Path
from typing import Any

from backend.core.errors import AppError
from backend.providers.tts.base import TTSEngineInfo, TTSOptionSpec, TTSProvider, TTSVoiceInfo
from backend.providers.tts.chunker import get_wav_duration


def _find_valtec_module() -> str | None:
    if importlib.util.find_spec("valtec_tts") is not None:
        return "valtec_tts"
    return None


class ValtecTTSProvider(TTSProvider):
    """Optional lightweight CPU Vietnamese TTS adapter with lazy loading & explicit unload."""

    engine_id = "valtec"

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir / "valtec"
        self.is_loaded = False
        self._engine: Any = None
        self._loaded_voice: str | None = None

    def is_available(self) -> bool:
        return _find_valtec_module() is not None

    def get_info(self) -> TTSEngineInfo:
        available = self.is_available()
        return TTSEngineInfo(
            id=self.engine_id,
            name="Valtec-TTS",
            tagline_en="Lightweight CPU",
            tagline_vi="Nhẹ cho CPU",
            status="ready" if available else "installable",
            installed=available,
            voices=[
                TTSVoiceInfo(
                    id="linh_nhi",
                    label="Linh Nhi (Nữ · Nhẹ Nhàng)",
                    language="vi",
                    gender="female",
                    region="Miền Bắc",
                ),
                TTSVoiceInfo(
                    id="hoang_nam",
                    label="Hoàng Nam (Nam · Trầm Ấm)",
                    language="vi",
                    gender="male",
                    region="Miền Nam",
                ),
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
                    key="pitch_shift",
                    label_en="Pitch Shift",
                    label_vi="Độ cao giọng",
                    type="number",
                    default=0.0,
                    min_value=-2.0,
                    max_value=2.0,
                    step=0.5,
                ),
            ],
            install_hint_en="Valtec-TTS is an optional lightweight CPU Vietnamese engine. Run the setup helper or switch to Piper TTS (Ready Offline)."
            if not available
            else None,
            install_hint_vi="Valtec-TTS là bộ đọc CPU nhẹ tùy chọn. Hãy chạy lệnh cài đặt hoặc chọn Piper TTS (đã sẵn sàng)."
            if not available
            else None,
            install_command="python scripts/setup_tts.py --engine valtec" if not available else None,
        )

    def load(self, voice: str) -> None:
        mod_name = _find_valtec_module()
        if not mod_name:
            raise AppError(
                error_code="TTS_ENGINE_NOT_INSTALLED",
                status_code=400,
                message_en="Valtec-TTS is not installed.",
                message_vi="Valtec-TTS chưa được cài đặt.",
                suggestion_en="Run: python scripts/setup_tts.py --engine valtec, or use Piper TTS.",
                suggestion_vi="Hãy chạy: python scripts/setup_tts.py --engine valtec, hoặc dùng Piper TTS.",
            )
        if self.is_loaded and self._loaded_voice == voice:
            return
        if self.is_loaded:
            self.unload()
        mod = importlib.import_module(mod_name)
        factory = getattr(mod, "ValtecTTS", None) or getattr(mod, "load_model", None)
        if factory is None:
            raise AppError(
                error_code="TTS_ENGINE_INIT_FAILED",
                status_code=500,
                message_en="Valtec-TTS package is missing expected entry point.",
                message_vi="Gói Valtec-TTS thiếu hàm khởi tạo tương thích.",
                suggestion_en="Update Valtec-TTS or use Piper TTS.",
                suggestion_vi="Cập nhật Valtec-TTS hoặc chuyển sang Piper TTS.",
            )
        self._engine = factory(voice=voice, cache_dir=str(self.models_dir))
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
        if not self.is_loaded or self._loaded_voice != voice:
            self.load(voice)
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        self._engine.synthesize(
            text=text,
            output_path=str(output_wav),
            voice=voice,
            speed=float(speed),
            **options,
        )
        return get_wav_duration(output_wav)
