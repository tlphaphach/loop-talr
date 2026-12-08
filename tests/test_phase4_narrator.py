from __future__ import annotations

import asyncio
import json
import time
import wave
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend.core.storage import LocalStorageService
from backend.providers.tts.base import TTSEngineInfo, TTSProvider, TTSVoiceInfo
from backend.providers.tts.chunker import get_wav_duration, split_into_chunks
from backend.providers.tts.manager import TTSManager


def _write_test_wav(path: Path, duration_sec: float = 0.25, sample_rate: int = 16000) -> float:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(1, int(duration_sec * sample_rate))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return duration_sec


class FakeTTSProvider(TTSProvider):
    def __init__(self, engine_id: str, events_log: list[str] | None = None) -> None:
        self.engine_id = engine_id
        self.is_loaded = False
        self.events_log = events_log if events_log is not None else []
        self.synthesized_texts: list[str] = []

    def get_info(self) -> TTSEngineInfo:
        return TTSEngineInfo(
            id=self.engine_id,
            name=f"Fake {self.engine_id}",
            tagline_en="Fake engine",
            tagline_vi="Bộ đọc giả lập",
            status="ready",
            installed=True,
            voices=[
                TTSVoiceInfo(id="voice_a", label="Voice A"),
                TTSVoiceInfo(id="voice_b", label="Voice B"),
            ],
        )

    def is_available(self) -> bool:
        return True

    def load(self, voice: str) -> None:
        self.events_log.append(f"load:{self.engine_id}:{voice}")
        self.is_loaded = True

    def unload(self) -> None:
        self.events_log.append(f"unload:{self.engine_id}")
        self.is_loaded = False

    def synthesize_chunk(
        self,
        text: str,
        output_wav: Path,
        voice: str,
        speed: float,
        options: dict[str, Any],
    ) -> float:
        self.synthesized_texts.append(text)
        return _write_test_wav(output_wav, duration_sec=0.2)


@pytest.mark.asyncio
async def test_tts_engines_endpoint_latency_and_catalog(client: httpx.AsyncClient) -> None:
    t0 = time.perf_counter()
    resp = await client.get("/api/tts/engines")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert resp.status_code == 200
    assert elapsed_ms < 200.0
    data = resp.json()
    ids = [e["id"] for e in data["engines"]]
    assert ids == ["vieneu", "piper", "valtec", "vbee"]
    assert data["default_tts_config"] is None
    for eng in data["engines"]:
        assert eng.get("install_command") is None
    by_id = {e["id"]: e for e in data["engines"]}
    assert by_id["valtec"]["status"] == "coming_soon"
    assert by_id["vbee"]["status"] == "coming_soon"


def test_single_model_ram_manager_unloads_previous(tmp_path: Path) -> None:
    events: list[str] = []
    prov_a = FakeTTSProvider("piper", events)
    prov_b = FakeTTSProvider("vieneu", events)
    manager = TTSManager(
        models_dir=tmp_path / "models",
        providers={"piper": prov_a, "vieneu": prov_b},
    )

    manager.prepare_engine("piper", "voice_a")
    assert prov_a.is_loaded is True
    assert prov_b.is_loaded is False

    manager.prepare_engine("vieneu", "voice_b")
    assert prov_a.is_loaded is False
    assert prov_b.is_loaded is True
    assert events == [
        "load:piper:voice_a",
        "unload:piper",
        "load:vieneu:voice_b",
    ]


@pytest.mark.asyncio
async def test_chunker_and_chunk_level_resume(tmp_path: Path) -> None:
    story = (
        "Ngày xửa ngày xưa, ở một ngôi làng nhỏ ven sông, có một chú mèo vàng rất thông minh.\n\n"
        "Mỗi buổi sáng, chú mèo thường ra bờ sông ngắm mặt trời mọc và lắng nghe tiếng chim hót. "
        "Dân làng ai cũng yêu quý chú vì chú luôn giúp mọi người tìm lại đồ thất lạc!"
    )
    chunks = split_into_chunks(story, max_chars=110)
    assert len(chunks) >= 2
    rejoined = " ".join(chunks)
    for word in ["ngôi", "làng", "mèo", "vàng", "thất", "lạc!"]:
        assert word in rejoined

    storage = LocalStorageService(tmp_path / "outputs")
    prov = FakeTTSProvider("piper")
    manager = TTSManager(models_dir=tmp_path / "models", providers={"piper": prov})

    # Pre-seed chunk 1 in the exact deterministic hash folder to verify resume
    import hashlib

    sig_payload = json.dumps(
        {
            "engine": "piper",
            "voice": "voice_a",
            "speed": 1.0,
            "options": {"natural_pause": True},
            "text": story,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    config_hash = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:12]
    chunk1_path = storage.project_tmp_dir("proj1") / "tts_chunks" / config_hash / "chunk_0001.wav"
    _write_test_wav(chunk1_path, duration_sec=0.35)

    result = await manager.synthesize_full(
        project_id="proj1",
        text=story,
        engine_id="piper",
        voice="voice_a",
        speed=1.0,
        options={"natural_pause": True},
        storage=storage,
        ffmpeg_path=None,
    )

    assert result["chunks_total"] == len(chunks)
    assert result["chunks_resumed"] == 1
    assert len(prov.synthesized_texts) == len(chunks) - 1
    out_wav = Path(result["audio_path"])
    assert out_wav.exists()
    assert get_wav_duration(out_wav) > 0.35
    # Temp chunk folder cleaned up after merge
    assert not (storage.project_tmp_dir("proj1") / "tts_chunks").exists()


@pytest.mark.asyncio
async def test_narrator_sample_full_sse_and_remembered_defaults(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    fake_piper = FakeTTSProvider("piper")
    app.state.tts_manager.providers["piper"] = fake_piper

    # Create project and add story
    create_resp = await client.post("/api/projects", json={"title": "Chuyện Đêm Khuya"})
    assert create_resp.status_code == 201
    proj_id = create_resp.json()["id"]

    story_text = (
        "Đêm khuya thanh vắng, ánh trăng dịu dàng chiếu xuống mái nhà tranh. "
        "Bà kể cho các cháu nghe câu chuyện cổ tích về lòng nhân hậu."
    )
    patch_resp = await client.patch(f"/api/projects/{proj_id}", json={"story_text": story_text})
    assert patch_resp.status_code == 200

    # Hear Sample
    sample_resp = await client.post(
        f"/api/projects/{proj_id}/narrator/sample",
        json={
            "engine": "piper",
            "voice": "voice_b",
            "speed": 1.2,
            "options": {"natural_pause": False},
        },
    )
    assert sample_resp.status_code == 200
    sample_data = sample_resp.json()
    assert sample_data["duration_sec"] > 0
    assert sample_data["audio_url"].startswith(f"/api/projects/{proj_id}/narrator/audio?kind=sample")

    audio_sample_resp = await client.get(sample_data["audio_url"])
    assert audio_sample_resp.status_code == 200
    assert audio_sample_resp.headers["content-type"].startswith("audio/wav")

    # Full Narration Generation
    gen_resp = await client.post(
        f"/api/projects/{proj_id}/narrator/generate",
        json={
            "engine": "piper",
            "voice": "voice_b",
            "speed": 1.2,
            "options": {"natural_pause": False},
        },
    )
    assert gen_resp.status_code == 202
    job_id = gen_resp.json()["job_id"]

    # Poll job until completed
    final_job: dict[str, Any] | None = None
    for _ in range(40):
        jr = await client.get(f"/api/jobs/{job_id}")
        assert jr.status_code == 200
        final_job = jr.json()
        if final_job["status"] in {"completed", "failed"}:
            break
        await asyncio.sleep(0.05)

    assert final_job is not None
    assert final_job["status"] == "completed"
    assert final_job["result"]["audio_duration_sec"] > 0

    # Verify SSE replay works cleanly
    sse_resp = await client.get(f"/api/jobs/{job_id}/events")
    assert sse_resp.status_code == 200
    assert '"status": "completed"' in sse_resp.text

    # Fetch narration WAV
    narration_resp = await client.get(f"/api/projects/{proj_id}/narrator/audio?kind=narration")
    assert narration_resp.status_code == 200
    assert len(narration_resp.content) > 44

    # Verify step_metrics recorded narrator
    metrics = await app.state.projects_repo.get_step_metrics(proj_id)
    assert any(m["step_name"] == "narrator" for m in metrics)

    # Verify remembered defaults persisted globally & on project
    engines_resp = await client.get("/api/tts/engines")
    assert engines_resp.status_code == 200
    default_cfg = engines_resp.json()["default_tts_config"]
    assert default_cfg == {
        "engine": "piper",
        "voice": "voice_b",
        "speed": 1.2,
        "options": {"natural_pause": False},
    }

    proj_after = (await client.get(f"/api/projects/{proj_id}")).json()
    assert proj_after["tts_engine"] == "piper"
    assert proj_after["tts_voice"] == "voice_b"
    assert proj_after["tts_speed"] == 1.2
    assert proj_after["tts_options"] == {"natural_pause": False}
    assert proj_after["audio_duration_sec"] > 0


@pytest.mark.asyncio
async def test_narrator_errors_vbee_coming_soon_and_empty_story(client: httpx.AsyncClient) -> None:
    create_resp = await client.post("/api/projects", json={"title": "Empty Story Project"})
    proj_id = create_resp.json()["id"]

    # Empty story rejected
    empty_resp = await client.post(
        f"/api/projects/{proj_id}/narrator/generate",
        json={"engine": "piper", "voice": "vi_VN-vais1000-medium", "speed": 1.0, "options": {}},
    )
    assert empty_resp.status_code == 400
    empty_err = empty_resp.json()
    assert empty_err["error_code"] == "STORY_EMPTY"
    assert empty_err["trace_id"]

    # Vbee coming soon rejected with 501
    vbee_resp = await client.post(
        f"/api/projects/{proj_id}/narrator/sample",
        json={"engine": "vbee", "voice": "vbee_hn_female", "speed": 1.0, "options": {}},
    )
    assert vbee_resp.status_code == 501
    vbee_err = vbee_resp.json()
    assert vbee_err["error_code"] == "TTS_ENGINE_COMING_SOON"
    assert vbee_err["trace_id"]


@pytest.mark.asyncio
async def test_cancel_narrator_synthesis_job(client: httpx.AsyncClient) -> None:
    import time as _time

    app = client._test_app  # type: ignore[attr-defined]

    class _SlowFakeTTSProvider(FakeTTSProvider):
        def synthesize_chunk(
            self,
            text: str,
            output_wav: Path,
            voice: str,
            speed: float,
            options: dict[str, Any],
        ) -> float:
            _time.sleep(0.15)
            return super().synthesize_chunk(text, output_wav, voice, speed, options)

    app.state.tts_manager.providers["piper"] = _SlowFakeTTSProvider("piper")

    create_resp = await client.post("/api/projects", json={"title": "Cancel TTS"})
    proj_id = create_resp.json()["id"]
    long_story = " ".join([f"Đây là câu chuyện số {i} rất hay và dài." for i in range(40)])
    await client.patch(f"/api/projects/{proj_id}", json={"story_text": long_story})

    gen_resp = await client.post(
        f"/api/projects/{proj_id}/narrator/generate",
        json={"engine": "piper", "voice": "voice_a", "speed": 1.0, "options": {}},
    )
    assert gen_resp.status_code == 202
    job_id = gen_resp.json()["job_id"]

    await asyncio.sleep(0.1)
    cancel_resp = await client.post(f"/api/jobs/{job_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    # Wait briefly for runner to unwind and verify semaphore is released
    await asyncio.sleep(0.3)
    assert not app.state.jobs.heavy_job_semaphore.locked()
