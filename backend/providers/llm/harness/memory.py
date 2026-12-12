from __future__ import annotations

from typing import Any

from backend.providers.llm.base import OutlineBeat, SCENE_TAIL_WORDS, _VIETNAMESE_ONLY_RULE, _format_outline_window
from backend.providers.llm.harness.models import StoryBible, WorldState


class StoryMemoryStore:
    """Async persistence adapter for StoryBible, per-scene WorldState checkpoints, and entity recall."""

    def __init__(self, repo: Any, project_id: str) -> None:
        self.repo = repo
        self.project_id = project_id

    async def save_bible(self, bible: StoryBible, outline: list[OutlineBeat]) -> None:
        await self.repo.save_bible(
            self.project_id,
            genre_mode=bible.world_rules.genre_mode,
            world_rules=bible.world_rules.model_dump(),
            bible=bible.model_dump(),
            narrative_bridge=bible.narrative_bridge,
            outline=[{"index": b.index, "summary": b.summary} for b in outline],
        )

    async def load_bible(self) -> tuple[StoryBible, list[OutlineBeat]] | None:
        row = await self.repo.get_bible(self.project_id)
        if not row:
            return None
        bible = StoryBible.model_validate(row["bible"])
        outline = [
            OutlineBeat(index=int(item["index"]), summary=str(item["summary"]))
            for item in (row.get("outline") or [])
            if isinstance(item, dict) and "index" in item and "summary" in item
        ]
        return bible, outline

    async def save_checkpoint(
        self,
        *,
        scene_index: int,
        beat_summary: str,
        scene_text: str,
        scene_summary: str,
        entities: list[str],
        world_state: WorldState,
    ) -> None:
        await self.repo.save_checkpoint(
            self.project_id,
            scene_index=scene_index,
            beat_summary=beat_summary,
            scene_text=scene_text,
            scene_summary=scene_summary,
            entities=entities,
            world_state=world_state.model_dump(),
            word_count=len(scene_text.split()),
        )

    async def list_checkpoints(self) -> list[dict[str, Any]]:
        return await self.repo.list_checkpoints(self.project_id)

    async def rollback_from(self, from_scene: int) -> None:
        await self.repo.delete_checkpoints_from(self.project_id, from_scene)

    async def recall_relevant(
        self,
        query_terms: list[str],
        *,
        before_scene: int,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        return await self.repo.recall_relevant_checkpoints(
            self.project_id,
            query_terms,
            before_scene=before_scene,
            limit=limit,
        )


def format_pov_and_cast_lock(bible: StoryBible) -> str:
    """Format a compact Vietnamese POV and character pronoun lock from StoryBible."""
    if bible.world_rules.narrative_pov == "first_person":
        who = f" ({bible.world_rules.pov_character})" if bible.world_rules.pov_character else ""
        pov_line = f"Ngôi kể BẮT BUỘC: ngôi thứ nhất ('tôi'{who}) xuyên suốt toàn truyện, không nhảy sang ngôi thứ ba."
    else:
        pov_line = (
            "Ngôi kể BẮT BUỘC: ngôi thứ ba toàn tri xuyên suốt toàn truyện; "
            "TUYỆT ĐỐI KHÔNG dùng 'tôi' trong lời dẫn chuyện (chỉ được dùng 'tôi' bên trong dấu ngoặc kép lời thoại nhân vật)."
        )

    cast_parts = []
    for ch in bible.canonical_characters[:10]:
        if ch.pronoun:
            cast_parts.append(f"{ch.name} ({ch.pronoun})")
        else:
            cast_parts.append(ch.name)
    cast_line = (
        "Nhân vật & đại từ cố định (không tự ý đổi giới tính/xưng hô): " + ", ".join(cast_parts) + "."
        if cast_parts
        else ""
    )
    return f"{pov_line} {cast_line}".strip()


class ContextAssembler:
    """Assembles fixed-budget (~3.5k-4.5k token) prompts from 4 memory tiers."""

    @staticmethod
    def _format_world_state(state: WorldState) -> str:
        parts: list[str] = []
        if state.time_marker:
            parts.append(f"Thời gian: {state.time_marker}")
        if state.current_location:
            parts.append(f"Địa điểm: {state.current_location}")
        if state.characters:
            char_strs = []
            for ch in list(state.characters.values())[:8]:
                inv = f", đồ={','.join(ch.inventory[:4])}" if ch.inventory else ""
                loc = f" @ {ch.location}" if ch.location else ""
                char_strs.append(f"{ch.name} [{ch.status}{loc}{inv}]")
            parts.append("Nhân vật: " + "; ".join(char_strs))
        if state.open_threads:
            parts.append("Nút thắt đang mở: " + "; ".join(state.open_threads[:5]))
        return "\n".join(parts) if parts else "Khởi đầu câu chuyện."

    @classmethod
    def assemble_scene_messages(
        cls,
        *,
        original_prompt: str,
        bible: StoryBible,
        state: WorldState,
        beats: list[OutlineBeat],
        beat_index: int,
        previous_text: str,
        recent_summaries: list[str],
        recalled_summaries: list[str],
        beat_target_words: int,
        total_beats: int | None = None,
        continuity_feedback: str = "",
    ) -> list[dict[str, str]]:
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

        # Tier 1 (Static KV-cache prefix): StoryBible + NarrativeBridge + core writing rules
        tier1_lines = [
            "Bạn là nhà văn kể chuyện tiếng Việt chuyên nghiệp, viết truyện để đọc thành tiếng (audio story).",
            f"Thể loại: {bible.world_rules.genre_mode}. Giọng văn: {bible.tone or 'giàu cảm xúc, tự nhiên'}.",
            format_pov_and_cast_lock(bible),
            _VIETNAMESE_ONLY_RULE,
            "Chỉ xuất ra văn xuôi thuần túy; không dùng tiêu đề markdown (#), không ghi nhãn 'Cảnh 1:', không dùng gạch đầu dòng.",
        ]
        if bible.immutable_facts:
            tier1_lines.append("Sự thật bất biến: " + "; ".join(bible.immutable_facts[:6]))
        if bible.narrative_bridge:
            tier1_lines.append(f"Cơ chế bắc cầu cốt truyện: {bible.narrative_bridge}")

        system_msg = (
            "\n".join(tier1_lines)
            + f"\n\nNhiệm vụ: viết DUY NHẤT Cảnh {beat_index}/{resolved_total} (khoảng {beat_target_words} từ). {ending_rule} "
            "Tuyệt đối KHÔNG lặp lại sự kiện hay câu văn đã viết ở các cảnh trước."
        )

        # Tier 2 (WorldState Snapshot)
        tier2_block = cls._format_world_state(state)

        # Tier 3 (Rolling Episodic + Entity Recall)
        tier3_parts: list[str] = []
        if recent_summaries:
            tier3_parts.append("Diễn biến gần đây:\n" + "\n".join(f"- {s}" for s in recent_summaries[-3:]))
        if recalled_summaries:
            tier3_parts.append("Ký ức liên quan từ các cảnh trước:\n" + "\n".join(f"- {s}" for s in recalled_summaries[:3]))
        tier3_block = "\n\n".join(tier3_parts)

        # Tier 4 (Verbatim Tail)
        tail_block = ""
        if beat_index > 1 and previous_text.strip():
            words = previous_text.split()
            tail_words = words[-SCENE_TAIL_WORDS:] if len(words) > SCENE_TAIL_WORDS else words
            tail_block = f"\n\nĐoạn cuối cảnh trước để nối mạch văn:\n{' '.join(tail_words)}"

        feedback_block = (
            f"\n\nLƯU Ý SỬA LỖI LOGIC CẢNH NÀY: {continuity_feedback}"
            if continuity_feedback
            else ""
        )

        user_parts = [
            f"Ý tưởng gốc: {original_prompt}",
            f"Trạng thái thế giới hiện tại:\n{tier2_block}",
        ]
        if tier3_block:
            user_parts.append(tier3_block)
        user_parts.append(f"Dàn ý:\n{outline_block}")
        user_parts.append(f"Trọng tâm cần viết ngay bây giờ (Cảnh {beat_index}): {current_beat.summary}{feedback_block}{tail_block}")
        user_parts.append(f"Hãy viết Cảnh {beat_index} liền mạch ngay sau đoạn trên:")

        return [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": "\n\n".join(user_parts)},
        ]
