from __future__ import annotations

import inspect
import json
import re
from dataclasses import dataclass
from typing import Any, AsyncIterator, Callable, Protocol

from backend.providers.llm.repetition import SentenceStreamGuard, normalize_text, strip_markdown_artifacts

LENGTH_TARGETS: dict[str, int] = {
    "short": 1000,
    "medium": 2500,
    "long": 4500,
}

BEAT_COUNTS: dict[str, int] = {
    "short": 3,
    "medium": 6,
    "long": 10,
}

LENGTH_MIN_RATIO = 0.85
BEAT_MIN_RATIO = 0.78
MAX_BEAT_EXPANSIONS = 2
MAX_CONTINUATION_PASSES = 6
SCENE_TAIL_WORDS = 220
EXPANSION_TAIL_WORDS = 180
OVERLAP_RETRY_THRESHOLD = 0.35
TIER2_CHAPTER_THRESHOLD_WORDS = 8000

_LIST_ITEM_RE = re.compile(
    r"^\s*(?:\d+\s*[.):\-]|[-*•]|(?:Cảnh|Phần|Đoạn|Chương|Scene|Chapter)\s*\d+\s*[:.\-–—])\s*(.+)$",
    re.IGNORECASE,
)

_VIETNAMESE_ONLY_RULE = (
    "Viết 100% bằng tiếng Việt thuần túy; tuyệt đối KHÔNG dùng chữ Hán/Trung Quốc hay chen từ tiếng Anh."
)


@dataclass(frozen=True, slots=True)
class SamplingConfig:
    """Sampling and anti-repetition parameters forwarded to LLM providers."""

    temperature: float = 0.65
    top_p: float = 0.9
    min_p: float = 0.08
    repeat_penalty: float = 1.04
    repeat_last_n: int = 256
    presence_penalty: float = 0.0
    frequency_penalty: float = 0.0
    dry_multiplier: float = 0.8
    dry_base: float = 1.75
    dry_allowed_length: int = 3
    dry_penalty_last_n: int = 512
    enable_thinking: bool = False
    json_mode: bool = False

    @classmethod
    def for_json(cls) -> SamplingConfig:
        """Preset tuned for compact structured JSON extraction/critique."""
        return cls(
            temperature=0.2,
            top_p=0.9,
            min_p=0.05,
            repeat_penalty=1.02,
            repeat_last_n=128,
            presence_penalty=0.0,
            frequency_penalty=0.0,
            dry_multiplier=0.0,
            dry_base=1.75,
            dry_allowed_length=3,
            dry_penalty_last_n=128,
            enable_thinking=False,
            json_mode=True,
        )

    @classmethod
    def for_outline(cls) -> SamplingConfig:
        """Preset tuned for concise, structured outline planning."""
        return cls(
            temperature=0.5,
            top_p=0.9,
            min_p=0.08,
            repeat_penalty=1.04,
            repeat_last_n=256,
            presence_penalty=0.0,
            frequency_penalty=0.0,
            dry_multiplier=0.5,
            dry_base=1.75,
            dry_allowed_length=3,
            dry_penalty_last_n=256,
            enable_thinking=False,
        )

    @classmethod
    def for_scene(cls) -> SamplingConfig:
        """Preset tuned for creative Vietnamese prose without phrase loops."""
        return cls()

    @classmethod
    def for_retry(cls) -> SamplingConfig:
        """Escalated anti-repetition preset when a scene overlaps, loops, or drifts language."""
        return cls(
            temperature=0.72,
            top_p=0.9,
            min_p=0.10,
            repeat_penalty=1.06,
            repeat_last_n=256,
            presence_penalty=0.0,
            frequency_penalty=0.0,
            dry_multiplier=1.0,
            dry_base=1.75,
            dry_allowed_length=3,
            dry_penalty_last_n=512,
            enable_thinking=False,
        )


@dataclass(slots=True)
class OutlineBeat:
    """Single planned scene/beat in a story outline."""

    index: int
    summary: str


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
    outline: list[dict[str, Any]] | None = None
    active_beat: int | None = None
    narrative_bridge: str | None = None
    scene_replace_index: int | None = None
    scene_replace_text: str | None = None
    metadata: dict[str, Any] | None = None


StreamOnceFn = Callable[..., AsyncIterator[LLMChunk]]


def resolve_target_words(length: str, target_words: int | None, max_words: int) -> int:
    """Resolve target story word count from explicit target_words or length preset."""
    base = max(300, int(target_words)) if target_words is not None else LENGTH_TARGETS.get(length, LENGTH_TARGETS["medium"])
    return min(max_words, base) if max_words > 0 else base


def compute_beat_count(target_words: int) -> int:
    """Compute flat scene beat count for stories up to 8,000 words."""
    if target_words <= 2500:
        return max(3, min(6, round(target_words / 450)))
    return max(6, min(16, round(target_words / 500)))


def build_vietnamese_story_prompt(target_words: int, max_words: int) -> str:
    """Build the standard Vietnamese audio-story system prompt."""
    cap_clause = f" (tuyệt đối không vượt quá {max_words} từ)" if max_words > 0 else ""
    return (
        "Bạn là một nhà văn kể chuyện tiếng Việt giàu cảm xúc, chuyên viết truyện để đọc thành tiếng (audio story). "
        f"Hãy viết một câu chuyện dài, chi tiết, giàu hình ảnh và đối thoại tự nhiên bằng tiếng Việt, "
        f"độ dài khoảng {target_words} từ{cap_clause}. "
        f"{_VIETNAMESE_ONLY_RULE} "
        "Phát triển cốt truyện sâu sắc theo từng cảnh, miêu tả cảm xúc, bối cảnh và lời thoại thay vì tóm tắt nhanh. "
        "Chỉ xuất ra nội dung truyện thuần túy theo từng đoạn văn mượt mà; không dùng tiêu đề markdown (#), "
        "không dùng gạch đầu dòng hay lời bình luận ngoài lề."
    )


def build_outline_messages(
    prompt: str,
    beat_count: int,
    target_words: int,
    *,
    style_lock: str = "",
) -> list[dict[str, str]]:
    """Build messages for Pass 0 structured Vietnamese story outline planning."""
    lock_clause = f" {style_lock}" if style_lock else ""
    system_msg = (
        "Bạn là biên kịch và nhà văn kể chuyện tiếng Việt chuyên nghiệp. "
        f"Hãy lập dàn ý gồm đúng {beat_count} cảnh (từ 1. đến {beat_count}.) cho câu chuyện dài khoảng {target_words} từ. "
        "Mỗi cảnh là một bước tiến rõ ràng của cốt truyện (mở đầu & bối cảnh -> biến cố khởi đầu -> thử thách tăng dần -> cao trào -> kết thúc trọn vẹn), "
        "viết ngắn gọn 1-2 câu nêu rõ sự kiện và hành động cụ thể, không lặp lại ý giữa các cảnh. "
        f"{_VIETNAMESE_ONLY_RULE}{lock_clause} "
        f"Chỉ xuất ra danh sách đánh số từ 1. đến {beat_count}., không dùng tiêu đề markdown (#), không viết lời dẫn."
    )
    user_msg = f"Ý tưởng câu chuyện: {prompt}\n\nHãy lập dàn ý {beat_count} cảnh:"
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def build_chapter_outline_messages(
    prompt: str,
    chapter_count: int,
    target_words: int,
    *,
    style_lock: str = "",
) -> list[dict[str, str]]:
    """Build messages for Tier-1 chapter outline planning on >8,000-word stories."""
    lock_clause = f" {style_lock}" if style_lock else ""
    system_msg = (
        "Bạn là biên kịch và tiểu thuyết gia tiếng Việt chuyên nghiệp. "
        f"Hãy lập cấu trúc gồm đúng {chapter_count} chương (từ 1. đến {chapter_count}.) cho tác phẩm dài khoảng {target_words} từ. "
        "Mỗi chương là một chặng lớn rõ rệt của cốt truyện, viết ngắn gọn 1-2 câu nêu mục tiêu, xung đột chính và bước chuyển cho chương sau. "
        f"{_VIETNAMESE_ONLY_RULE}{lock_clause} "
        f"Chỉ xuất ra danh sách đánh số từ 1. đến {chapter_count}., không dùng tiêu đề markdown (#), không viết lời dẫn."
    )
    user_msg = f"Ý tưởng câu chuyện: {prompt}\n\nHãy lập dàn ý {chapter_count} chương:"
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def build_chapter_scenes_messages(
    prompt: str,
    chapters: list[OutlineBeat],
    chapter_index: int,
    scenes_per_chapter: int,
    chapter_target_words: int,
    *,
    style_lock: str = "",
) -> list[dict[str, str]]:
    """Build messages for just-in-time Tier-2 scene planning inside a single chapter."""
    current_ch = chapters[chapter_index - 1]
    chapter_lines = [
        f"{c.index}. {c.summary}{' ← [TRIỂN KHAI CHƯƠNG NÀY]' if c.index == chapter_index else ''}"
        for c in chapters
    ]
    lock_clause = f" {style_lock}" if style_lock else ""
    system_msg = (
        "Bạn là biên kịch và nhà văn kể chuyện tiếng Việt chuyên nghiệp. "
        f"Hãy chia Chương {chapter_index}/{len(chapters)} (khoảng {chapter_target_words} từ) thành đúng {scenes_per_chapter} cảnh chi tiết (từ 1. đến {scenes_per_chapter}.). "
        "Mỗi cảnh viết 1-2 câu rõ sự kiện, hành động và tiến triển tâm lý, không lặp lại cảnh trước. "
        f"{_VIETNAMESE_ONLY_RULE}{lock_clause} "
        f"Chỉ xuất ra danh sách đánh số từ 1. đến {scenes_per_chapter}., không dùng tiêu đề markdown (#)."
    )
    user_msg = (
        f"Ý tưởng gốc: {prompt}\n\n"
        f"Tổng quan các chương:\n{chr(10).join(chapter_lines)}\n\n"
        f"Trọng tâm Chương {chapter_index}: {current_ch.summary}\n\n"
        f"Hãy lập dàn ý {scenes_per_chapter} cảnh cho Chương {chapter_index}:"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def _fallback_outline(expected_beats: int, original_prompt: str) -> list[OutlineBeat]:
    """Deterministic fallback outline when a small model fails to emit structured beats."""
    topic = original_prompt.strip().rstrip(".!?")
    templates = [
        f"Giới thiệu bối cảnh và nhân vật chính gắn với ý tưởng: {topic}.",
        "Một biến cố bất ngờ xảy ra buộc nhân vật phải đưa ra lựa chọn và lên đường.",
        "Nhân vật bắt đầu hành trình, quan sát thế giới xung quanh và gặp người đồng hành đầu tiên.",
        "Manh mối hoặc thử thách đầu tiên xuất hiện, hé lộ quy mô thực sự của câu chuyện.",
        "Mâu thuẫn nội tâm và trở ngại bên ngoài gia tăng khiến nhân vật phải thay đổi kế hoạch.",
        "Một bước ngoặt quan trọng xảy ra khi bí mật ẩn giấu dần lộ diện.",
        "Nhân vật rơi vào tình thế khó khăn nhất, đối mặt với nghi ngờ và mất mát.",
        "Nhờ bài học và sự đồng lòng, nhân vật tìm ra hướng đi mới để đứng dậy.",
        "Cao trào quyết định diễn ra, nơi mọi nút thắt được đối diện trực tiếp.",
        "Cái kết trọn vẹn và giàu cảm xúc khép lại hành trình của nhân vật.",
    ]
    if expected_beats <= 3:
        chosen = [templates[0], templates[4], templates[9]]
    elif expected_beats == 6:
        chosen = [templates[0], templates[1], templates[3], templates[5], templates[8], templates[9]]
    else:
        chosen = templates[:expected_beats]
        while len(chosen) < expected_beats:
            chosen.append(templates[-1])
    return [OutlineBeat(index=i + 1, summary=s) for i, s in enumerate(chosen[:expected_beats])]


def parse_story_outline(raw_text: str, expected_beats: int, original_prompt: str) -> list[OutlineBeat]:
    """Parse numbered/bulleted or JSON outline beats with a deterministic fallback."""
    expected = max(2, expected_beats)
    candidates: list[str] = []

    stripped = raw_text.strip()
    if "[" in stripped and "]" in stripped:
        start = stripped.find("[")
        end = stripped.rfind("]") + 1
        try:
            parsed = json.loads(stripped[start:end])
            if isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, str):
                        candidates.append(item)
                    elif isinstance(item, dict):
                        text_val = item.get("summary") or item.get("description") or item.get("text") or ""
                        if isinstance(text_val, str):
                            candidates.append(text_val)
        except json.JSONDecodeError:
            candidates = []

    if not candidates:
        for line in raw_text.splitlines():
            match = _LIST_ITEM_RE.match(line)
            if match:
                candidates.append(match.group(1))

    beats: list[OutlineBeat] = []
    seen_norm: set[str] = set()
    for raw_item in candidates:
        cleaned = strip_markdown_artifacts(raw_item)
        if len(cleaned) < 8:
            continue
        norm = normalize_text(cleaned)
        if not norm or norm in seen_norm:
            continue
        seen_norm.add(norm)
        beats.append(OutlineBeat(index=len(beats) + 1, summary=cleaned))
        if len(beats) >= expected:
            break

    if len(beats) < 2:
        return _fallback_outline(expected, original_prompt)

    return beats


def _format_outline_window(beats: list[OutlineBeat], active_index: int, marker_label: str) -> str:
    """Format a compact outline window around the active beat to keep prompts under 8K."""
    if len(beats) <= 12:
        selected = beats
    else:
        head = beats[:2]
        tail_start = max(2, active_index - 5)
        tail_end = min(len(beats), active_index + 5)
        selected = head + [b for b in beats[tail_start:tail_end] if b not in head]

    lines = []
    for b in selected:
        marker = f" ← [{marker_label}]" if b.index == active_index else ""
        lines.append(f"{b.index}. {b.summary}{marker}")
    return "\n".join(lines)


def build_scene_messages(
    original_prompt: str,
    beats: list[OutlineBeat],
    beat_index: int,
    previous_text: str,
    beat_target_words: int,
    *,
    total_beats: int | None = None,
) -> list[dict[str, str]]:
    """Build messages for writing a single beat with full outline + compact tail context."""
    resolved_total = total_beats if total_beats is not None else len(beats)
    current_beat = beats[beat_index - 1]
    outline_block = _format_outline_window(beats, beat_index, "VIẾT PHẦN NÀY")

    if beat_index == resolved_total:
        ending_rule = (
            "Đây là cảnh CUỐI CÙNG: hãy giải quyết trọn vẹn mọi nút thắt và đưa câu chuyện đến một cái kết sâu sắc, giàu cảm xúc."
        )
    else:
        ending_rule = (
            f"Đây là cảnh {beat_index}/{resolved_total}: CHƯA kết thúc câu chuyện; hãy dừng lại tự nhiên để mở đường cho cảnh tiếp theo."
        )

    system_msg = (
        "Bạn là nhà văn kể chuyện tiếng Việt chuyên nghiệp, viết truyện để đọc thành tiếng (audio story). "
        f"Nhiệm vụ của bạn là viết DUY NHẤT Cảnh {beat_index}/{resolved_total} (khoảng {beat_target_words} từ) với miêu tả sinh động, cảm xúc và đối thoại tự nhiên. "
        f"{ending_rule} "
        f"{_VIETNAMESE_ONLY_RULE} "
        "Tuyệt đối KHÔNG lặp lại sự kiện hay câu văn đã viết ở các cảnh trước. "
        "Chỉ xuất ra văn xuôi thuần túy; không dùng tiêu đề markdown (#), không ghi nhãn 'Cảnh 1:', không dùng gạch đầu dòng."
    )

    tail_section = ""
    if beat_index > 1 and previous_text.strip():
        words = previous_text.split()
        tail_words = words[-SCENE_TAIL_WORDS:] if len(words) > SCENE_TAIL_WORDS else words
        tail_section = f"\n\nĐoạn cuối cảnh trước để nối mạch văn:\n{' '.join(tail_words)}"

    user_msg = (
        f"Ý tưởng gốc: {original_prompt}\n\n"
        f"Dàn ý toàn truyện:\n{outline_block}\n\n"
        f"Trọng tâm cần viết ngay bây giờ (Cảnh {beat_index}): {current_beat.summary}"
        f"{tail_section}\n\n"
        f"Hãy viết Cảnh {beat_index} liền mạch ngay sau đoạn trên:"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def build_beat_expansion_messages(
    original_prompt: str,
    beats: list[OutlineBeat],
    beat_index: int,
    current_scene_text: str,
    scene_words: int,
    beat_target_words: int,
    *,
    total_beats: int | None = None,
    style_lock: str = "",
) -> list[dict[str, str]]:
    """Build messages to deepen an under-length scene without jumping ahead or repeating."""
    resolved_total = total_beats if total_beats is not None else len(beats)
    current_beat = beats[beat_index - 1]
    needed = max(150, beat_target_words - scene_words)
    outline_block = _format_outline_window(beats, beat_index, "ĐANG VIẾT SÂU PHẦN NÀY")

    words = current_scene_text.split()
    tail_words = words[-EXPANSION_TAIL_WORDS:] if len(words) > EXPANSION_TAIL_WORDS else words

    boundary_rule = (
        "CHƯA nhảy sang cảnh tiếp theo; hãy giữ nguyên bối cảnh của cảnh này để đào sâu diễn biến."
        if beat_index < resolved_total
        else "Hãy đào sâu cảm xúc và đưa cảnh cuối cùng này đến một cái kết thật trọn vẹn."
    )
    lock_clause = f" {style_lock}" if style_lock else ""

    system_msg = (
        "Bạn là nhà văn kể chuyện tiếng Việt chuyên nghiệp. "
        f"Cảnh {beat_index}/{resolved_total} hiện mới đạt {scene_words} từ trên mục tiêu {beat_target_words} từ. "
        f"Hãy viết tiếp khoảng {needed} từ nữa NGAY TRONG Cảnh {beat_index} bằng cách bổ sung đối thoại tự nhiên, "
        "chi tiết giác quan (âm thanh, ánh sáng, không khí), suy nghĩ nội tâm và hành động cụ thể của nhân vật. "
        f"{boundary_rule} "
        f"{_VIETNAMESE_ONLY_RULE}{lock_clause} "
        "Tuyệt đối KHÔNG lặp lại câu hay ý vừa viết ở đoạn trước. "
        "Chỉ xuất ra văn xuôi thuần túy; không dùng tiêu đề markdown (#), không ghi nhãn cảnh."
    )
    user_msg = (
        f"Ý tưởng gốc: {original_prompt}\n\n"
        f"Dàn ý toàn truyện:\n{outline_block}\n\n"
        f"Trọng tâm Cảnh {beat_index}: {current_beat.summary}\n\n"
        f"Đoạn vừa viết trong cảnh này:\n{' '.join(tail_words)}\n\n"
        f"Hãy viết tiếp để làm sâu sắc Cảnh {beat_index} ngay từ mạch văn trên:"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


async def _invoke_stream_once(
    stream_once_fn: StreamOnceFn,
    messages: list[dict[str, str]],
    max_tokens: int,
    sampling: SamplingConfig,
) -> AsyncIterator[LLMChunk]:
    """Invoke stream_once_fn supporting both 3-arg (with SamplingConfig) and legacy 2-arg signatures."""
    sig = inspect.signature(stream_once_fn)
    params = list(sig.parameters.values())
    accepts_sampling = len(params) >= 3 or any(
        p.kind == inspect.Parameter.VAR_POSITIONAL for p in params
    )
    stream = stream_once_fn(messages, max_tokens, sampling) if accepts_sampling else stream_once_fn(messages, max_tokens)
    async for chunk in stream:
        yield chunk


def _trim_to_word_cap(text: str, remaining_words: int | None) -> tuple[str, int]:
    words = text.split()
    if remaining_words is None or len(words) <= remaining_words:
        return text, len(words)
    return " ".join(words[:remaining_words]), remaining_words


async def stream_outline_guided_story(
    prompt: str,
    *,
    length: str,
    model_name: str,
    max_words: int,
    stream_once_fn: StreamOnceFn,
    target_words: int | None = None,
    memory_store: Any | None = None,
    resume_from_scene: int | None = None,
) -> AsyncIterator[LLMChunk]:
    """Generate a structured outline first, then stream scene-by-scene with repetition guardrails and optional Story Harness."""
    resolved_target = resolve_target_words(length, target_words, max_words)
    effective_cap: int | None = max_words if max_words > 0 else None

    total_prompt_tokens = 0
    total_completion_tokens = 0

    all_beats: list[OutlineBeat] = []
    chapters: list[OutlineBeat] = []
    scenes_per_chapter = 0
    total_beats_planned = 0

    guard = SentenceStreamGuard()
    accumulated_parts: list[str] = []
    total_words = 0
    beats_written = 0
    beat_retries = 0
    scene_expansions = 0
    continuity_checks = 0
    continuity_retries = 0
    state_warnings = 0

    bible: Any = None
    world_state: Any = None
    recent_summaries: list[str] = []
    resumed_mode = False
    style_lock = ""

    if memory_store is not None:
        from backend.providers.llm.harness import (
            ContextAssembler,
            StoryBible,
            WorldState,
            WorldStateReducer,
            build_continuity_critique_messages,
            build_delta_extraction_messages,
            build_premise_analysis_messages,
            format_pov_and_cast_lock,
            parse_continuity_result,
            parse_scene_delta,
            parse_story_bible,
            run_deterministic_checks,
            should_run_llm_critique,
        )

        if resume_from_scene is not None and resume_from_scene >= 1:
            loaded = await memory_store.load_bible()
            if loaded is not None:
                loaded_bible, loaded_outline = loaded
                if loaded_outline:
                    checkpoints = await memory_store.list_checkpoints()
                    prior_cps = [cp for cp in checkpoints if int(cp["scene_index"]) < resume_from_scene]
                    await memory_store.rollback_from(resume_from_scene)

                    bible = loaded_bible
                    all_beats = loaded_outline
                    total_beats_planned = len(all_beats)
                    resumed_mode = True

                    if prior_cps:
                        world_state = WorldState.model_validate(prior_cps[-1]["world_state"])
                        recent_summaries = [str(cp.get("scene_summary") or "") for cp in prior_cps[-3:] if cp.get("scene_summary")]
                        prefix_text = "\n\n".join(str(cp["scene_text"]) for cp in prior_cps if cp.get("scene_text"))
                        if prefix_text:
                            accumulated_parts.append(prefix_text)
                            total_words = len(prefix_text.split())
                            beats_written = len(prior_cps)
                            for cp in prior_cps:
                                for s in str(cp.get("scene_text") or "").split("."):
                                    guard.feed(s + ".")
                                guard.commit_scene()
                            yield LLMChunk(text=prefix_text, model=model_name)
                    else:
                        world_state = WorldStateReducer.initialize_state(bible)

                    yield LLMChunk(
                        outline=[{"index": b.index, "summary": b.summary} for b in all_beats],
                        narrative_bridge=bible.narrative_bridge or None,
                        model=model_name,
                    )

        if not resumed_mode:
            yield LLMChunk(
                stage="analyzing_premise",
                progress=7.0,
                message_en="Analyzing story premise & rules...",
                message_vi="Đang phân tích bối cảnh & luật truyện...",
                model=model_name,
            )
            premise_parts: list[str] = []
            async for chunk in _invoke_stream_once(
                stream_once_fn,
                build_premise_analysis_messages(prompt),
                512,
                SamplingConfig.for_json(),
            ):
                if chunk.text:
                    premise_parts.append(chunk.text)
                if chunk.done:
                    total_prompt_tokens += chunk.prompt_tokens
                    total_completion_tokens += chunk.completion_tokens

            bible = parse_story_bible("".join(premise_parts), prompt)
            world_state = WorldStateReducer.initialize_state(bible)
        if bible is not None:
            style_lock = format_pov_and_cast_lock(bible)

    if not resumed_mode:
        # Pass 0: Outline planning (flat for <=8k words, 2-tier chapters -> scenes for >8k words)
        yield LLMChunk(
            stage="planning_outline",
            progress=10.0,
            message_en="Planning story outline...",
            message_vi="Đang lập dàn ý câu chuyện...",
            model=model_name,
        )

        if resolved_target > TIER2_CHAPTER_THRESHOLD_WORDS:
            chapter_count = max(3, round(resolved_target / 2500))
            scenes_per_chapter = max(4, min(6, round((resolved_target / chapter_count) / 500)))
            total_beats_planned = chapter_count * scenes_per_chapter

            chapter_parts: list[str] = []
            async for chunk in _invoke_stream_once(
                stream_once_fn,
                build_chapter_outline_messages(prompt, chapter_count, resolved_target, style_lock=style_lock),
                768,
                SamplingConfig.for_outline(),
            ):
                if chunk.text:
                    chapter_parts.append(chunk.text)
                if chunk.done:
                    total_prompt_tokens += chunk.prompt_tokens
                    total_completion_tokens += chunk.completion_tokens

            chapters = parse_story_outline("".join(chapter_parts), chapter_count, prompt)
            total_beats_planned = len(chapters) * scenes_per_chapter
        else:
            flat_beat_count = (
                BEAT_COUNTS[length]
                if target_words is None and length in BEAT_COUNTS
                else compute_beat_count(resolved_target)
            )
            outline_parts: list[str] = []
            async for chunk in _invoke_stream_once(
                stream_once_fn,
                build_outline_messages(prompt, flat_beat_count, resolved_target, style_lock=style_lock),
                768,
                SamplingConfig.for_outline(),
            ):
                if chunk.text:
                    outline_parts.append(chunk.text)
                if chunk.done:
                    total_prompt_tokens += chunk.prompt_tokens
                    total_completion_tokens += chunk.completion_tokens

            all_beats = parse_story_outline("".join(outline_parts), flat_beat_count, prompt)
            total_beats_planned = len(all_beats)
            if memory_store is not None and bible is not None:
                await memory_store.save_bible(bible, all_beats)
            yield LLMChunk(
                outline=[{"index": b.index, "summary": b.summary} for b in all_beats],
                narrative_bridge=(bible.narrative_bridge or None) if bible is not None else None,
                model=model_name,
            )

    async def _collect_json_call(messages: list[dict[str, str]], max_toks: int) -> str:
        nonlocal total_prompt_tokens, total_completion_tokens
        parts: list[str] = []
        async for ch_item in _invoke_stream_once(stream_once_fn, messages, max_toks, SamplingConfig.for_json()):
            if ch_item.text:
                parts.append(ch_item.text)
            if ch_item.done:
                total_prompt_tokens += ch_item.prompt_tokens
                total_completion_tokens += ch_item.completion_tokens
        return "".join(parts)

    async def _stream_beat(beat: OutlineBeat) -> AsyncIterator[LLMChunk]:
        nonlocal total_prompt_tokens, total_completion_tokens, total_words
        nonlocal beats_written, beat_retries, scene_expansions
        nonlocal world_state, continuity_checks, continuity_retries, state_warnings

        remaining_beats = max(1, total_beats_planned - (beat.index - 1))
        remaining_target = max(250, resolved_target - total_words)
        dynamic_beat_target = max(300, min(650, remaining_target // remaining_beats))
        if effective_cap is not None:
            dynamic_beat_target = min(effective_cap - total_words, dynamic_beat_target)

        pct = round(15.0 + ((beat.index - 1) / max(1, total_beats_planned)) * 75.0, 1)
        yield LLMChunk(
            stage="writing_scene",
            progress=pct,
            active_beat=beat.index,
            message_en=f"Writing scene {beat.index}/{total_beats_planned}...",
            message_vi=f"Đang viết cảnh {beat.index}/{total_beats_planned}...",
            model=model_name,
        )

        previous_text = "".join(accumulated_parts)
        recalled_summaries: list[str] = []
        if memory_store is not None and bible is not None and world_state is not None:
            recalled_rows = await memory_store.recall_relevant(
                beat.summary.split(),
                before_scene=beat.index,
                limit=3,
            )
            recalled_summaries = [
                f"Cảnh {r['scene_index']}: {r['scene_summary']}"
                for r in recalled_rows
                if r.get("scene_summary")
            ]
            scene_messages = ContextAssembler.assemble_scene_messages(
                original_prompt=prompt,
                bible=bible,
                state=world_state,
                beats=all_beats,
                beat_index=beat.index,
                previous_text=previous_text,
                recent_summaries=recent_summaries,
                recalled_summaries=recalled_summaries,
                beat_target_words=dynamic_beat_target,
                total_beats=total_beats_planned,
            )
        else:
            scene_messages = build_scene_messages(
                prompt,
                all_beats,
                beat.index,
                previous_text,
                dynamic_beat_target,
                total_beats=total_beats_planned,
            )
        scene_max_tokens = min(2048, max(700, int(dynamic_beat_target * 2.5)))

        accepted_scene_chunks: list[str] = []
        scene_words = 0

        def _hit_word_cap() -> bool:
            return effective_cap is not None and total_words >= effective_cap

        async def _run_scene_pass(msgs: list[dict[str, str]], *, emit_live: bool) -> AsyncIterator[LLMChunk]:
            nonlocal beat_retries, total_words, scene_words, total_prompt_tokens, total_completion_tokens
            for attempt in (0, 1):
                if attempt == 1 and emit_live:
                    yield LLMChunk(
                        stage="retrying_scene",
                        progress=pct,
                        active_beat=beat.index,
                        message_en=f"Refining scene {beat.index}/{total_beats_planned} to avoid repetition...",
                        message_vi=f"Đang viết lại cảnh {beat.index}/{total_beats_planned} để tránh lặp hoặc lạc ngôn ngữ...",
                        model=model_name,
                    )

                sampling = SamplingConfig.for_scene() if attempt == 0 else SamplingConfig.for_retry()
                opening_buffer: list[str] = []
                opening_words = 0
                flushed_opening = False
                need_retry = False
                scene_has_emitted = False

                def _emit_sentence(sentence_text: str, *, paragraph_break: bool = False) -> tuple[str | None, bool]:
                    nonlocal total_words, scene_has_emitted, scene_words
                    remaining = (effective_cap - total_words) if effective_cap is not None else None
                    if remaining is not None and remaining <= 0:
                        return None, True

                    if (not scene_has_emitted and accumulated_parts) or paragraph_break:
                        prefix = "\n\n"
                    else:
                        prefix = " " if scene_has_emitted else ""

                    trimmed, added = _trim_to_word_cap(sentence_text, remaining)
                    if added <= 0:
                        return None, True
                    out = f"{prefix}{trimmed}"
                    accumulated_parts.append(out)
                    accepted_scene_chunks.append(trimmed)
                    total_words += added
                    scene_words += added
                    scene_has_emitted = True
                    return out, _hit_word_cap()

                async for chunk in _invoke_stream_once(stream_once_fn, msgs, scene_max_tokens, sampling):
                    if chunk.done:
                        total_prompt_tokens += chunk.prompt_tokens
                        total_completion_tokens += chunk.completion_tokens

                    if not chunk.text:
                        continue

                    sentences = guard.feed(chunk.text)
                    for sentence in sentences:
                        if not flushed_opening:
                            opening_buffer.append(sentence)
                            opening_words += len(sentence.split())
                            if len(opening_buffer) >= 2 or opening_words >= 60:
                                if attempt == 0 and (
                                    guard.loop_detected
                                    or guard.cjk_detected
                                    or guard.current_scene_overlap_ratio() >= OVERLAP_RETRY_THRESHOLD
                                ):
                                    need_retry = True
                                    break
                                flushed_opening = True
                                for buffered_s in opening_buffer:
                                    emitted, hit_cap = _emit_sentence(buffered_s)
                                    if emitted and emit_live:
                                        yield LLMChunk(text=emitted, model=model_name)
                                    if hit_cap:
                                        break
                                opening_buffer.clear()
                        else:
                            emitted, hit_cap = _emit_sentence(sentence)
                            if emitted and emit_live:
                                yield LLMChunk(text=emitted, model=model_name)
                            if hit_cap:
                                break

                    if need_retry or guard.loop_detected or _hit_word_cap():
                        break

                if need_retry:
                    guard.reset_scene()
                    beat_retries += 1
                    continue

                if not guard.loop_detected and not _hit_word_cap():
                    for tail_s in guard.flush():
                        if not flushed_opening:
                            opening_buffer.append(tail_s)
                        else:
                            emitted, hit_cap = _emit_sentence(tail_s)
                            if emitted and emit_live:
                                yield LLMChunk(text=emitted, model=model_name)
                            if hit_cap:
                                break

                if not flushed_opening and opening_buffer:
                    if attempt == 0 and (
                        guard.loop_detected
                        or guard.cjk_detected
                        or guard.current_scene_overlap_ratio() >= OVERLAP_RETRY_THRESHOLD
                    ):
                        guard.reset_scene()
                        beat_retries += 1
                        continue
                    for buffered_s in opening_buffer:
                        emitted, hit_cap = _emit_sentence(buffered_s)
                        if emitted and emit_live:
                            yield LLMChunk(text=emitted, model=model_name)
                        if hit_cap:
                            break

                break

        async for out_c in _run_scene_pass(scene_messages, emit_live=True):
            yield out_c

        # Focused per-beat depth expansion if the scene fell short of its dynamic target
        exp_idx = 0
        while (
            exp_idx < MAX_BEAT_EXPANSIONS
            and not guard.loop_detected
            and accepted_scene_chunks
            and scene_words < int(dynamic_beat_target * BEAT_MIN_RATIO)
            and not _hit_word_cap()
            and total_words < int(resolved_target * 0.95)
        ):
            exp_idx += 1
            scene_expansions += 1
            yield LLMChunk(
                stage="writing_scene",
                progress=pct,
                active_beat=beat.index,
                message_en=f"Deepening scene {beat.index}/{total_beats_planned} ({total_words:,} / {resolved_target:,} words)...",
                message_vi=f"Đang viết sâu cảnh {beat.index}/{total_beats_planned} ({total_words:,} / {resolved_target:,} từ)...",
                model=model_name,
            )

            exp_messages = build_beat_expansion_messages(
                prompt,
                all_beats,
                beat.index,
                " ".join(accepted_scene_chunks),
                scene_words,
                dynamic_beat_target,
                total_beats=total_beats_planned,
                style_lock=style_lock,
            )
            exp_max_tokens = min(1536, max(500, int((dynamic_beat_target - scene_words) * 2.5)))
            exp_words_before = scene_words
            first_exp_sentence = True

            async for chunk in _invoke_stream_once(
                stream_once_fn,
                exp_messages,
                exp_max_tokens,
                SamplingConfig.for_scene(),
            ):
                if chunk.done:
                    total_prompt_tokens += chunk.prompt_tokens
                    total_completion_tokens += chunk.completion_tokens
                if not chunk.text:
                    continue
                for sentence in guard.feed(chunk.text):
                    remaining = (effective_cap - total_words) if effective_cap is not None else None
                    if remaining is not None and remaining <= 0:
                        break
                    prefix = "\n\n" if first_exp_sentence else " "
                    trimmed, added = _trim_to_word_cap(sentence, remaining)
                    if added <= 0:
                        break
                    out = f"{prefix}{trimmed}"
                    accumulated_parts.append(out)
                    accepted_scene_chunks.append(trimmed)
                    total_words += added
                    scene_words += added
                    first_exp_sentence = False
                    yield LLMChunk(text=out, model=model_name)
                    if _hit_word_cap():
                        break
                if guard.loop_detected or _hit_word_cap():
                    break

            if not guard.loop_detected and not _hit_word_cap():
                for tail_s in guard.flush():
                    remaining = (effective_cap - total_words) if effective_cap is not None else None
                    if remaining is not None and remaining <= 0:
                        break
                    prefix = "\n\n" if first_exp_sentence else " "
                    trimmed, added = _trim_to_word_cap(tail_s, remaining)
                    if added <= 0:
                        break
                    out = f"{prefix}{trimmed}"
                    accumulated_parts.append(out)
                    accepted_scene_chunks.append(trimmed)
                    total_words += added
                    scene_words += added
                    first_exp_sentence = False
                    yield LLMChunk(text=out, model=model_name)
                    if _hit_word_cap():
                        break

            if (scene_words - exp_words_before) < 30:
                break

        if accepted_scene_chunks and memory_store is not None and bible is not None and world_state is not None:
            scene_text = " ".join(accepted_scene_chunks).strip()
            det_issues = run_deterministic_checks(scene_text, world_state, bible)

            if should_run_llm_critique(beat.index, total_beats_planned, det_issues):
                continuity_checks += 1
                yield LLMChunk(
                    stage="checking_continuity",
                    progress=pct,
                    active_beat=beat.index,
                    message_en=f"Checking story continuity (scene {beat.index})...",
                    message_vi=f"Đang kiểm tra logic truyện (cảnh {beat.index})...",
                    model=model_name,
                )
                critique_raw = await _collect_json_call(
                    build_continuity_critique_messages(scene_text, beat.summary, world_state, bible),
                    192,
                )
                critique = parse_continuity_result(critique_raw)
                all_issues = [*det_issues, *(critique.issues if not critique.passed else [])]

                if all_issues and not _hit_word_cap():
                    continuity_retries += 1
                    yield LLMChunk(
                        stage="retrying_scene",
                        progress=pct,
                        active_beat=beat.index,
                        message_en=f"Fixing continuity in scene {beat.index}...",
                        message_vi=f"Đang sửa mạch logic ở cảnh {beat.index}...",
                        model=model_name,
                    )
                    # Rollback accumulated_parts to pre-scene state before rewriting
                    pre_scene_text = previous_text
                    accumulated_parts.clear()
                    if pre_scene_text:
                        accumulated_parts.append(pre_scene_text)
                    total_words = len(pre_scene_text.split()) if pre_scene_text else 0
                    accepted_scene_chunks.clear()
                    scene_words = 0
                    guard.reset_scene()

                    rewrite_msgs = ContextAssembler.assemble_scene_messages(
                        original_prompt=prompt,
                        bible=bible,
                        state=world_state,
                        beats=all_beats,
                        beat_index=beat.index,
                        previous_text=pre_scene_text,
                        recent_summaries=recent_summaries,
                        recalled_summaries=recalled_summaries,
                        beat_target_words=dynamic_beat_target,
                        total_beats=total_beats_planned,
                        continuity_feedback="; ".join(all_issues),
                    )
                    async for _ in _run_scene_pass(rewrite_msgs, emit_live=False):
                        pass

                    scene_text = " ".join(accepted_scene_chunks).strip()
                    yield LLMChunk(
                        scene_replace_index=beat.index,
                        scene_replace_text=scene_text,
                        text="",
                        model=model_name,
                    )

            yield LLMChunk(
                stage="updating_memory",
                progress=pct,
                active_beat=beat.index,
                message_en=f"Updating story memory (scene {beat.index})...",
                message_vi=f"Đang cập nhật trí nhớ truyện (cảnh {beat.index})...",
                model=model_name,
            )
            delta_raw = await _collect_json_call(
                build_delta_extraction_messages(scene_text, world_state, bible),
                256,
            )
            delta = parse_scene_delta(delta_raw, scene_text)
            next_state, warnings = WorldStateReducer.apply_delta(world_state, delta, bible, scene_text)
            state_warnings += len(warnings)
            world_state = next_state
            if delta.scene_summary:
                recent_summaries.append(delta.scene_summary)

            entities = list(
                dict.fromkeys(
                    [*(delta.entities_present or []), *(c.name for c in world_state.characters.values() if c.name in scene_text)]
                )
            )
            await memory_store.save_checkpoint(
                scene_index=beat.index,
                beat_summary=beat.summary,
                scene_text=scene_text,
                scene_summary=delta.scene_summary,
                entities=entities,
                world_state=world_state,
            )

        if accepted_scene_chunks:
            beats_written += 1
        guard.commit_scene()

    if chapters and not resumed_mode:
        chapter_target_words = max(1200, resolved_target // len(chapters))
        for ch in chapters:
            if effective_cap is not None and total_words >= effective_cap:
                break
            ch_pct = round(12.0 + ((ch.index - 1) / max(1, len(chapters))) * 75.0, 1)
            yield LLMChunk(
                stage="planning_chapter",
                progress=ch_pct,
                message_en=f"Planning chapter {ch.index}/{len(chapters)} scenes...",
                message_vi=f"Đang lập dàn ý chi tiết Chương {ch.index}/{len(chapters)}...",
                model=model_name,
            )

            ch_scene_parts: list[str] = []
            async for chunk in _invoke_stream_once(
                stream_once_fn,
                build_chapter_scenes_messages(
                    prompt,
                    chapters,
                    ch.index,
                    scenes_per_chapter,
                    chapter_target_words,
                    style_lock=style_lock,
                ),
                768,
                SamplingConfig.for_outline(),
            ):
                if chunk.text:
                    ch_scene_parts.append(chunk.text)
                if chunk.done:
                    total_prompt_tokens += chunk.prompt_tokens
                    total_completion_tokens += chunk.completion_tokens

            raw_ch_beats = parse_story_outline("".join(ch_scene_parts), scenes_per_chapter, ch.summary)
            new_beats: list[OutlineBeat] = []
            for rb in raw_ch_beats:
                global_beat = OutlineBeat(index=len(all_beats) + 1, summary=rb.summary)
                all_beats.append(global_beat)
                new_beats.append(global_beat)

            if memory_store is not None and bible is not None:
                await memory_store.save_bible(bible, all_beats)
            yield LLMChunk(
                outline=[{"index": b.index, "summary": b.summary} for b in all_beats],
                narrative_bridge=(bible.narrative_bridge or None) if bible is not None else None,
                model=model_name,
            )

            for beat in new_beats:
                if effective_cap is not None and total_words >= effective_cap:
                    break
                async for out_chunk in _stream_beat(beat):
                    yield out_chunk
    else:
        for beat in all_beats:
            if resumed_mode and resume_from_scene is not None and beat.index < resume_from_scene:
                continue
            if effective_cap is not None and total_words >= effective_cap:
                break
            async for out_chunk in _stream_beat(beat):
                yield out_chunk

    yield LLMChunk(
        done=True,
        prompt_tokens=total_prompt_tokens,
        completion_tokens=total_completion_tokens,
        model=model_name,
        metadata={
            "target_words": resolved_target,
            "chapters_planned": len(chapters),
            "beats_planned": len(all_beats),
            "beats_written": beats_written,
            "cjk_trims": guard.cjk_trimmed_count,
            "repetition_trims": guard.trimmed_count,
            "beat_retries": beat_retries,
            "scene_expansions": scene_expansions,
            "continuity_checks": continuity_checks,
            "continuity_retries": continuity_retries,
            "state_warnings": state_warnings,
            "narrative_bridge": bible.narrative_bridge if bible is not None else "",
        },
    )


# Backward-compatible alias
stream_with_length_enforcement = stream_outline_guided_story


class LLMProvider(Protocol):
    """Swappable LLM interface for story generation."""

    default_model: str

    async def generate_story_stream(
        self,
        prompt: str,
        *,
        length: str = "medium",
        target_words: int | None = None,
        model: str | None = None,
        max_words: int = 0,
        memory_store: Any | None = None,
        resume_from_scene: int | None = None,
    ) -> AsyncIterator[LLMChunk]: ...

    async def unload(self) -> None: ...
