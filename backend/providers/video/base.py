from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Protocol

ExportPreset = Literal["keep_original", "youtube_16_9", "tiktok_9_16"]


@dataclass
class VideoMetadata:
    width: int
    height: int
    duration_sec: float
    fps: float
    codec: str
    has_audio: bool
    file_size_bytes: int


@dataclass
class RenderResult:
    output_path: str
    duration_sec: float
    width: int
    height: int
    preset: str
    file_size_bytes: int
    loop_count: int
    used_preframe: bool
    duration_ms: int
    output_thumbnail_path: str | None = None
    effective_intro_sec: float = 0.0


ProgressCallback = Callable[[str, float, str, str, dict[str, Any] | None], None]


class VideoComposer(Protocol):
    def probe(self, video_path: Path) -> VideoMetadata: ...

    async def render(
        self,
        bg_path: Path,
        audio_path: Path,
        output_path: Path,
        tmp_dir: Path,
        preset: ExportPreset,
        audio_duration_sec: float,
        on_progress: ProgressCallback | None = None,
        cancel_event: Any = None,
        **kwargs: Any,
    ) -> RenderResult: ...
