from __future__ import annotations

import re

from backend.providers.llm.harness.models import StoryBible, WorldState

_ACTION_VERBS_RE = r"(?:nói|hỏi|đáp|thì thầm|bước|chạy|cười|nhìn|cầm|rút|mở|đứng)"
_QUOTED_DIALOGUE_RE = re.compile(r'["“«][^"”»\n]*["”»]')
_FIRST_PERSON_NARRATION_RE = re.compile(
    r"\bTôi\s+(?:nhìn|bước|nghĩ|thấy|cảm\s+thấy|nghe|biết|mở|đứng|quay|nhận\s+ra|lặng\s+lẽ)\b"
)
_SENTENCE_START_TOI_RE = re.compile(r"(?:^|[.!?…]\s+)Tôi\s+")


def should_run_llm_critique(
    scene_index: int,
    total_beats: int,
    deterministic_issues: list[str],
) -> bool:
    """Adaptive continuity critique cadence:
    - Always run if deterministic Python rules flagged an issue.
    - If total_beats < 10: run after every scene >= 2.
    - If total_beats >= 10: run every 5 scenes and on the final scene.
    """
    if deterministic_issues:
        return True
    if total_beats < 10:
        return scene_index >= 2
    return (scene_index % 5 == 0) or (scene_index == total_beats)


def run_deterministic_checks(
    scene_text: str,
    prev_state: WorldState,
    bible: StoryBible,
) -> list[str]:
    """0ms Python continuity checks before optional LLM critique."""
    issues: list[str] = []
    if not scene_text.strip():
        return issues

    if bible.world_rules.narrative_pov == "third_person":
        narration_only = _QUOTED_DIALOGUE_RE.sub(" ", scene_text)
        if _FIRST_PERSON_NARRATION_RE.search(narration_only) or len(_SENTENCE_START_TOI_RE.findall(narration_only)) >= 2:
            issues.append(
                "Lỗi nhảy ngôi kể: truyện đang ở ngôi thứ ba nhưng lời dẫn chuyện lại dùng ngôi thứ nhất ('Tôi')."
            )

    if not bible.world_rules.allow_resurrection:
        for char in prev_state.characters.values():
            if char.status != "dead":
                continue
            names = [char.name, *char.aliases]
            for name in names:
                clean_name = name.strip()
                if len(clean_name) < 2:
                    continue
                pattern = re.compile(
                    rf"\b{re.escape(clean_name)}\s+{_ACTION_VERBS_RE}\b",
                    re.IGNORECASE,
                )
                if pattern.search(scene_text):
                    issues.append(
                        f"Nhân vật '{char.name}' đã chết ở cảnh trước nhưng lại hành động/nói chuyện trong cảnh này."
                    )
                    break
    return issues
