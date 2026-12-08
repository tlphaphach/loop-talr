from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.core.errors import AppError
from backend.providers.tts.base import TTSEngineInfo, TTSProvider, TTSVoiceInfo


class VbeeTTSProvider(TTSProvider):
    """Stubbed Vbee TTS provider planned for the next milestone."""

    engine_id = "vbee"

    def is_available(self) -> bool:
        return False

    def get_info(self) -> TTSEngineInfo:
        return TTSEngineInfo(
            id=self.engine_id,
            name="Vbee TTS",
            tagline_en="Cloud studio voices",
            tagline_vi="Giọng phòng thu đám mây",
            status="coming_soon",
            installed=False,
            voices=[
                TTSVoiceInfo(
                    id="vbee_hn_female",
                    label="Hà Nội · Studio (Coming Soon)",
                    language="vi",
                    gender="female",
                    region="Miền Bắc",
                ),
                TTSVoiceInfo(
                    id="vbee_sg_male",
                    label="Sài Gòn · Studio (Coming Soon)",
                    language="vi",
                    gender="male",
                    region="Miền Nam",
                ),
            ],
            options=[],
            install_hint_en="Vbee cloud studio voices are planned for a future milestone.",
            install_hint_vi="Giọng phòng thu Vbee sẽ được bổ sung ở cột mốc tiếp theo.",
        )

    def load(self, voice: str) -> None:
        raise AppError(
            error_code="TTS_ENGINE_COMING_SOON",
            status_code=501,
            message_en="Vbee TTS is coming in a future milestone.",
            message_vi="Vbee TTS sẽ ra mắt ở phiên bản tiếp theo.",
            suggestion_en="Please select Piper TTS (Ready Offline) or another installed engine.",
            suggestion_vi="Vui lòng chọn Piper TTS (đã sẵn sàng) hoặc bộ đọc khác đã cài đặt.",
        )

    def unload(self) -> None:
        self.is_loaded = False

    def synthesize_chunk(
        self,
        text: str,
        output_wav: Path,
        voice: str,
        speed: float,
        options: dict[str, Any],
    ) -> float:
        self.load(voice)
        return 0.0
