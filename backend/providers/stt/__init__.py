from __future__ import annotations

from backend.providers.stt.base import STTProvider, STTResult
from backend.providers.stt.faster_whisper import FasterWhisperSTTProvider

__all__ = ["FasterWhisperSTTProvider", "STTProvider", "STTResult"]
