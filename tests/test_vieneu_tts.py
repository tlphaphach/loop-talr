from __future__ import annotations

import asyncio
import wave
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import numpy as np
import pytest

from backend.core.errors import AppError
from backend.providers.tts import piper as piper_mod
from backend.providers.tts import vieneu as vieneu_mod
from backend.providers.tts.piper import PiperTTSProvider
from backend.providers.tts.vieneu import (
    DEFAULT_VIENEU_VOICE,
    MOSS_CODEC_FILES,
    VIENEU_GRAPH_FILES,
    VieNeuTTSProvider,
)


def test_vieneu_info_default_voice_and_25_presets(tmp_path: Path) -> None:
    provider = VieNeuTTSProvider(tmp_path)
    info = provider.get_info()
    assert info.id == "vieneu"
    assert info.status == "ready"
    assert info.supports_on_demand_download is True
    assert info.install_command is None
    assert info.model_cached is False
    voice_ids = [v.id for v in info.voices]
    assert DEFAULT_VIENEU_VOICE in voice_ids
    assert len(voice_ids) >= 25


@pytest.mark.asyncio
async def test_vieneu_ensure_model_download_and_force_replace(tmp_path: Path) -> None:
    provider = VieNeuTTSProvider(tmp_path)
    downloaded_urls: list[str] = []

    async def _fake_download(url: str, dest: Path, *, client: Any, on_progress: Any = None, **_: Any) -> Path:
        downloaded_urls.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"mock-weights")
        if on_progress is not None:
            on_progress(100, 100)
        return dest

    progress_events: list[tuple[int, int, str]] = []
    with patch.object(vieneu_mod, "download_file_resumable", side_effect=_fake_download):
        await provider.ensure_model(
            on_progress=lambda dl, tot, name: progress_events.append((dl, tot, name)),
        )

    assert provider.is_model_cached() is True
    assert provider.manifest_path.is_file()
    expected_count = len(VIENEU_GRAPH_FILES) + len(MOSS_CODEC_FILES)
    assert len(downloaded_urls) == expected_count
    assert len(progress_events) > 0

    # Cached second call does not re-download
    downloaded_urls.clear()
    with patch.object(vieneu_mod, "download_file_resumable", side_effect=_fake_download):
        await provider.ensure_model()
    assert downloaded_urls == []

    # force_replace=True clears old files and downloads fresh ones
    downloaded_urls.clear()
    with patch.object(vieneu_mod, "download_file_resumable", side_effect=_fake_download):
        await provider.ensure_model(force_replace=True)
    assert len(downloaded_urls) == expected_count
    assert provider.is_model_cached() is True


def test_vieneu_synthesize_chunk_pcm16_and_atempo(tmp_path: Path) -> None:
    provider = VieNeuTTSProvider(tmp_path)

    class _DummyEngine:
        sample_rate = 48_000

        def infer(self, **kwargs: Any) -> np.ndarray:
            t = np.linspace(0.0, 0.5, 24_000, endpoint=False, dtype=np.float32)
            return 0.2 * np.sin(2.0 * np.pi * 440.0 * t)

    provider._engine = _DummyEngine()
    provider._loaded_voice = DEFAULT_VIENEU_VOICE
    provider.is_loaded = True

    out_1x = tmp_path / "out_1x.wav"
    dur_1x = provider.synthesize_chunk("Xin chào.", out_1x, DEFAULT_VIENEU_VOICE, 1.0, {"natural_pause": True})
    assert dur_1x == pytest.approx(0.5, abs=0.05)
    with wave.open(str(out_1x), "rb") as wf:
        assert wf.getsampwidth() == 2  # PCM_16
        assert wf.getframerate() == 48_000

    out_fast = tmp_path / "out_fast.wav"
    dur_fast = provider.synthesize_chunk("Xin chào.", out_fast, DEFAULT_VIENEU_VOICE, 1.5, {"natural_pause": False})
    assert 0.2 < dur_fast < dur_1x


def test_piper_missing_espeak_data_raises_structured_error(tmp_path: Path) -> None:
    provider = PiperTTSProvider(tmp_path)
    provider.models_dir.mkdir(parents=True, exist_ok=True)
    (provider.models_dir / "vi_VN-vais1000-medium.onnx").write_bytes(b"onnx")
    (provider.models_dir / "vi_VN-vais1000-medium.onnx.json").write_text("{}", encoding="utf-8")

    with patch.object(piper_mod, "_resolve_espeak_data_dir", return_value=None):
        with pytest.raises(AppError) as exc_info:
            provider.load("vi_VN-vais1000-medium")
    assert exc_info.value.error_code == "TTS_ENGINE_INIT_FAILED"


@pytest.mark.asyncio
async def test_tts_download_endpoint_returns_202_and_completes(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    provider = app.state.tts_manager.get_provider("vieneu")

    async def _fake_ensure(voice: str | None = None, *, force_replace: bool = False, on_progress: Any = None) -> None:
        if on_progress is not None:
            on_progress(50 * 1024 * 1024, 100 * 1024 * 1024, "vieneu_backbone_shared.data")

    with patch.object(provider, "ensure_model", side_effect=_fake_ensure):
        resp = await client.post(
            "/api/tts/engines/vieneu/download",
            json={"voice": DEFAULT_VIENEU_VOICE, "force_replace": False},
        )
        assert resp.status_code == 202
        job_id = resp.json()["job_id"]

        final_job: dict[str, Any] | None = None
        for _ in range(30):
            jr = await client.get(f"/api/jobs/{job_id}")
            assert jr.status_code == 200
            final_job = jr.json()
            if final_job["status"] in {"completed", "failed"}:
                break
            await asyncio.sleep(0.05)

    assert final_job is not None
    assert final_job["status"] == "completed"
    assert final_job["result"]["engine"] == "vieneu"
