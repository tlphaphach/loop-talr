from __future__ import annotations

from dataclasses import dataclass
from typing import AsyncIterator, Callable, Protocol

LENGTH_TARGETS: dict[str, int] = {
    "short": 1000,
    "medium": 2500,
    "long": 4500,
}

LENGTH_MIN_RATIO = 0.85
MAX_CONTINUATION_PASSES = 6


def build_vietnamese_story_prompt(target_words: int, max_words: int) -> str:
    """Build the standard Vietnamese audio-story system prompt."""
    return (
        "Bạn là một nhà văn kể chuyện tiếng Việt giàu cảm xúc, chuyên viết truyện để đọc thành tiếng (audio story). "
        f"Hãy viết một câu chuyện dài, chi tiết, giàu hình ảnh và đối thoại tự nhiên bằng tiếng Việt, "
        f"độ dài khoảng {target_words} từ (tuyệt đối không vượt quá {max_words} từ). "
        "Phát triển cốt truyện sâu sắc theo từng cảnh, miêu tả cảm xúc, bối cảnh và lời thoại thay vì tóm tắt nhanh. "
        "Chỉ xuất ra nội dung truyện thuần túy theo từng đoạn văn mượt mà; không dùng tiêu đề markdown (#), "
        "không dùng gạch đầu dòng hay lời bình luận ngoài lề."
    )


def build_continuation_messages(
    original_prompt: str,
    accumulated_text: str,
    current_words: int,
    target_words: int,
    max_words: int,
) -> list[dict[str, str]]:
    """Build sliding-window continuation messages so long stories fit cleanly in 8K context."""
    words = accumulated_text.split()
    tail_text = " ".join(words[-700:]) if len(words) > 700 else accumulated_text
    remaining = max(200, target_words - current_words)
    pass_target = min(remaining, 1000)

    if remaining <= 750:
        pacing_instruction = (
            f"Hãy viết tiếp khoảng {remaining} từ nữa để phát triển cao trào và đưa câu chuyện đến một cái kết trọn vẹn, "
            "giàu cảm xúc."
        )
    else:
        pacing_instruction = (
            f"Hãy viết tiếp khoảng {pass_target} từ nữa với các tình tiết, đối thoại và miêu tả chi tiết mới. "
            "CHƯA kết thúc câu chuyện ở đoạn này."
        )

    system_msg = (
        "Bạn là nhà văn kể chuyện tiếng Việt chuyên nghiệp. Nhiệm vụ của bạn là viết tiếp liền mạch "
        f"câu chuyện đang dang dở (hiện tại mới đạt {current_words} từ trên mục tiêu {target_words} từ, tối đa {max_words} từ). "
        f"{pacing_instruction} "
        "Không lặp lại nội dung đã viết, không dùng tiêu đề markdown (#), không viết lời dẫn hoặc bình luận."
    )
    user_msg = (
        f"Ý tưởng gốc: {original_prompt}\n\n"
        f"Đoạn cuối vừa viết:\n{tail_text}\n\n"
        "Hãy viết tiếp ngay từ mạch văn trên:"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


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


StreamOnceFn = Callable[[list[dict[str, str]], int], AsyncIterator[LLMChunk]]


async def stream_with_length_enforcement(
    prompt: str,
    *,
    length: str,
    model_name: str,
    max_words: int,
    stream_once_fn: StreamOnceFn,
) -> AsyncIterator[LLMChunk]:
    """Run initial generation and automatic continuation passes until >= 85% of target_words."""
    target_words = min(max_words, LENGTH_TARGETS.get(length, LENGTH_TARGETS["medium"]))
    min_target = min(max_words, int(target_words * LENGTH_MIN_RATIO))

    accumulated_parts: list[str] = []
    total_words = 0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    pass_idx = 0
    prev_added = 0

    while True:
        if pass_idx == 0:
            system_prompt = build_vietnamese_story_prompt(target_words, max_words)
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ]
            max_tokens = min(4096, max(1200, int(target_words * 2.2)))
        else:
            if total_words >= min_target or total_words >= max_words:
                break
            if pass_idx > MAX_CONTINUATION_PASSES or prev_added < 30:
                break
            pct = min(95.0, max(10.0, round((total_words / max(1, target_words)) * 95.0, 1)))
            yield LLMChunk(
                stage="expanding_story",
                progress=pct,
                message_en=f"Expanding story ({total_words:,} / {target_words:,} words)...",
                message_vi=f"Đang mở rộng câu chuyện ({total_words:,} / {target_words:,} từ)...",
                model=model_name,
            )
            full_text = "".join(accumulated_parts)
            if full_text and not full_text.endswith("\n"):
                accumulated_parts.append("\n\n")
                yield LLMChunk(text="\n\n", model=model_name)
            messages = build_continuation_messages(
                prompt,
                full_text,
                total_words,
                target_words,
                max_words,
            )
            remaining_words = max(200, target_words - total_words)
            max_tokens = min(3072, max(1000, int(min(remaining_words, 1200) * 2.2)))

        added_this_pass = 0
        hit_cap = False
        async for chunk in stream_once_fn(messages, max_tokens):
            if chunk.text:
                chunk_words = chunk.text.split()
                if total_words + len(chunk_words) >= max_words:
                    remaining = max(0, max_words - total_words)
                    if remaining > 0:
                        trimmed = " ".join(chunk_words[:remaining])
                        accumulated_parts.append(trimmed)
                        total_words += remaining
                        added_this_pass += remaining
                        yield LLMChunk(text=trimmed, model=model_name)
                    hit_cap = True
                else:
                    accumulated_parts.append(chunk.text)
                    total_words += len(chunk_words)
                    added_this_pass += len(chunk_words)
                    yield LLMChunk(text=chunk.text, model=model_name)
            if chunk.done:
                total_prompt_tokens += chunk.prompt_tokens
                total_completion_tokens += chunk.completion_tokens
            if hit_cap:
                break

        prev_added = added_this_pass
        pass_idx += 1
        if hit_cap:
            break

    yield LLMChunk(
        done=True,
        prompt_tokens=total_prompt_tokens,
        completion_tokens=total_completion_tokens,
        model=model_name,
    )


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
