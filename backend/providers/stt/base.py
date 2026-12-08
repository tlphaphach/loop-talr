from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(slots=True)
class STTResult:
    """Result from offline speech-to-text transcription."""

    text: str
    language: str
    duration_sec: float
    model: str


class STTProvider(Protocol):
    """Swappable speech-to-text interface for offline voice input."""

    model_size: str

    def is_available(self) -> bool: ...

    async def transcribe(self, audio_path: Path, *, language: str = "vi") -> STTResult: ...

    def unload(self) -> None: ...
