from __future__ import annotations

import re

from backend.providers.llm.harness.models import (
    CharacterState,
    SceneDelta,
    StoryBible,
    WorldState,
)
from backend.providers.llm.repetition import normalize_text

_METAPHORICAL_DEATH_RE = re.compile(
    r"\b(?:chết\s+lặng|chết\s+đứng|chết\s+mê|chết\s+ngất|chết\s+khiếp|chết\s+điếng)\b",
    re.IGNORECASE,
)


def _slug_id(raw: str) -> str:
    norm = normalize_text(raw)
    return norm.replace(" ", "_")[:48] or "character"


class WorldStateReducer:
    """Deterministic Python reducer that validates and applies SceneDelta patches."""

    @staticmethod
    def initialize_state(bible: StoryBible) -> WorldState:
        chars: dict[str, CharacterState] = {}
        unique_items: dict[str, str] = {}
        for ch in bible.canonical_characters:
            cid = _slug_id(ch.id or ch.name)
            copied = ch.model_copy(deep=True)
            copied.id = cid
            chars[cid] = copied
            for item in copied.inventory:
                item_key = normalize_text(item)
                if item_key:
                    unique_items[item_key] = cid
        return WorldState(
            characters=chars,
            unique_items=unique_items,
            facts=list(bible.immutable_facts),
        )

    @staticmethod
    def resolve_character_id(state: WorldState, bible: StoryBible, raw_id_or_name: str) -> str:
        needle = normalize_text(raw_id_or_name)
        if not needle:
            return "unknown"

        for cid, ch in state.characters.items():
            candidates = [cid, ch.name, *ch.aliases]
            if any(normalize_text(c) == needle for c in candidates if c):
                return cid

        for ch in bible.canonical_characters:
            candidates = [ch.id, ch.name, *ch.aliases]
            if any(normalize_text(c) == needle for c in candidates if c):
                return _slug_id(ch.id or ch.name)

        return _slug_id(raw_id_or_name)

    @staticmethod
    def _evidence_exists_in_scene(evidence_quote: str, scene_text: str) -> bool:
        norm_quote = normalize_text(evidence_quote)
        norm_scene = normalize_text(scene_text)
        if not norm_quote or not norm_scene:
            return False
        if norm_quote in norm_scene:
            return True
        quote_tokens = [tok for tok in norm_quote.split() if len(tok) >= 2]
        if len(quote_tokens) < 2:
            return False
        scene_tokens = set(norm_scene.split())
        overlap = sum(1 for tok in quote_tokens if tok in scene_tokens)
        return (overlap / len(quote_tokens)) >= 0.7

    @classmethod
    def apply_delta(
        cls,
        state: WorldState,
        delta: SceneDelta,
        bible: StoryBible,
        scene_text: str,
    ) -> tuple[WorldState, list[str]]:
        next_state = state.model_copy(deep=True)
        warnings: list[str] = []

        if delta.time_advance.strip():
            next_state.time_marker = delta.time_advance.strip()
        if delta.location.strip():
            next_state.current_location = delta.location.strip()

        for upd in delta.character_updates:
            cid = cls.resolve_character_id(next_state, bible, upd.id or upd.name)
            if cid == "unknown":
                continue

            if cid not in next_state.characters:
                display_name = upd.name.strip() or upd.id.strip() or cid
                next_state.characters[cid] = CharacterState(id=cid, name=display_name)
            char = next_state.characters[cid]

            if upd.name.strip() and normalize_text(upd.name) != normalize_text(char.name):
                if upd.name.strip() not in char.aliases:
                    char.aliases.append(upd.name.strip())

            if upd.location and upd.location.strip():
                char.location = upd.location.strip()

            if upd.status:
                target_status = upd.status.strip().lower()
                if target_status in {"alive", "injured", "dead", "unknown"}:
                    if target_status == "dead" and char.status != "dead":
                        if not cls._evidence_exists_in_scene(upd.evidence_quote, scene_text):
                            warnings.append(f"Ignored unverified death transition for '{char.name}' (missing quote).")
                        elif _METAPHORICAL_DEATH_RE.search(upd.evidence_quote) and "qua đời" not in upd.evidence_quote.lower() and "tử vong" not in upd.evidence_quote.lower():
                            warnings.append(f"Ignored metaphorical death phrase for '{char.name}': '{upd.evidence_quote}'.")
                        else:
                            char.status = "dead"
                    elif char.status == "dead" and target_status in {"alive", "injured"}:
                        if bible.world_rules.allow_resurrection:
                            char.status = target_status  # type: ignore[assignment]
                        else:
                            warnings.append(
                                f"Blocked dead->{target_status} transition for '{char.name}' (allow_resurrection=False)."
                            )
                    else:
                        char.status = target_status  # type: ignore[assignment]

            for item in upd.remove_items:
                item_norm = normalize_text(item)
                char.inventory = [i for i in char.inventory if normalize_text(i) != item_norm]
                if next_state.unique_items.get(item_norm) == cid:
                    next_state.unique_items.pop(item_norm, None)

            for item in upd.add_items:
                clean_item = item.strip()
                item_norm = normalize_text(clean_item)
                if not item_norm:
                    continue
                prev_owner = next_state.unique_items.get(item_norm)
                if prev_owner and prev_owner != cid and prev_owner in next_state.characters:
                    next_state.characters[prev_owner].inventory = [
                        i for i in next_state.characters[prev_owner].inventory if normalize_text(i) != item_norm
                    ]
                next_state.unique_items[item_norm] = cid
                if not any(normalize_text(i) == item_norm for i in char.inventory):
                    char.inventory.append(clean_item)

            for fact in upd.new_knowledge:
                clean_fact = fact.strip()
                if clean_fact and clean_fact not in char.known_facts:
                    char.known_facts.append(clean_fact)

        # Preserve immutable StoryBible facts first
        existing_fact_norms = {normalize_text(f) for f in next_state.facts}
        for imm in bible.immutable_facts:
            if normalize_text(imm) not in existing_fact_norms:
                next_state.facts.insert(0, imm)
                existing_fact_norms.add(normalize_text(imm))
        for nf in delta.new_facts:
            clean_nf = nf.strip()
            if clean_nf and normalize_text(clean_nf) not in existing_fact_norms:
                next_state.facts.append(clean_nf)
                existing_fact_norms.add(normalize_text(clean_nf))

        for nt in delta.new_threads:
            clean_nt = nt.strip()
            if clean_nt and clean_nt not in next_state.open_threads and clean_nt not in next_state.resolved_threads:
                next_state.open_threads.append(clean_nt)

        for rt in delta.resolved_threads:
            rt_norm = normalize_text(rt)
            remaining: list[str] = []
            for ot in next_state.open_threads:
                if normalize_text(ot) == rt_norm or rt_norm in normalize_text(ot):
                    if ot not in next_state.resolved_threads:
                        next_state.resolved_threads.append(ot)
                else:
                    remaining.append(ot)
            next_state.open_threads = remaining

        return next_state, warnings
