from __future__ import annotations

import gc
import importlib
import importlib.util
from pathlib import Path
from typing import Any

from backend.core.errors import AppError
from backend.providers.tts.base import TTSEngineInfo, TTSOptionSpec, TTSProvider, TTSVoiceInfo
from backend.providers.tts.chunker import get_wav_duration


def _find_vieneu_module() -> str | None:
    for mod in ("vieneu_tts", "vieneu"):
        if importlib.util.find_spec(mod) is not None:
            return mod
    return None


class VieNeuTTSProvider(TTSProvider):
    """Optional Vietnamese Natural TTS adapter with lazy loading & explicit unload."""

    engine_id = "vieneu"

    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir / "vieneu"
        self.is_loaded = False
        self._engine: Any = None
        self._loaded_voice: str | None = None

    def is_available(self) -> bool:
        return _find_vieneu_module() is not None

    def get_info(self) -> TTSEngineInfo:
        available = self.is_available()
        return TTSEngineInfo(
            id=self.engine_id,
            name="VieNeu-TTS",
            tagline_en="Vietnamese Natural",
            tagline_vi="Giọng Việt tự nhiên",
            status="ready" if available else "installable",
            installed=available,
            voices=[
                TTSVoiceInfo(
                    id="ngoc_huyen",
                    label="Ngọc Huyền (Nữ · Miền Nam)",
                    language="vi",
                    gender="female",
                    region="Miền Nam",
                ),
                TTSVoiceInfo(
                    id="minh_quan",
                    label="Minh Quân (Nam · Miền Bắc)",
                    language="vi",
                    gender="male",
                    region="Miền Bắc",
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
            install_hint_en="VieNeu-TTS is an optional high-naturalness Vietnamese engine. Run the setup helper or switch to Piper TTS (Ready Offline)."
            if not available
            else None,
            install_hint_vi="VieNeu-TTS là bộ đọc tiếng Việt tự nhiên tùy chọn. Hãy chạy lệnh cài đặt hoặc chọn Piper TTS (đã sẵn sàng)."
            if not available
            else None,
            install_command="python scripts/setup_tts.py --engine vieneu" if not available else None,
        )

    def load(self, voice: str) -> None:
        mod_name = _find_vieneu_module()
        if not mod_name:
            raise AppError(
                error_code="TTS_ENGINE_NOT_INSTALLED",
                status_code=400,
                message_en="VieNeu-TTS is not installed.",
                message_vi="VieNeu-TTS chưa được cài đặt.",
                suggestion_en="Run: python scripts/setup_tts.py --engine vieneu, or use Piper TTS.",
                suggestion_vi="Hãy chạy: python scripts/setup_tts.py --engine vieneu, hoặc dùng Piper TTS.",
            )
        if self.is_loaded and self._loaded_voice == voice:
            return
        if self.is_loaded:
            self.unload()
        mod = importlib.import_module(mod_name)
        factory = getattr(mod, "VieNeuTTS", None) or getattr(mod, "load_model", None)
        if factory is None:
            raise AppError(
                error_code="TTS_ENGINE_INIT_FAILED",
                status_code=500,
                message_en="VieNeu-TTS package is missing expected entry point.",
                message_vi="Gói VieNeu-TTS thiếu hàm khởi tạo tương thích.",
                suggestion_en="Update VieNeu-TTS or use Piper TTS.",
                suggestion_vi="Cập nhật VieNeu-TTS hoặc chuyển sang Piper TTS.",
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
