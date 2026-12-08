from __future__ import annotations

from dataclasses import dataclass
from typing import AsyncIterator, Protocol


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
