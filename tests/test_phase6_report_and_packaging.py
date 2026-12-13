from __future__ import annotations

import importlib.util
import math
import struct
import sys
import time
import wave
from pathlib import Path

import httpx
import pytest

from backend import config as backend_config
from backend.routers import report as report_router


def _load_desktop_app():
    spec = importlib.util.spec_from_file_location(
        "looptalr_desktop_app",
        Path(__file__).resolve().parent.parent / "packaging" / "desktop_app.py",
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


desktop_app = _load_desktop_app()


def _write_silent_wav(path: Path, duration_sec: float = 1.0, sample_rate: int = 16000) -> None:
    num_frames = int(duration_sec * sample_rate)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = b"".join(
            struct.pack("<h", int(400 * math.sin(2 * math.pi * 440 * i / sample_rate)))
            for i in range(num_frames)
        )
        wf.writeframes(frames)


@pytest.mark.asyncio
async def test_report_not_found_and_latency(client: httpx.AsyncClient) -> None:
    resp_404 = await client.get("/api/projects/nonexistent-id/report")
    assert resp_404.status_code == 404
    body_404 = resp_404.json()
    assert body_404["error_code"] == "PROJECT_NOT_FOUND"
    assert "trace_id" in body_404

    created = (await client.post("/api/projects", json={"title": "Latency Test", "story_source": "paste"})).json()
    pid = created["id"]

    t0 = time.perf_counter()
    resp = await client.get(f"/api/projects/{pid}/report")
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert resp.status_code == 200
    assert elapsed_ms < 200.0

    data = resp.json()
    assert data["ai_used"] is False
    assert data["total_tokens"] == 0
    assert [s["step_name"] for s in data["steps"]] == ["story", "narrator", "background", "render"]
    assert data["output_video"]["ready"] is False


@pytest.mark.asyncio
async def test_report_aggregates_metrics_tokens_and_output_video(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    repo = app.state.projects_repo
    storage = app.state.storage

    created = (await client.post("/api/projects", json={"title": "Full Report", "story_source": "ai"})).json()
    pid = created["id"]

    await repo.update(
        pid,
        {
            "story_text": "Một câu chuyện cổ tích ấm áp dưới ánh trăng.",
            "llm_model": "qwen2.5:3b",
            "prompt_tokens": 320,
            "completion_tokens": 1280,
            "export_preset": "youtube_16_9",
            "status": "completed",
        },
    )

    await repo.record_step_metric(pid, "story", "2026-01-01T00:00:00Z", "2026-01-01T00:00:05Z", 5000, {"source": "ai"})
    await repo.record_step_metric(pid, "narrator", "2026-01-01T00:00:06Z", "2026-01-01T00:00:14Z", 8000, {"engine": "piper"})
    await repo.record_step_metric(pid, "background", "2026-01-01T00:00:15Z", "2026-01-01T00:00:17Z", 2000, {"source": "default"})
    await repo.record_step_metric(
        pid,
        "render",
        "2026-01-01T00:00:18Z",
        "2026-01-01T00:00:22Z",
        4000,
        {"width": 1920, "height": 1080, "duration_sec": 3.5, "fps": 30.0, "file_size_bytes": 4096},
    )

    proj_dir = storage.ensure_project_dir(pid)
    out_file = proj_dir / "output.mp4"
    out_file.write_bytes(b"fake-mp4-bytes")
    await repo.update(pid, {"output_video_path": str(out_file)})

    resp = await client.get(f"/api/projects/{pid}/report")
    assert resp.status_code == 200
    data = resp.json()

    assert data["ai_used"] is True
    assert data["llm_model"] == "qwen2.5:3b"
    assert data["prompt_tokens"] == 320
    assert data["completion_tokens"] == 1280
    assert data["total_tokens"] == 1600
    assert data["total_duration_ms"] == 19000

    steps_by_name = {s["step_name"]: s for s in data["steps"]}
    assert steps_by_name["story"]["duration_ms"] == 5000
    assert steps_by_name["narrator"]["duration_ms"] == 8000
    assert steps_by_name["background"]["duration_ms"] == 2000
    assert steps_by_name["render"]["duration_ms"] == 4000

    out = data["output_video"]
    assert out["ready"] is True
    assert out["width"] == 1920
    assert out["height"] == 1080
    assert out["duration_sec"] == 3.5
    assert out["file_size_bytes"] == 4096
    assert out["stream_url"] == f"/api/projects/{pid}/video/output"
    assert out["download_url"] == f"/api/projects/{pid}/video/output?download=true"


@pytest.mark.asyncio
async def test_open_folder_endpoint_calls_helper(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened_paths: list[Path] = []

    def _fake_open(folder: Path) -> None:
        opened_paths.append(folder)

    monkeypatch.setattr(report_router, "open_local_folder", _fake_open)

    resp_404 = await client.post("/api/projects/missing-id/open-folder")
    assert resp_404.status_code == 404

    created = (await client.post("/api/projects", json={"title": "Folder Test"})).json()
    pid = created["id"]

    resp = await client.post(f"/api/projects/{pid}/open-folder")
    assert resp.status_code == 200
    body = resp.json()
    assert body["opened"] is True
    assert len(opened_paths) == 1
    assert opened_paths[0].exists()
    assert str(opened_paths[0]) == body["folder_path"]


def test_get_bundle_root_dev_and_frozen(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    dev_root = backend_config.get_bundle_root()
    assert (dev_root / "backend" / "config.py").exists()

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert backend_config.get_bundle_root() == tmp_path


def test_desktop_app_free_port_and_smoke_test(tmp_path: Path) -> None:
    port = desktop_app.find_free_port()
    assert 1024 <= port <= 65535
    assert desktop_app.run_smoke_test(data_dir=tmp_path / "desktop_smoke") is True


def test_desktop_app_icons_and_packaging_specs() -> None:
    root = Path(__file__).resolve().parent.parent
    ico_path = root / "assets" / "icon.ico"
    icns_path = root / "assets" / "icon.icns"
    assert ico_path.is_file() and ico_path.stat().st_size > 1000
    assert icns_path.is_file() and icns_path.stat().st_size > 1000

    spec_text = (root / "packaging" / "looptalr.spec").read_text(encoding="utf-8")
    assert "icon.ico" in spec_text
    assert "icon.icns" in spec_text
    assert "faster_whisper" in spec_text

    wxs_text = (root / "packaging" / "looptalr.wxs").read_text(encoding="utf-8")
    assert "LoopTalrIcon.ico" in wxs_text
    assert "ARPPRODUCTICON" in wxs_text


def test_macos_packaging_spec_and_dmg_script() -> None:
    root = Path(__file__).resolve().parent.parent
    spec_text = (root / "packaging" / "looptalr.spec").read_text(encoding="utf-8")
    assert "IS_DARWIN" in spec_text
    assert "upx=not IS_DARWIN" in spec_text
    assert "webview.platforms.cocoa" in spec_text
    assert "NSPrincipalClass" in spec_text
    assert "libharfbuzz" in spec_text

    app_text = (root / "packaging" / "desktop_app.py").read_text(encoding="utf-8")
    assert "ImageFont.truetype" in app_text

    dmg_bytes = (root / "packaging" / "build_macos_dmg.sh").read_bytes()
    assert b"\r\n" not in dmg_bytes
    dmg_text = dmg_bytes.decode("utf-8")
    assert "xattr -cr \"dist/LoopTalr.app\"" in dmg_text
    assert "codesign --force --deep --sign - \"dist/LoopTalr.app\"" in dmg_text
    assert "codesign --verify --deep --strict" in dmg_text
    assert "--smoke-test" in dmg_text
    assert "ditto \"dist/LoopTalr.app\"" in dmg_text
    assert 'cp -R "dist/LoopTalr.app"' not in dmg_text
    assert "xattr -cr /Applications/LoopTalr.app" in dmg_text
