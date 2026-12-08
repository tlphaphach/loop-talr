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
        return False

    def get_info(self) -> TTSEngineInfo:
        return TTSEngineInfo(
            id=self.engine_id,
            name="Valtec-TTS",
            tagline_en="Lightweight CPU",
            tagline_vi="Nhẹ cho CPU",
            status="coming_soon",
            installed=False,
            model_cached=False,
            model_size_mb=0.0,
            supports_on_demand_download=False,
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
            install_hint_en="Valtec-TTS is planned for a future milestone.",
            install_hint_vi="Valtec-TTS sẽ được bổ sung ở cột mốc tiếp theo.",
            install_command=None,
        )

    def load(self, voice: str) -> None:
        raise AppError(
            error_code="TTS_ENGINE_COMING_SOON",
            status_code=501,
            message_en="Valtec-TTS is coming in a future milestone.",
            message_vi="Valtec-TTS sẽ ra mắt ở phiên bản tiếp theo.",
            suggestion_en="Please select VieNeu-TTS or Piper TTS.",
            suggestion_vi="Vui lòng chọn VieNeu-TTS hoặc Piper TTS.",
        )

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
