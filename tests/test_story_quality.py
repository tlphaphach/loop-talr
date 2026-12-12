from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx
import pytest

from backend.providers.llm.base import (
    LLMChunk,
    SamplingConfig,
    build_scene_messages,
    parse_story_outline,
    stream_outline_guided_story,
)
from backend.providers.llm.llama_server import ManagedLlamaServerProvider
from backend.providers.llm.ollama import OllamaLLMProvider
from backend.providers.llm.repetition import (
    SentenceStreamGuard,
    has_cjk_leakage,
    has_consecutive_word_loop,
    strip_markdown_artifacts,
)


def test_parse_story_outline_numbered_bulleted_json_and_fallback() -> None:
    numbered = (
        "1. Nhân vật Minh phát hiện bức thư cũ trong ngăn kéo gỗ.\n"
        "2. Minh lên chuyến tàu đêm về lại thị trấn ven biển.\n"
        "3. Cuộc gặp gỡ với người giữ hải đăng hé lộ bí mật gia đình."
    )
    beats_num = parse_story_outline(numbered, 3, "Bí mật ngọn hải đăng")
    assert len(beats_num) == 3
    assert beats_num[0].index == 1
    assert "bức thư cũ" in beats_num[0].summary

    bulleted = (
        "- Cảnh 1: Lan bước vào khu vườn bỏ hoang sau cơn mưa.\n"
        "- Cảnh 2: Cô tìm thấy chiếc hộp nhạc bằng đồng phát sáng.\n"
        "- Cảnh 3: Giai điệu vang lên đánh thức ký ức tuổi thơ."
    )
    beats_bul = parse_story_outline(bulleted, 3, "Khu vườn ký ức")
    assert len(beats_bul) == 3
    assert not beats_bul[0].summary.startswith("Cảnh 1:")

    json_raw = '["An bắt đầu hành trình qua dãy núi sương mù.", "An giải cứu chú chim ưng bị thương và kết bạn.", "Cả hai trở về làng trước lễ hội mùa thu."]'
    beats_json = parse_story_outline(json_raw, 3, "Hành trình qua núi")
    assert len(beats_json) == 3
    assert "dãy núi sương mù" in beats_json[0].summary

    fallback = parse_story_outline("không có cấu trúc rõ ràng", 5, "Chuyến tàu đêm")
    assert len(fallback) == 5
    assert [b.index for b in fallback] == [1, 2, 3, 4, 5]
    assert "Chuyến tàu đêm" in fallback[0].summary


def test_strip_markdown_artifacts_and_word_loops() -> None:
    assert strip_markdown_artifacts("# Cảnh 1\n**Cảnh 1:** Trời mưa rất to.") == "Trời mưa rất to."
    assert strip_markdown_artifacts("## Phần 2: Cuộc gặp gỡ") == ""
    assert has_consecutive_word_loop("mưa rơi rơi rơi rơi mãi không thôi") is True
    assert has_consecutive_word_loop("đi mãi đi mãi đi mãi không dừng") is True
    assert has_consecutive_word_loop("Gió thổi nhẹ qua hàng tre xanh mát.") is False


def test_sentence_stream_guard_deduplication_and_loop_cutoff() -> None:
    guard = SentenceStreamGuard()

    s1 = guard.feed("Buổi sáng hôm ấy trời trong xanh và gió thổi rất nhẹ. ")
    assert s1 == ["Buổi sáng hôm ấy trời trong xanh và gió thổi rất nhẹ."]
    guard.commit_scene()

    # Exact duplicate of earlier scene sentence is suppressed
    dup = guard.feed("Buổi sáng hôm ấy trời trong xanh và gió thổi rất nhẹ. ")
    assert dup == []
    assert guard.trimmed_count >= 1

    # Consecutive word loop sets loop_detected and drops sentence
    looped = guard.feed("Cậu bé chạy chạy chạy chạy mãi trên con đường dài. ")
    assert looped == []
    assert guard.loop_detected is True


@pytest.mark.asyncio
async def test_llama_server_forwards_sampling_and_dry_params(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    captured_payloads: list[dict[str, Any]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        sse = (
            'data: {"choices":[{"delta":{"content":"Xin chào."}}]}\n\n'
            'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":5}}\n\n'
            "data: [DONE]\n\n"
        ).encode("utf-8")
        return httpx.Response(200, content=sse, headers={"Content-Type": "text/event-stream"})

    transport = httpx.MockTransport(_handler)
    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "backend.providers.llm.llama_server.httpx.AsyncClient",
        lambda *args, **kwargs: orig_async_client(transport=transport),
    )

    provider = ManagedLlamaServerProvider(data_dir=tmp_path)
    sampling = SamplingConfig.for_scene()
    chunks = [
        c
        async for c in provider._stream_chat_once(
            12345,
            "qwen2.5:3b",
            [{"role": "user", "content": "hi"}],
            600,
            sampling,
        )
    ]

    assert any(c.text == "Xin chào." for c in chunks)
    assert len(captured_payloads) == 1
    body = captured_payloads[0]
    assert body["temperature"] == sampling.temperature
    assert body["min_p"] == sampling.min_p
    assert body["repeat_penalty"] == sampling.repeat_penalty
    assert body["presence_penalty"] == 0.0
    assert body["frequency_penalty"] == 0.0
    assert body["dry_multiplier"] == sampling.dry_multiplier
    assert body["dry_base"] == sampling.dry_base
    assert body["dry_allowed_length"] == sampling.dry_allowed_length
    assert body["cache_prompt"] is True
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


@pytest.mark.asyncio
async def test_ollama_forwards_sampling_options(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_payloads: list[dict[str, Any]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        ndjson = (
            '{"message":{"content":"Một ngày nắng đẹp."},"done":false}\n'
            '{"done":true,"prompt_eval_count":12,"eval_count":6}\n'
        ).encode("utf-8")
        return httpx.Response(200, content=ndjson)

    transport = httpx.MockTransport(_handler)
    orig_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "backend.providers.llm.ollama.httpx.AsyncClient",
        lambda *args, **kwargs: orig_async_client(transport=transport),
    )

    provider = OllamaLLMProvider()
    sampling = SamplingConfig.for_retry()
    chunks = [
        c
        async for c in provider._stream_chat_once(
            "qwen2.5:3b",
            [{"role": "user", "content": "hi"}],
            600,
            sampling,
        )
    ]

    assert any(c.text == "Một ngày nắng đẹp." for c in chunks)
    opts = captured_payloads[0]["options"]
    assert opts["num_ctx"] == 8192
    assert opts["temperature"] == sampling.temperature
    assert opts["repeat_penalty"] == max(sampling.repeat_penalty, 1.07)
    assert opts["presence_penalty"] == 0.0
    assert opts["frequency_penalty"] == 0.0


@pytest.mark.asyncio
async def test_outline_guided_story_retries_on_high_overlap_and_caps_tail() -> None:
    recorded_calls: list[tuple[list[dict[str, str]], SamplingConfig]] = []

    async def _fake_stream_once(
        messages: list[dict[str, str]],
        max_tokens: int,
        sampling: SamplingConfig,
    ) -> AsyncIterator[LLMChunk]:
        recorded_calls.append((messages, sampling))
        idx = len(recorded_calls)
        if idx == 1:
            yield LLMChunk(
                text=(
                    "1. Nhân vật chính bắt đầu chuyến đi.\n"
                    "2. Nhân vật đối mặt với thử thách lớn.\n"
                    "3. Câu chuyện kết thúc đầy hy vọng."
                ),
                model="qwen2.5:3b",
            )
            yield LLMChunk(done=True, prompt_tokens=20, completion_tokens=40, model="qwen2.5:3b")
            return
        if idx == 2:
            # Beat 1: clean unique scene (>260 words to verify tail cap <= 220 words)
            scene1 = " ".join(f"Từ_{i}" for i in range(260)) + ". Trời tối dần trên con đường mòn."
            yield LLMChunk(text=scene1, model="qwen2.5:3b")
            yield LLMChunk(done=True, prompt_tokens=30, completion_tokens=100, model="qwen2.5:3b")
            return
        if idx == 3:
            # Beat 2 attempt 0: echoes Beat 1 heavily -> should trigger single retry
            echo = " ".join(f"Từ_{i}" for i in range(40)) + ". " + " ".join(f"Từ_{i}" for i in range(40, 80)) + "."
            yield LLMChunk(text=echo, model="qwen2.5:3b")
            yield LLMChunk(done=True, prompt_tokens=30, completion_tokens=50, model="qwen2.5:3b")
            return
        if idx == 4:
            # Beat 2 attempt 1 (retry): fresh content
            yield LLMChunk(text="Ngọn gió lạnh thổi qua thung lũng khiến mọi người đều im lặng lắng nghe.", model="qwen2.5:3b")
            yield LLMChunk(done=True, prompt_tokens=35, completion_tokens=40, model="qwen2.5:3b")
            return
        # Beat 3
        yield LLMChunk(text="Bình minh lên rực rỡ báo hiệu một khởi đầu mới bình yên.", model="qwen2.5:3b")
        yield LLMChunk(done=True, prompt_tokens=30, completion_tokens=30, model="qwen2.5:3b")

    stages: list[str] = []
    done_meta: dict[str, Any] = {}
    async for chunk in stream_outline_guided_story(
        "Chuyến đi tìm bình minh",
        length="short",
        model_name="qwen2.5:3b",
        max_words=5000,
        stream_once_fn=_fake_stream_once,
    ):
        if chunk.stage:
            stages.append(chunk.stage)
        if chunk.done and chunk.metadata:
            done_meta = chunk.metadata

    assert "retrying_scene" in stages
    assert recorded_calls[0][1] == SamplingConfig.for_outline()
    assert recorded_calls[1][1] == SamplingConfig.for_scene()
    assert recorded_calls[3][1] == SamplingConfig.for_retry()
    assert done_meta["beats_planned"] == 3
    assert done_meta["beat_retries"] == 1

    # Verify build_scene_messages caps tail context at <= 220 words
    long_prev = " ".join(f"w{i}" for i in range(400))
    beats = parse_story_outline("1. Cảnh một mở đầu.\n2. Cảnh hai kết thúc.", 2, "Test")
    msgs = build_scene_messages("Test", beats, 2, long_prev, 300)
    assert "w0 " not in msgs[1]["content"]
    assert "w399" in msgs[1]["content"]


@pytest.mark.asyncio
async def test_story_generate_sse_emits_outline_and_persists_metadata(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]

    class _OutlineFakeLLM:
        default_model = "qwen2.5:3b"

        async def generate_story_stream(self, prompt: str, *, length: str = "medium", model: str | None = None, max_words: int = 5000):
            yield LLMChunk(stage="planning_outline", progress=10.0, message_en="Planning...", message_vi="Đang lập dàn ý...")
            yield LLMChunk(outline=[{"index": 1, "summary": "Mở đầu"}, {"index": 2, "summary": "Kết thúc"}], model=self.default_model)
            yield LLMChunk(stage="writing_scene", progress=50.0, active_beat=1, message_en="Writing 1/2", message_vi="Đang viết 1/2")
            yield LLMChunk(text="Ngày mới bắt đầu thật nhẹ nhàng.", model=self.default_model)
            yield LLMChunk(
                done=True,
                prompt_tokens=25,
                completion_tokens=60,
                model=self.default_model,
                metadata={"beats_planned": 2, "beats_written": 1, "repetition_trims": 0, "beat_retries": 0},
            )

    app.state.llm_provider = _OutlineFakeLLM()
    created = (await client.post("/api/projects", json={"title": "Outline SSE"})).json()
    project_id = created["id"]

    events: list[dict[str, Any]] = []
    async with client.stream(
        "POST",
        f"/api/projects/{project_id}/story/generate",
        json={"prompt": "Một buổi sáng bình yên", "length": "short"},
    ) as stream:
        assert stream.status_code == 200
        async for line in stream.aiter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))

    outline_events = [e for e in events if e["type"] == "outline"]
    assert len(outline_events) == 1
    assert len(outline_events[0]["beats"]) == 2
    assert any(e.get("active_beat") == 1 for e in events if e["type"] == "status")

    metrics = await app.state.projects_repo.get_step_metrics(project_id)
    assert metrics[0]["metadata"]["beats_planned"] == 2
    assert metrics[0]["metadata"]["beats_written"] == 1


@pytest.mark.asyncio
async def test_long_story_uses_10_beats_and_expands_short_scenes() -> None:
    call_idx = 0

    async def _fake_stream_once(
        messages: list[dict[str, str]],
        max_tokens: int,
        sampling: SamplingConfig,
    ) -> AsyncIterator[LLMChunk]:
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            outline = "\n".join(
                f"{i}. Sự kiện độc lập số {i} trong hành trình dài qua miền đất lạ."
                for i in range(1, 11)
            )
            yield LLMChunk(text=outline, model="qwen2.5:3b")
            yield LLMChunk(done=True, prompt_tokens=30, completion_tokens=120, model="qwen2.5:3b")
            return

        # Emit ~200 unique space-separated words per pass (20 sentences x 10 words)
        sentences = [
            f"Lượt {call_idx} câu {j} kể về người bạn {call_idx}x{j} đi qua ngọn đồi {j}x{call_idx} xanh."
            for j in range(1, 15)
        ]
        yield LLMChunk(text=" ".join(sentences), model="qwen2.5:3b")
        yield LLMChunk(done=True, prompt_tokens=40, completion_tokens=200, model="qwen2.5:3b")

    collected: list[str] = []
    done_meta: dict[str, Any] = {}
    async for chunk in stream_outline_guided_story(
        "Hành trình qua mười vùng đất",
        length="long",
        model_name="qwen2.5:3b",
        max_words=5000,
        stream_once_fn=_fake_stream_once,
    ):
        if chunk.text:
            collected.append(chunk.text)
        if chunk.done and chunk.metadata:
            done_meta = chunk.metadata

    total_words = len("".join(collected).split())
    assert done_meta["beats_planned"] == 10
    assert done_meta["beats_written"] == 10
    assert done_meta["scene_expansions"] > 0
    assert total_words >= 3800
    assert total_words <= 5000


def test_cjk_leakage_detection_and_guard_filtering() -> None:
    assert has_cjk_leakage("Cô ấy bước vào 房间 rất nhanh.") is True
    assert has_cjk_leakage("Cô ấy bước vào căn phòng rất nhanh.") is False

    guard = SentenceStreamGuard()
    out1 = guard.feed("Trời mưa nhẹ trên mái ngói cũ. ")
    out2 = guard.feed("Bỗng nhiên có dòng chữ 中文 xuất hiện trên tường. ")
    assert len(out1) == 1
    assert out2 == []
    assert guard.cjk_detected is True
    assert guard.cjk_trimmed_count == 1


@pytest.mark.asyncio
async def test_custom_target_words_above_5000_uses_2tier_chapter_planning() -> None:
    call_idx = 0

    async def _fake_stream_once(
        messages: list[dict[str, str]],
        max_tokens: int,
        sampling: SamplingConfig,
    ) -> AsyncIterator[LLMChunk]:
        nonlocal call_idx
        call_idx += 1
        sys_prompt = messages[0]["content"]
        if "chương" in sys_prompt.lower() and "lập cấu trúc" in sys_prompt.lower():
            chapters = "\n".join(
                f"{i}. Chương {i}: hành trình lớn khám phá bí mật vùng đất thứ {i}."
                for i in range(1, 5)
            )
            yield LLMChunk(text=chapters, model="gemma-4-e4b")
            yield LLMChunk(done=True, prompt_tokens=20, completion_tokens=60, model="gemma-4-e4b")
            return
        if "chia chương" in sys_prompt.lower():
            scenes = "\n".join(
                f"{i}. Cảnh phụ {i} của chương với sự kiện mới hoàn toàn."
                for i in range(1, 5)
            )
            yield LLMChunk(text=scenes, model="gemma-4-e4b")
            yield LLMChunk(done=True, prompt_tokens=20, completion_tokens=50, model="gemma-4-e4b")
            return

        sentences = [
            f"Cảnh {call_idx} đoạn {j} mô tả nhân vật {call_idx}x{j} bước qua cây cầu {j}x{call_idx} dài."
            for j in range(1, 20)
        ]
        yield LLMChunk(text=" ".join(sentences), model="gemma-4-e4b")
        yield LLMChunk(done=True, prompt_tokens=30, completion_tokens=200, model="gemma-4-e4b")

    collected: list[str] = []
    outline_updates: list[int] = []
    stages: list[str] = []
    done_meta: dict[str, Any] = {}

    async for chunk in stream_outline_guided_story(
        "Truyện dài bốn chương",
        length="medium",
        target_words=10000,
        model_name="gemma-4-e4b",
        max_words=0,
        stream_once_fn=_fake_stream_once,
    ):
        if chunk.stage:
            stages.append(chunk.stage)
        if chunk.outline is not None:
            outline_updates.append(len(chunk.outline))
        if chunk.text:
            collected.append(chunk.text)
        if chunk.done and chunk.metadata:
            done_meta = chunk.metadata

    total_words = len("".join(collected).split())
    assert "planning_chapter" in stages
    assert outline_updates == [4, 8, 12, 16]
    assert done_meta["target_words"] == 10000
    assert done_meta["chapters_planned"] == 4
    assert done_meta["beats_planned"] == 16
    assert total_words > 5000
