from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx
import pytest

from backend.db.database import Database
from backend.db.repositories import ProjectRepository, StoryMemoryRepository
from backend.providers.llm.base import LLMChunk, SamplingConfig, stream_outline_guided_story
from backend.providers.llm.harness import (
    CharacterState,
    CharacterUpdate,
    ContextAssembler,
    SceneDelta,
    StoryBible,
    StoryMemoryStore,
    WorldRules,
    WorldStateReducer,
    format_pov_and_cast_lock,
    parse_scene_delta,
    parse_story_bible,
    run_deterministic_checks,
    should_run_llm_critique,
)


def test_reducer_alias_resolution_metaphor_rejection_and_unique_items() -> None:
    bible = StoryBible(
        premise="Bí ẩn sân ga",
        world_rules=WorldRules(genre_mode="mystery", allow_resurrection=False),
        immutable_facts=["Sân ga đóng cửa lúc nửa đêm."],
        canonical_characters=[
            CharacterState(id="linh", name="Linh", aliases=["cô Linh"], inventory=["Chìa khóa đồng"]),
            CharacterState(id="nam", name="Nam", aliases=["ông Nam"]),
        ],
    )
    state = WorldStateReducer.initialize_state(bible)

    # Metaphorical death quote ("chết lặng") must be ignored
    metaphor_scene = "Nghe tin dữ, cô Linh chết lặng giữa sân ga vắng tanh. Ông Nam cầm lấy Chìa khóa đồng."
    delta1 = SceneDelta(
        scene_summary="Linh bàng hoàng còn Nam giữ chìa khóa.",
        character_updates=[
            CharacterUpdate(
                id="cô Linh",
                name="cô Linh",
                status="dead",
                evidence_quote="cô Linh chết lặng giữa sân ga",
            ),
            CharacterUpdate(
                id="ông Nam",
                name="ông Nam",
                add_items=["Chìa khóa đồng"],
            ),
        ],
    )
    state1, warnings1 = WorldStateReducer.apply_delta(state, delta1, bible, metaphor_scene)
    assert state1.characters["linh"].status == "alive"
    assert any("metaphorical" in w.lower() for w in warnings1)
    assert "Chìa khóa đồng" in state1.characters["nam"].inventory
    assert "Chìa khóa đồng" not in state1.characters["linh"].inventory
    assert "Sân ga đóng cửa lúc nửa đêm." in state1.facts

    # Verified literal death quote transitions status to dead
    death_scene = "Tên sát nhân ra tay khiến ông Nam qua đời ngay tại phòng trực."
    delta2 = SceneDelta(
        scene_summary="Ông Nam qua đời.",
        character_updates=[
            CharacterUpdate(
                id="nam",
                status="dead",
                evidence_quote="ông Nam qua đời ngay tại phòng trực",
            )
        ],
    )
    state2, _ = WorldStateReducer.apply_delta(state1, delta2, bible, death_scene)
    assert state2.characters["nam"].status == "dead"

    # dead -> alive blocked when allow_resurrection=False
    revive_delta = SceneDelta(
        character_updates=[CharacterUpdate(id="nam", status="alive")]
    )
    state3, warnings3 = WorldStateReducer.apply_delta(state2, revive_delta, bible, "Ông Nam bỗng tỉnh dậy.")
    assert state3.characters["nam"].status == "dead"
    assert any("allow_resurrection=False" in w for w in warnings3)

    # dead -> alive allowed when allow_resurrection=True (e.g. fantasy)
    fantasy_bible = bible.model_copy(
        update={"world_rules": WorldRules(genre_mode="fantasy_supernatural", allow_resurrection=True)}
    )
    state4, _ = WorldStateReducer.apply_delta(state2, revive_delta, fantasy_bible, "Ông Nam hồi sinh.")
    assert state4.characters["nam"].status == "alive"


def test_adaptive_continuity_critique_cadence_and_deterministic_check() -> None:
    # < 10 beats: runs every scene >= 2
    assert should_run_llm_critique(1, 6, []) is False
    assert should_run_llm_critique(2, 6, []) is True
    assert should_run_llm_critique(5, 6, []) is True

    # >= 10 beats: runs every 5 scenes and on the final scene
    assert should_run_llm_critique(2, 12, []) is False
    assert should_run_llm_critique(5, 12, []) is True
    assert should_run_llm_critique(10, 12, []) is True
    assert should_run_llm_critique(12, 12, []) is True

    # Deterministic issue always forces critique even on scene 1 or 3
    assert should_run_llm_critique(3, 12, ["Dead character acted"]) is True

    bible = StoryBible(
        world_rules=WorldRules(allow_resurrection=False),
        canonical_characters=[CharacterState(id="nam", name="Nam", status="dead")],
    )
    state = WorldStateReducer.initialize_state(bible)
    issues = run_deterministic_checks("Sáng hôm sau, Nam bước vào quán và nói lớn.", state, bible)
    assert len(issues) == 1

    # POV drift check: dialogue "Tôi" is fine, narration "Tôi bước" triggers POV issue in third_person
    pov_bible = parse_story_bible(
        json.dumps(
            {
                "genre_mode": "mystery",
                "world_rules": {"narrative_pov": "third_person"},
                "canonical_characters": [
                    {"id": "minh", "name": "Minh", "pronoun": "anh"},
                    {"id": "lan", "name": "Lan", "pronoun": "cô"},
                ],
            },
            ensure_ascii=False,
        ),
        "Truyện trinh thám",
    )
    assert pov_bible.world_rules.narrative_pov == "third_person"
    assert pov_bible.canonical_characters[0].pronoun == "anh"
    lock_str = format_pov_and_cast_lock(pov_bible)
    assert "Minh (anh)" in lock_str
    assert "ngôi thứ ba" in lock_str

    pov_state = WorldStateReducer.initialize_state(pov_bible)
    dialogue_ok = run_deterministic_checks('"Tôi không biết gì cả," Lan nói nhỏ.', pov_state, pov_bible)
    assert dialogue_ok == []
    narration_drift = run_deterministic_checks("Tôi bước vào căn phòng tối và nhìn quanh.", pov_state, pov_bible)
    assert any("ngôi kể" in issue.lower() for issue in narration_drift)


def test_malformed_json_degrades_gracefully() -> None:
    bible = parse_story_bible("không phải json hợp lệ", "Một chuyến tàu đêm")
    assert bible.premise == "Một chuyến tàu đêm"
    assert bible.world_rules.genre_mode == "general"

    delta = parse_scene_delta("{broken json", "Mưa rơi lất phất trên mái tôn. Minh mở cửa bước ra ngoài.")
    assert "Mưa rơi lất phất" in delta.scene_summary


@pytest.mark.asyncio
async def test_harness_end_to_end_checkpoints_recall_and_resume_with_cascade(
    client: httpx.AsyncClient,
    tmp_path,
) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    created = (await client.post("/api/projects", json={"title": "Harness E2E"})).json()
    project_id = created["id"]

    repo = app.state.story_memory_repo
    store = StoryMemoryStore(repo, project_id)

    call_idx = 0

    async def _fake_stream_once(
        messages: list[dict[str, str]],
        max_tokens: int,
        sampling: SamplingConfig,
    ) -> AsyncIterator[LLMChunk]:
        nonlocal call_idx
        call_idx += 1
        sys_msg = messages[0]["content"]
        if "kiến trúc sư cốt truyện" in sys_msg.lower():
            yield LLMChunk(
                text=json.dumps(
                    {
                        "genre_mode": "sci_fi",
                        "tone": "lắng đọng",
                        "world_rules": {"allow_resurrection": False, "strict_linear_timeline": True},
                        "immutable_facts": ["Trái Đất đã đóng băng."],
                        "canonical_characters": [{"id": "an", "name": "An", "aliases": ["kỹ sư An"]}],
                        "narrative_bridge": "Quán phở được dựng bên trong mái vòm sinh quyển trên quỹ đạo.",
                    },
                    ensure_ascii=False,
                ),
                model="gemma-4-e4b",
            )
            yield LLMChunk(done=True, prompt_tokens=20, completion_tokens=40, model="gemma-4-e4b")
            return

        if "danh sách đánh số" in sys_msg.lower():
            yield LLMChunk(
                text=(
                    "1. Kỹ sư An rời khoang ngủ đông để kiểm tra hệ thống sưởi.\n"
                    "2. An phát hiện hạt giống rau thơm còn sót lại trong kho lạnh.\n"
                    "3. Quán phở đầu tiên trên trạm quỹ đạo khai trương đón khách."
                ),
                model="gemma-4-e4b",
            )
            yield LLMChunk(done=True, prompt_tokens=20, completion_tokens=40, model="gemma-4-e4b")
            return

        if "trích xuất trạng thái" in sys_msg.lower():
            yield LLMChunk(
                text=json.dumps(
                    {
                        "scene_summary": f"Diễn biến ở lượt {call_idx} với nhân vật An.",
                        "entities_present": ["An"],
                        "character_updates": [{"id": "an", "name": "An", "location": f"Khu {call_idx}"}],
                    },
                    ensure_ascii=False,
                ),
                model="gemma-4-e4b",
            )
            yield LLMChunk(done=True, prompt_tokens=15, completion_tokens=30, model="gemma-4-e4b")
            return

        if "kiểm tra logic truyện" in sys_msg.lower():
            yield LLMChunk(text='{"passed": true, "issues": []}', model="gemma-4-e4b")
            yield LLMChunk(done=True, prompt_tokens=15, completion_tokens=10, model="gemma-4-e4b")
            return

        sentences = [
            f"Lượt {call_idx} đoạn {j} kể về kỹ sư An {call_idx}x{j} mở cửa khoang {j}x{call_idx} sáng rực."
            for j in range(1, 14)
        ]
        yield LLMChunk(text=" ".join(sentences), model="gemma-4-e4b")
        yield LLMChunk(done=True, prompt_tokens=30, completion_tokens=120, model="gemma-4-e4b")

    chunks = [
        c
        async for c in stream_outline_guided_story(
            "Trái Đất đóng băng nhưng cuối truyện An mở quán phở đông khách.",
            length="short",
            model_name="gemma-4-e4b",
            max_words=0,
            memory_store=store,
            stream_once_fn=_fake_stream_once,
        )
    ]
    done_chunk = [c for c in chunks if c.done][-1]
    assert done_chunk.metadata is not None
    assert done_chunk.metadata["beats_written"] == 3
    assert "mái vòm sinh quyển" in done_chunk.metadata["narrative_bridge"]
    assert done_chunk.metadata["continuity_checks"] == 2  # scenes 2 and 3 (<10 beats)

    mem_resp = await client.get(f"/api/projects/{project_id}/story/memory")
    assert mem_resp.status_code == 200
    mem_data = mem_resp.json()
    assert mem_data["genre_mode"] == "sci_fi"
    assert len(mem_data["checkpoints"]) == 3

    # Resume from scene 2 rolls back checkpoints >= 2 and re-generates 2..3
    resumed_chunks = [
        c
        async for c in stream_outline_guided_story(
            "Trái Đất đóng băng nhưng cuối truyện An mở quán phở đông khách.",
            length="short",
            model_name="gemma-4-e4b",
            max_words=0,
            memory_store=store,
            resume_from_scene=2,
            stream_once_fn=_fake_stream_once,
        )
    ]
    resumed_done = [c for c in resumed_chunks if c.done][-1]
    assert resumed_done.metadata is not None
    assert resumed_done.metadata["beats_written"] == 3
    assert len(await store.list_checkpoints()) == 3

    # Deleting project cascades to story_bibles and story_scene_checkpoints
    del_resp = await client.delete(f"/api/projects/{project_id}")
    assert del_resp.status_code == 204
    assert await repo.get_bible(project_id) is None
    assert await repo.list_checkpoints(project_id) == []
