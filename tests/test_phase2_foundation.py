from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest


async def test_non_ai_endpoints_latency_under_200ms(client: httpx.AsyncClient) -> None:
    # Warm up health check cache once (first FFmpeg/Ollama probe)
    warm = await client.get("/api/health")
    assert warm.status_code == 200

    for endpoint in ("/api/health", "/api/projects", "/api/preferences"):
        start = time.perf_counter()
        resp = await client.get(endpoint)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        assert resp.status_code == 200
        assert elapsed_ms < 200.0, f"{endpoint} took {elapsed_ms:.1f} ms (>= 200 ms)"


async def test_project_crud_and_storage_cleanup(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]

    # Create
    create_resp = await client.post("/api/projects", json={"title": "Chuyện Đêm Khuya", "story_source": "ai"})
    assert create_resp.status_code == 201
    created = create_resp.json()
    project_id = created["id"]
    assert created["title"] == "Chuyện Đêm Khuya"
    assert created["status"] == "draft"
    assert created["current_step"] == 1
    assert (app.state.storage.outputs_dir / project_id).is_dir()

    # Update story + step
    patch_resp = await client.patch(
        f"/api/projects/{project_id}",
        json={
            "story_text": "Ngày xửa ngày xưa có một chú mèo vàng.",
            "current_step": 2,
            "status": "in_progress",
        },
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["word_count"] == 9
    assert updated["current_step"] == 2
    assert updated["status"] == "in_progress"

    # List & Get
    list_resp = await client.get("/api/projects")
    assert list_resp.status_code == 200
    assert any(p["id"] == project_id for p in list_resp.json()["projects"])

    get_resp = await client.get(f"/api/projects/{project_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["word_count"] == 9

    # Delete cleans up directory
    del_resp = await client.delete(f"/api/projects/{project_id}")
    assert del_resp.status_code == 204
    assert not (app.state.storage.outputs_dir / project_id).exists()

    missing_resp = await client.get(f"/api/projects/{project_id}")
    assert missing_resp.status_code == 404
    err = missing_resp.json()
    assert err["error_code"] == "PROJECT_NOT_FOUND"
    assert err["trace_id"]


async def test_story_unlimited_and_optional_explicit_cap(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    created = (await client.post("/api/projects", json={"title": "Long Story"})).json()
    project_id = created["id"]

    over_5000 = " ".join(["từ"] * 5500)
    ok_resp = await client.patch(f"/api/projects/{project_id}", json={"story_text": over_5000})
    assert ok_resp.status_code == 200
    assert ok_resp.json()["word_count"] == 5500

    # Explicit positive cap still enforces STORY_WORD_LIMIT_EXCEEDED
    orig_cap = app.state.projects_repo.max_story_words
    app.state.projects_repo.max_story_words = 5000
    try:
        resp = await client.patch(f"/api/projects/{project_id}", json={"story_text": over_5000})
        assert resp.status_code == 422
        body = resp.json()
        assert body["error_code"] == "STORY_WORD_LIMIT_EXCEEDED"
        assert body["message_en"]
        assert body["message_vi"]
        assert body["suggestion"]
        assert body["trace_id"]
    finally:
        app.state.projects_repo.max_story_words = orig_cap


async def test_preferences_persistence(client: httpx.AsyncClient) -> None:
    put_lang = await client.put("/api/preferences/ui_language", json={"value": "en"})
    assert put_lang.status_code == 200

    tts_cfg = {"engine": "piper", "voice": "vi_VN-vais1000-medium", "speed": 1.1}
    put_tts = await client.put("/api/preferences/default_tts_config", json={"value": tts_cfg})
    assert put_tts.status_code == 200

    get_all = await client.get("/api/preferences")
    assert get_all.status_code == 200
    prefs = get_all.json()["preferences"]
    assert prefs["ui_language"] == "en"
    assert prefs["default_tts_config"] == tts_cfg


async def test_unhandled_exception_returns_trace_id_and_logs_json(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]

    @app.get("/api/_test_boom")
    async def boom() -> None:
        raise RuntimeError("Synthetic boom for testing")

    # Ensure dynamic test route takes precedence over SPA catch-all
    app.router.routes.insert(0, app.router.routes.pop())

    resp = await client.get("/api/_test_boom")
    assert resp.status_code == 500
    body = resp.json()
    assert body["error_code"] == "INTERNAL_SERVER_ERROR"
    assert body["message_en"]
    assert body["message_vi"]
    assert body["suggestion"]
    assert body["trace_id"]
    assert resp.headers.get("X-Trace-Id") == body["trace_id"]

    log_file: Path = app.state.settings.logs_dir / "looptalr.log"
    assert log_file.exists()
    lines = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(entry.get("trace_id") == body["trace_id"] and entry.get("level") == "ERROR" for entry in lines)


async def test_sse_job_streaming(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    jobs = app.state.jobs

    job = jobs.create_job(project_id="proj-1", job_type="demo", trace_id="trace-sse-1")

    async def work() -> dict[str, str]:
        jobs.emit(job.job_id, stage="step_1", progress=50.0, message_en="Halfway", message_vi="Một nửa")
        await asyncio.sleep(0.01)
        return {"ok": "yes"}

    jobs.run_job(job.job_id, work)

    events: list[dict] = []
    async with client.stream("GET", f"/api/jobs/{job.job_id}/events") as stream:
        assert stream.status_code == 200
        async for line in stream.aiter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))

    assert len(events) >= 2
    assert events[-1]["status"] == "completed"
    assert events[-1]["progress"] == 100.0
    assert events[-1]["trace_id"] == "trace-sse-1"


async def test_target_words_persisted_on_project(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/projects", json={"title": "Target Words Test", "story_source": "ai"})
    assert created.status_code == 201
    proj = created.json()
    assert proj["target_words"] == 2500

    patched = await client.patch(f"/api/projects/{proj['id']}", json={"target_words": 4500})
    assert patched.status_code == 200
    assert patched.json()["target_words"] == 4500

    fetched = await client.get(f"/api/projects/{proj['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["target_words"] == 4500
