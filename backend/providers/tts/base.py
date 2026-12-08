from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal


@dataclass
class TTSVoiceInfo:
    id: str
    label: str
    language: str = "vi"
    gender: str = "female"
    region: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TTSOptionSpec:
    key: str
    label_en: str
    label_vi: str
    type: Literal["boolean", "number"]
    default: Any
    min_value: float | None = None
    max_value: float | None = None
    step: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TTSEngineInfo:
    id: str
    name: str
    tagline_en: str
    tagline_vi: str
    status: Literal["ready", "coming_soon"]
    installed: bool
    model_cached: bool = False
    model_size_mb: float = 0.0
    supports_on_demand_download: bool = False
    voices: list[TTSVoiceInfo] = field(default_factory=list)
    options: list[TTSOptionSpec] = field(default_factory=list)
    install_hint_en: str | None = None
    install_hint_vi: str | None = None
    install_command: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "tagline_en": self.tagline_en,
            "tagline_vi": self.tagline_vi,
            "status": self.status,
            "installed": self.installed,
            "model_cached": self.model_cached,
            "model_size_mb": self.model_size_mb,
            "supports_on_demand_download": self.supports_on_demand_download,
            "voices": [v.to_dict() for v in self.voices],
            "options": [o.to_dict() for o in self.options],
            "install_hint_en": self.install_hint_en,
            "install_hint_vi": self.install_hint_vi,
            "install_command": self.install_command,
        }


class TTSProvider(ABC):
    """Abstract swappable TTS provider interface."""

    engine_id: str
    is_loaded: bool = False

    @abstractmethod
    def get_info(self) -> TTSEngineInfo:
        ...

    @abstractmethod
    def is_available(self) -> bool:
        ...

    def is_model_cached(self, voice: str | None = None) -> bool:
        return False

    async def ensure_model(
        self,
        voice: str | None = None,
        *,
        force_replace: bool = False,
        on_progress: Callable[[int, int, str], Any] | None = None,
    ) -> None:
        return None

    @abstractmethod
    def load(self, voice: str) -> None:
        ...

    @abstractmethod
    def unload(self) -> None:
        ...

    @abstractmethod
    def synthesize_chunk(
        self,
        text: str,
        output_wav: Path,
        voice: str,
        speed: float,
        options: dict[str, Any],
    ) -> float:
        """Synthesize a single text chunk to output_wav and return its duration in seconds."""
        ...
