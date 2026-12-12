from __future__ import annotations

import json
import re
from typing import Any

from backend.providers.llm.harness.models import (
    CharacterState,
    ContinuityResult,
    SceneDelta,
    StoryBible,
    WorldRules,
    WorldState,
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|\n+")


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    stripped = (raw_text or "").strip()
    if not stripped:
        return None
    if "{" in stripped and "}" in stripped:
        candidate = stripped[stripped.find("{") : stripped.rfind("}") + 1]
        try:
            parsed = json.loads(candidate)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def build_premise_analysis_messages(prompt: str) -> list[dict[str, str]]:
    """Build Pass 0a prompt to synthesize genre-adaptive StoryBible, WorldRules & NarrativeBridge."""
    system_msg = (
        "Bạn là kiến trúc sư cốt truyện tiếng Việt. Hãy phân tích ý tưởng truyện và trả về DUY NHẤT một JSON object hợp lệ (không giải thích thêm).\n"
        "Quy tắc ngôi kể: mặc định dùng 'third_person' (ngôi thứ ba) trừ khi người dùng yêu cầu rõ ngôi thứ nhất ('tôi'), "
        "và gán cố định đại từ nhân xưng tiếng Việt (pronoun) cho từng nhân vật chính (vd: 'anh', 'cô', 'ông', 'bà').\n"
        "Schema bắt buộc:\n"
        '{\n'
        '  "genre_mode": "mystery|fantasy_supernatural|horror|romance|slice_of_life|sci_fi|general",\n'
        '  "tone": "giọng văn ngắn gọn",\n'
        '  "world_rules": {\n'
        '    "narrative_pov": "third_person|first_person",\n'
        '    "pov_character": "tên nhân vật xưng tôi nếu first_person, ngược lại rỗng",\n'
        '    "allow_resurrection": false,\n'
        '    "strict_linear_timeline": true,\n'
        '    "unreliable_narrator": false,\n'
        '    "require_plot_threads": true\n'
        '  },\n'
        '  "immutable_facts": ["sự thật bất biến ngắn"],\n'
        '  "canonical_characters": [{"id": "ten_khong_dau", "name": "Tên", "pronoun": "anh|cô|ông|bà", "aliases": ["biệt danh"]}],\n'
        '  "narrative_bridge": "Nếu bối cảnh đầu và kết cục người dùng yêu cầu có mâu thuẫn, nêu rõ cơ chế bắc cầu hợp lý; nếu không mâu thuẫn thì để chuỗi rỗng"\n'
        "}"
    )
    user_msg = f"Ý tưởng truyện của người dùng:\n{prompt}\n\nXuất JSON StoryBible:"
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def parse_story_bible(raw_text: str, original_prompt: str) -> StoryBible:
    """Parse Pass 0a StoryBible JSON with deterministic fallback."""
    data = _extract_json_object(raw_text)
    if not data:
        return StoryBible(premise=original_prompt.strip())

    raw_rules = data.get("world_rules") if isinstance(data.get("world_rules"), dict) else {}
    genre_mode = str(data.get("genre_mode") or raw_rules.get("genre_mode") or "general").strip()
    raw_pov = str(raw_rules.get("narrative_pov") or data.get("narrative_pov") or "third_person").strip().lower()
    narrative_pov = "first_person" if raw_pov in {"first_person", "first", "1st", "ngoi_1"} else "third_person"
    pov_character = str(raw_rules.get("pov_character") or "").strip() if narrative_pov == "first_person" else ""
    rules = WorldRules(
        genre_mode=genre_mode,
        narrative_pov=narrative_pov,
        pov_character=pov_character,
        allow_resurrection=bool(raw_rules.get("allow_resurrection", False)),
        strict_linear_timeline=bool(raw_rules.get("strict_linear_timeline", True)),
        unreliable_narrator=bool(raw_rules.get("unreliable_narrator", False)),
        require_plot_threads=bool(raw_rules.get("require_plot_threads", True)),
    )

    chars: list[CharacterState] = []
    for item in data.get("canonical_characters") or []:
        if isinstance(item, dict) and item.get("name"):
            cid = str(item.get("id") or item["name"]).strip().lower().replace(" ", "_")
            pronoun = str(item.get("pronoun") or "").strip()
            aliases = [str(a).strip() for a in (item.get("aliases") or []) if str(a).strip()]
            chars.append(CharacterState(id=cid, name=str(item["name"]).strip(), pronoun=pronoun, aliases=aliases))

    imm_facts = [str(f).strip() for f in (data.get("immutable_facts") or []) if str(f).strip()]
    return StoryBible(
        premise=original_prompt.strip(),
        tone=str(data.get("tone") or "").strip(),
        world_rules=rules,
        immutable_facts=imm_facts[:8],
        canonical_characters=chars[:12],
        narrative_bridge=str(data.get("narrative_bridge") or "").strip(),
    )


def build_delta_extraction_messages(
    scene_text: str,
    state: WorldState,
    bible: StoryBible,
) -> list[dict[str, str]]:
    """Build single-pass post-scene summary and JSON Delta extraction prompt."""
    known_chars = ", ".join(f"{c.id} ({c.name})" for c in state.characters.values()) or "chưa có"
    open_threads = "; ".join(state.open_threads[:6]) or "không có"
    system_msg = (
        "Bạn là bộ trích xuất trạng thái truyện. Trả về DUY NHẤT 1 JSON object hợp lệ (tối đa 250 tokens).\n"
        "Quy tắc: mọi thay đổi trạng thái nặng (đặc biệt status='dead') PHẢI kèm evidence_quote trích nguyên văn từ cảnh.\n"
        "Schema:\n"
        '{\n'
        '  "scene_summary": "1-2 câu tóm tắt sự kiện chính",\n'
        '  "time_advance": "mốc thời gian mới hoặc rỗng",\n'
        '  "location": "địa điểm mới hoặc rỗng",\n'
        '  "entities_present": ["tên nhân vật/vật phẩm xuất hiện"],\n'
        '  "character_updates": [{"id": "id", "name": "Tên", "status": "alive|injured|dead|null", "location": "", "add_items": [], "remove_items": [], "new_knowledge": [], "evidence_quote": ""}],\n'
        '  "new_threads": ["nút thắt mới"],\n'
        '  "resolved_threads": ["nút thắt đã giải quyết"]\n'
        "}"
    )
    user_msg = (
        f"Nhân vật đã biết: {known_chars}\n"
        f"Nút thắt đang mở: {open_threads}\n"
        f"Thể loại: {bible.world_rules.genre_mode}\n\n"
        f"Nội dung cảnh vừa viết:\n{scene_text[:3500]}\n\nXuất JSON Delta:"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def _fallback_scene_summary(scene_text: str) -> str:
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(scene_text.strip()) if s.strip()]
    if not sentences:
        return ""
    return " ".join(sentences[:2])[:260]


def parse_scene_delta(raw_text: str, scene_text: str) -> SceneDelta:
    """Parse SceneDelta JSON with graceful fallback to extractive summary."""
    data = _extract_json_object(raw_text)
    if not data:
        return SceneDelta(scene_summary=_fallback_scene_summary(scene_text))
    try:
        delta = SceneDelta.model_validate(data)
        if not delta.scene_summary.strip():
            delta.scene_summary = _fallback_scene_summary(scene_text)
        return delta
    except Exception:
        return SceneDelta(scene_summary=_fallback_scene_summary(scene_text))


def build_continuity_critique_messages(
    scene_text: str,
    beat_summary: str,
    state: WorldState,
    bible: StoryBible,
) -> list[dict[str, str]]:
    """Build narrow 3-question continuity critique prompt."""
    char_lines = [
        f"- {c.name}: status={c.status}, location={c.location or '?'}, items={c.inventory}"
        for c in list(state.characters.values())[:10]
    ]
    system_msg = (
        "Bạn là biên tập viên kiểm tra logic truyện. Trả lời DUY NHẤT JSON: "
        '{"passed": true|false, "issues": ["mô tả ngắn nếu có mâu thuẫn nghiêm trọng"]}.\n'
        "Kiểm tra 4 câu: (1) Có mâu thuẫn vị trí/thời gian không? "
        "(2) Nhân vật có hành xử trái trạng thái sống/chết hoặc kiến thức hiện tại không? "
        "(3) Cảnh có đi chệch mục tiêu dàn ý không? "
        f"(4) Ngôi kể ({bible.world_rules.narrative_pov}) và đại từ xưng hô nhân vật có nhất quán từ đầu đến cuối không?"
    )
    user_msg = (
        f"Luật thế giới: genre={bible.world_rules.genre_mode}, allow_resurrection={bible.world_rules.allow_resurrection}\n"
        f"Trạng thái hiện tại:\n{chr(10).join(char_lines) or 'chưa có'}\n\n"
        f"Mục tiêu cảnh: {beat_summary}\n\n"
        f"Nội dung cảnh:\n{scene_text[:3000]}"
    )
    return [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]


def parse_continuity_result(raw_text: str) -> ContinuityResult:
    """Parse continuity critique JSON, defaulting to passed=True on malformed output."""
    data = _extract_json_object(raw_text)
    if not data:
        return ContinuityResult(passed=True, issues=[], source="llm_fallback")
    passed = bool(data.get("passed", True))
    issues = [str(i).strip() for i in (data.get("issues") or []) if str(i).strip()]
    return ContinuityResult(passed=passed, issues=issues, source="llm")
