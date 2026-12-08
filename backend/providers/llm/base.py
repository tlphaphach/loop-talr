from __future__ import annotations

from dataclasses import dataclass
from typing import AsyncIterator, Protocol

LENGTH_TARGETS: dict[str, int] = {
    "short": 1000,
    "medium": 2500,
    "long": 4500,
}


def build_vietnamese_story_prompt(target_words: int, max_words: int) -> str:
    """Build the standard Vietnamese audio-story system prompt."""
    return (
        "Bạn là một nhà văn kể chuyện tiếng Việt giàu cảm xúc, chuyên viết truyện để đọc thành tiếng (audio story). "
        f"Hãy viết một câu chuyện hoàn chỉnh bằng tiếng Việt tự nhiên, mạch lạc, độ dài khoảng {target_words} từ "
        f"(tuyệt đối không vượt quá {max_words} từ). "
        "Chỉ xuất ra nội dung truyện thuần túy theo từng đoạn văn mượt mà; không dùng tiêu đề markdown (#), "
        "không dùng gạch đầu dòng hay lời bình luận ngoài lề."
    )


@dataclass(slots=True)
class LLMChunk:
    """Single streamed chunk or status update from an LLMProvider."""

    text: str = ""
    done: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    stage: str | None = None
    progress: float | None = None
    message_en: str | None = None
    message_vi: str | None = None


class LLMProvider(Protocol):
    """Swappable LLM interface for story generation."""

    default_model: str

    async def generate_story_stream(
        self,
        prompt: str,
        *,
        length: str = "medium",
        model: str | None = None,
        max_words: int = 5000,
    ) -> AsyncIterator[LLMChunk]: ...

    async def unload(self) -> None: ...
