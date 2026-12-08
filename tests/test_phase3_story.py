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
