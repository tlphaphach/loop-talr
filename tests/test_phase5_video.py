from __future__ import annotations

import json
import math
import struct
import subprocess
import time
import wave
from pathlib import Path

import httpx
import pytest


def _create_silent_wav(path: Path, duration_sec: float = 4.0, sample_rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = int(duration_sec * sample_rate)
    silence = struct.pack("<h", 0) * total_frames
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(silence)


def _create_test_mp4(ffmpeg_exe: str, path: Path, width: int = 320, height: int = 240, duration_sec: float = 2.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=gold:s={width}x{height}:d={duration_sec}:r=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


async def _wait_for_render_job(client: httpx.AsyncClient, job_id: str) -> dict:
    async with client.stream("GET", f"/api/jobs/{job_id}/events") as resp:
        assert resp.status_code == 200
        last_event: dict = {}
        async for line in resp.aiter_lines():
            if not line.startswith("data: "):
                continue
            last_event = json.loads(line[6:])
            if last_event.get("status") in {"completed", "failed"}:
                break
        return last_event


@pytest.mark.asyncio
async def test_default_background_info_and_latency(client: httpx.AsyncClient) -> None:
    created = (await client.post("/api/projects", json={"title": "BG Test"})).json()
    pid = created["id"]

    # First call warms default-bg probe cache; second call must be < 200 ms (NFR-1)
    first = await client.get(f"/api/projects/{pid}/video/background")
    assert first.status_code == 200
    data = first.json()
    assert data["source"] == "default"
    assert data["width"] == 1280
    assert data["height"] == 720
    assert data["duration_sec"] > 0

    t0 = time.perf_counter()
    second = await client.get(f"/api/projects/{pid}/video/background")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert second.status_code == 200
    assert elapsed_ms < 200.0

    file_resp = await client.get(data["preview_url"])
    assert file_resp.status_code == 200
    assert "video/mp4" in file_resp.headers["content-type"]


@pytest.mark.asyncio
async def test_custom_background_upload_validation_and_reset(
    client: httpx.AsyncClient, tmp_path: Path
) -> None:
    created = (await client.post("/api/projects", json={"title": "Custom BG"})).json()
    pid = created["id"]

    # Reject invalid extension
    bad_ext = await client.post(
        f"/api/projects/{pid}/video/background",
        files={"file": ("notes.txt", b"not a video", "text/plain")},
    )
    assert bad_ext.status_code == 422
    assert bad_ext.json()["error_code"] == "INVALID_VIDEO_FORMAT"
    assert bad_ext.json()["trace_id"]

    # Reject corrupted mp4
    bad_mp4 = await client.post(
        f"/api/projects/{pid}/video/background",
        files={"file": ("broken.mp4", b"corrupt-bytes", "video/mp4")},
    )
    assert bad_mp4.status_code == 422
    assert bad_mp4.json()["error_code"] == "INVALID_VIDEO"
    assert bad_mp4.json()["trace_id"]

    # Upload valid custom mp4
    composer = client._test_app.state.video_composer  # type: ignore[attr-defined]
    custom_clip = tmp_path / "custom_input.mp4"
    _create_test_mp4(composer.ffmpeg_path, custom_clip, width=640, height=360, duration_sec=1.5)

    up_resp = await client.post(
        f"/api/projects/{pid}/video/background",
        files={"file": ("custom_input.mp4", custom_clip.read_bytes(), "video/mp4")},
    )
    assert up_resp.status_code == 200
    up_data = up_resp.json()
    assert up_data["source"] == "custom"
    assert up_data["width"] == 640
    assert up_data["height"] == 360

    # Reset back to default
    reset_resp = await client.post(f"/api/projects/{pid}/video/background/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["source"] == "default"
    assert reset_resp.json()["width"] == 1280


@pytest.mark.asyncio
async def test_render_requires_narration_audio(client: httpx.AsyncClient) -> None:
    created = (await client.post("/api/projects", json={"title": "No Audio"})).json()
    pid = created["id"]

    resp = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"export_preset": "keep_original"},
    )
    assert resp.status_code == 404
    body = resp.json()
    assert body["error_code"] == "AUDIO_NOT_FOUND"
    assert body["message_en"]
    assert body["message_vi"]
    assert body["trace_id"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("preset", "expected_w", "expected_h"),
    [
        ("keep_original", 320, 240),
        ("youtube_16_9", 1920, 1080),
        ("tiktok_9_16", 1080, 1920),
    ],
)
async def test_strict_video_framing_presets(
    client: httpx.AsyncClient,
    tmp_path: Path,
    preset: str,
    expected_w: int,
    expected_h: int,
) -> None:
    composer = client._test_app.state.video_composer  # type: ignore[attr-defined]
    storage = client._test_app.state.storage  # type: ignore[attr-defined]

    created = (await client.post("/api/projects", json={"title": f"Render {preset}"})).json()
    pid = created["id"]

    # Upload small 2s 320x240 clip so test runs fast across all 3 presets
    clip = tmp_path / f"clip_{preset}.mp4"
    _create_test_mp4(composer.ffmpeg_path, clip, width=320, height=240, duration_sec=2.0)
    up = await client.post(
        f"/api/projects/{pid}/video/background",
        files={"file": (clip.name, clip.read_bytes(), "video/mp4")},
    )
    assert up.status_code == 200

    # Place 5s silent WAV narration
    wav_path = storage.ensure_project_dir(pid) / "narration.wav"
    _create_silent_wav(wav_path, duration_sec=5.0)
    await client.patch(
        f"/api/projects/{pid}",
        json={"audio_path": str(wav_path), "audio_duration_sec": 5.0},
    )

    render_resp = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"export_preset": preset},
    )
    assert render_resp.status_code == 202
    job_id = render_resp.json()["job_id"]

    final_event = await _wait_for_render_job(client, job_id)
    assert final_event["status"] == "completed", f"Render failed: {final_event}"

    res = final_event["result"]
    assert res["width"] == expected_w
    assert res["height"] == expected_h
    assert res["loop_count"] == math.ceil(5.0 / 2.0)

    out_path = Path(res["output_path"])
    assert out_path.exists()
    probed = composer.probe(out_path, use_cache=False)
    assert probed.width == expected_w
    assert probed.height == expected_h
    assert 4.5 <= probed.duration_sec <= 5.5

    # Verify output endpoint & download header
    out_resp = await client.get(f"/api/projects/{pid}/video/output?download=true")
    assert out_resp.status_code == 200
    assert "video/mp4" in out_resp.headers["content-type"]

    # Verify project status & step_metrics
    proj = (await client.get(f"/api/projects/{pid}")).json()
    assert proj["status"] == "completed"
    assert proj["export_preset"] == preset
    metrics = await client._test_app.state.projects_repo.get_step_metrics(pid)  # type: ignore[attr-defined]
    assert any(m["step_name"] == "render" for m in metrics)


@pytest.mark.asyncio
async def test_external_video_with_audio_renders_without_hang_and_zero_black_frames(
    client: httpx.AsyncClient,
    tmp_path: Path,
) -> None:
    composer = client._test_app.state.video_composer  # type: ignore[attr-defined]
    storage = client._test_app.state.storage  # type: ignore[attr-defined]

    created = (await client.post("/api/projects", json={"title": "External Audio Clip"})).json()
    pid = created["id"]

    # Create an external H.264 MP4 WITH a stereo AAC audio track (reproduces Issue #1)
    ext_clip = tmp_path / "external_with_audio.mp4"
    subprocess.run(
        [
            composer.ffmpeg_path,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=320x240:d=1.5:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ac",
            "2",
            str(ext_clip),
        ],
        check=True,
        capture_output=True,
    )

    up = await client.post(
        f"/api/projects/{pid}/video/background",
        files={"file": (ext_clip.name, ext_clip.read_bytes(), "video/mp4")},
    )
    assert up.status_code == 200

    wav_path = storage.ensure_project_dir(pid) / "narration.wav"
    _create_silent_wav(wav_path, duration_sec=4.5)
    await client.patch(
        f"/api/projects/{pid}",
        json={"audio_path": str(wav_path), "audio_duration_sec": 4.5},
    )

    render_resp = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"export_preset": "keep_original"},
    )
    assert render_resp.status_code == 202
    job_id = render_resp.json()["job_id"]

    final_event = await _wait_for_render_job(client, job_id)
    assert final_event["status"] == "completed", f"Render failed: {final_event}"
    out_path = Path(final_event["result"]["output_path"])
    assert out_path.exists()

    # Verify zero black frames across loop boundaries (Issue #7)
    bd = subprocess.run(
        [
            composer.ffmpeg_path,
            "-hide_banner",
            "-i",
            str(out_path),
            "-vf",
            "blackdetect=d=0.02:pix_th=0.10",
            "-an",
            "-f",
            "null",
            "-",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "blackdetect" not in bd.stderr


@pytest.mark.asyncio
async def test_cancel_video_render_job(client: httpx.AsyncClient, tmp_path: Path) -> None:
    import asyncio

    composer = client._test_app.state.video_composer  # type: ignore[attr-defined]
    storage = client._test_app.state.storage  # type: ignore[attr-defined]

    created = (await client.post("/api/projects", json={"title": "Cancel Render"})).json()
    pid = created["id"]

    clip = tmp_path / "clip_cancel.mp4"
    _create_test_mp4(composer.ffmpeg_path, clip, width=320, height=240, duration_sec=1.5)
    await client.post(
        f"/api/projects/{pid}/video/background",
        files={"file": (clip.name, clip.read_bytes(), "video/mp4")},
    )

    wav_path = storage.ensure_project_dir(pid) / "narration.wav"
    _create_silent_wav(wav_path, duration_sec=12.0)
    await client.patch(
        f"/api/projects/{pid}",
        json={"audio_path": str(wav_path), "audio_duration_sec": 12.0},
    )

    render_resp = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"export_preset": "youtube_16_9"},
    )
    assert render_resp.status_code == 202
    job_id = render_resp.json()["job_id"]

    await asyncio.sleep(0.15)
    cancel_resp = await client.post(f"/api/jobs/{job_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    await asyncio.sleep(0.4)
    assert not client._test_app.state.jobs.heavy_job_semaphore.locked()  # type: ignore[attr-defined]
