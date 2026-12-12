from __future__ import annotations

import json
import time
from pathlib import Path
from typing import AsyncIterator

import httpx

from backend.providers.llm.base import LLMChunk
from backend.providers.stt.base import STTResult


class FakeLLMProvider:
    default_model = "qwen2.5:3b"

    def __init__(self, chunks: list[str], prompt_tokens: int = 42, completion_tokens: int = 128) -> None:
        self._chunks = chunks
        self._prompt_tokens = prompt_tokens
        self._completion_tokens = completion_tokens

    async def generate_story_stream(
        self,
        prompt: str,
        *,
        length: str = "medium",
        model: str | None = None,
        max_words: int = 5000,
    ) -> AsyncIterator[LLMChunk]:
        used = model or self.default_model
        yield LLMChunk(
            stage="pulling_model",
            progress=50.0,
            message_en="Downloading model (50%)...",
            message_vi="Đang tải mô hình (50%)...",
            model=used,
        )
        for text in self._chunks:
            yield LLMChunk(text=text, model=used)
        yield LLMChunk(
            done=True,
            prompt_tokens=self._prompt_tokens,
            completion_tokens=self._completion_tokens,
            model=used,
        )


class FakeSTTProvider:
    model_size = "base"

    def __init__(self, transcript: str = "Một chú mèo vàng đi lạc vào rừng đom đóm.") -> None:
        self._transcript = transcript
        self.calls: list[tuple[Path, str]] = []

    def is_available(self) -> bool:
        return True

    async def transcribe(self, audio_path: Path, *, language: str = "vi") -> STTResult:
        self.calls.append((audio_path, language))
        assert audio_path.exists()
        return STTResult(
            text=self._transcript,
            language=language,
            duration_sec=3.4,
            model=self.model_size,
        )

    def unload(self) -> None:
        pass


def _parse_sse_lines(raw_lines: list[str]) -> list[dict]:
    events: list[dict] = []
    for line in raw_lines:
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


async def test_story_status_latency_under_200ms(client: httpx.AsyncClient) -> None:
    warm = await client.get("/api/story/status")
    assert warm.status_code == 200

    start = time.perf_counter()
    resp = await client.get("/api/story/status")
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    assert resp.status_code == 200
    assert elapsed_ms < 200.0, f"/api/story/status took {elapsed_ms:.1f} ms"
    body = resp.json()
    assert "ollama_running" in body
    assert "ollama_model_ready" in body
    assert body["ollama_model"] == "qwen2.5:3b"
    assert "stt_available" in body
    assert body["whisper_model"] == "base"


async def test_story_generate_streams_and_persists_session(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    app.state.llm_provider = FakeLLMProvider(
        chunks=["Ngày xửa ngày xưa ", "có một chú mèo vàng tên Miu."],
        prompt_tokens=35,
        completion_tokens=90,
    )

    created = (await client.post("/api/projects", json={"title": "Truyện Mèo Miu"})).json()
    project_id = created["id"]

    lines: list[str] = []
    async with client.stream(
        "POST",
        f"/api/projects/{project_id}/story/generate",
        json={"prompt": "Chú mèo vàng tìm chuông bạc", "length": "short"},
    ) as stream:
        assert stream.status_code == 200
        async for line in stream.aiter_lines():
            if line:
                lines.append(line)

    events = _parse_sse_lines(lines)
    event_types = [e["type"] for e in events]
    assert "status" in event_types
    assert "chunk" in event_types
    assert event_types[-1] == "done"

    done_ev = events[-1]
    assert done_ev["prompt_tokens"] == 35
    assert done_ev["completion_tokens"] == 90
    assert done_ev["project"]["story_text"] == "Ngày xửa ngày xưa có một chú mèo vàng tên Miu."
    assert done_ev["project"]["prompt_text"] == "Chú mèo vàng tìm chuông bạc"
    assert done_ev["project"]["status"] == "in_progress"

    # Verify session resume from SQLite
    reloaded = (await client.get(f"/api/projects/{project_id}")).json()
    assert reloaded["story_text"] == "Ngày xửa ngày xưa có một chú mèo vàng tên Miu."
    assert reloaded["llm_model"] == "qwen2.5:3b"
    assert reloaded["prompt_tokens"] == 35
    assert reloaded["completion_tokens"] == 90

    # Verify step_metrics recorded
    metrics = await app.state.projects_repo.get_step_metrics(project_id)
    assert len(metrics) == 1
    assert metrics[0]["step_name"] == "story"
    assert metrics[0]["metadata"]["completion_tokens"] == 90


async def test_story_generate_caps_at_5000_words(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    orig_cfg_cap = app.state.settings.max_story_words
    orig_repo_cap = app.state.projects_repo.max_story_words
    app.state.settings.max_story_words = 5000
    app.state.projects_repo.max_story_words = 5000
    try:
        big_chunk = " ".join(["mèo"] * 5200)
        app.state.llm_provider = FakeLLMProvider(chunks=[big_chunk])

        created = (await client.post("/api/projects", json={"title": "Very Long Story"})).json()
        project_id = created["id"]

        lines: list[str] = []
        async with client.stream(
            "POST",
            f"/api/projects/{project_id}/story/generate",
            json={"prompt": "Viết truyện thật dài", "length": "long"},
        ) as stream:
            assert stream.status_code == 200
            async for line in stream.aiter_lines():
                if line:
                    lines.append(line)

        events = _parse_sse_lines(lines)
        assert events[-1]["type"] == "done"
        assert events[-1]["project"]["word_count"] == 5000
    finally:
        app.state.settings.max_story_words = orig_cfg_cap
        app.state.projects_repo.max_story_words = orig_repo_cap


async def test_story_generate_ollama_unavailable_returns_sse_error(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    app.state.llm_provider.backend_mode = "ollama"
    created = (await client.post("/api/projects", json={"title": "Offline Ollama Test"})).json()
    project_id = created["id"]

    lines: list[str] = []
    async with client.stream(
        "POST",
        f"/api/projects/{project_id}/story/generate",
        json={"prompt": "Kể chuyện cổ tích", "length": "medium"},
    ) as stream:
        assert stream.status_code == 200
        async for line in stream.aiter_lines():
            if line:
                lines.append(line)

    events = _parse_sse_lines(lines)
    assert events[-1]["type"] == "error"
    err = events[-1]["error"]
    assert err["error_code"] == "OLLAMA_UNAVAILABLE"
    assert err["message_en"]
    assert err["message_vi"]
    assert err["trace_id"]

    # Prompt was still auto-saved before generation failed
    reloaded = (await client.get(f"/api/projects/{project_id}")).json()
    assert reloaded["prompt_text"] == "Kể chuyện cổ tích"


async def test_story_transcribe_success_and_cleanup(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    fake_stt = FakeSTTProvider()
    app.state.stt_provider = fake_stt

    created = (await client.post("/api/projects", json={"title": "Voice Prompt"})).json()
    project_id = created["id"]

    resp = await client.post(
        f"/api/projects/{project_id}/story/transcribe",
        files={"audio": ("voice.webm", b"RIFFfakeaudio", "audio/webm")},
        data={"language": "vi"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["text"] == "Một chú mèo vàng đi lạc vào rừng đom đóm."
    assert body["language"] == "vi"
    assert body["model"] == "base"

    # Temp file cleaned up after transcription
    assert len(fake_stt.calls) == 1
    assert not fake_stt.calls[0][0].exists()


async def test_story_transcribe_empty_audio_and_missing_project(client: httpx.AsyncClient) -> None:
    created = (await client.post("/api/projects", json={"title": "Empty Audio"})).json()
    project_id = created["id"]

    empty_resp = await client.post(
        f"/api/projects/{project_id}/story/transcribe",
        files={"audio": ("empty.webm", b"", "audio/webm")},
    )
    assert empty_resp.status_code == 400
    err = empty_resp.json()
    assert err["error_code"] == "STT_EMPTY_AUDIO"
    assert err["trace_id"]

    missing_resp = await client.post(
        "/api/projects/nonexistent-id/story/transcribe",
        files={"audio": ("voice.webm", b"1234", "audio/webm")},
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error_code"] == "PROJECT_NOT_FOUND"


async def test_story_length_enforcement_continuation() -> None:
    from backend.providers.llm.base import SamplingConfig, stream_outline_guided_story

    calls: list[tuple[list[dict[str, str]], SamplingConfig]] = []

    async def _fake_stream_once(
        messages: list[dict[str, str]],
        max_tokens: int,
        sampling: SamplingConfig,
    ):
        calls.append((messages, sampling))
        idx = len(calls)
        if idx == 1:
            outline_text = (
                "1. Mèo Miu rời ngôi nhà cũ để tìm khu rừng đom đóm.\n"
                "2. Miu gặp chú đom đóm nhỏ và nghe kể về chiếc chuông bạc.\n"
                "3. Cả hai băng qua suối đá trơn trượt trong đêm sương.\n"
                "4. Miu lạc vào thung lũng sương mù và tìm thấy manh mối mới.\n"
                "5. Miu đối mặt với bóng tối để giải cứu đàn đom đóm.\n"
                "6. Miu tìm thấy bình yên và trở về nhà cùng ánh sáng ấm áp."
            )
            yield LLMChunk(text=outline_text, model="qwen2.5:3b")
            yield LLMChunk(done=True, prompt_tokens=40, completion_tokens=80, model="qwen2.5:3b")
            return

        scene_num = idx - 1
        words_pool = [
            f"Cảnh {scene_num} đoạn {i} kể về nhân_vật_{scene_num}_{i} bước qua cây_cầu_{i} bên dòng_suối_{scene_num}_{i} trong đêm_trăng_{i} yên_bình và lắng_nghe_{scene_num}_{i} tiếng_gió_{i} thổi_qua_{scene_num} hàng_cây_{i}."
            for i in range(1, 16)
        ]
        yield LLMChunk(text=" ".join(words_pool), model="qwen2.5:3b")
        yield LLMChunk(done=True, prompt_tokens=50, completion_tokens=400, model="qwen2.5:3b")

    collected: list[str] = []
    stages: list[str] = []
    outlines: list[list[dict]] = []
    done_chunks: list[LLMChunk] = []

    async for chunk in stream_outline_guided_story(
        "Một câu chuyện về khu rừng cổ tích",
        length="medium",
        model_name="qwen2.5:3b",
        max_words=5000,
        stream_once_fn=_fake_stream_once,
    ):
        if chunk.outline is not None:
            outlines.append(chunk.outline)
        if chunk.stage:
            stages.append(chunk.stage)
        if chunk.text:
            collected.append(chunk.text)
        if chunk.done:
            done_chunks.append(chunk)

    full_text = "".join(collected)
    word_count = len(full_text.split())
    assert word_count > 500
    assert word_count <= 5000
    # 1 outline pass + 6 scene passes for medium
    assert len(calls) >= 7
    assert "planning_outline" in stages
    assert "writing_scene" in stages
    assert len(outlines) == 1
    assert len(outlines[0]) == 6
    assert len(done_chunks) == 1
    assert done_chunks[0].completion_tokens >= 80 + 6 * 400


def test_stt_normalizes_audio_via_ffmpeg(tmp_path: Path) -> None:
    import imageio_ffmpeg
    import numpy as np
    import subprocess
    import wave
    from types import SimpleNamespace
    from backend.providers.stt.faster_whisper import FasterWhisperSTTProvider, _load_wav_as_float32, _normalize_to_wav

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    src_m4a = tmp_path / "sample.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.6",
            "-c:a",
            "aac",
            str(src_m4a),
        ],
        check=True,
        capture_output=True,
    )
    wav_out = _normalize_to_wav(src_m4a)
    assert wav_out.exists()
    with wave.open(str(wav_out), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == 16000
    arr = _load_wav_as_float32(wav_out)
    assert arr.dtype == np.float32
    assert arr.ndim == 1
    assert len(arr) > 0
    wav_out.unlink(missing_ok=True)

    # Verify _transcribe_sync passes a float32 numpy.ndarray (never a str path) to bypass PyAV av.open()
    captured: list[object] = []

    class _DummyModel:
        def transcribe(self, audio, language="vi", vad_filter=True, beam_size=1):
            captured.append(audio)
            return [SimpleNamespace(text="Xin chào")], SimpleNamespace(duration=0.6, language=language)

    prov = FasterWhisperSTTProvider()
    prov._model = _DummyModel()
    res = prov._transcribe_sync(src_m4a, "vi")
    assert res.text == "Xin chào"
    assert len(captured) == 1
    assert isinstance(captured[0], np.ndarray)
    assert captured[0].dtype == np.float32
