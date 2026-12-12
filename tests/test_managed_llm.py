from __future__ import annotations

import hashlib
import io
import json
import logging
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.logging_config import setup_logging
from backend.main import create_app
from backend.providers.llm.auto import AutoLLMProvider
from backend.providers.llm.base import LLMChunk
from backend.providers.llm.downloads import (
    download_file_resumable,
    extract_llama_archive,
    get_runtime_asset_candidates,
)
from backend.providers.llm.llama_server import ManagedLlamaServerProvider
from backend.providers.llm.ollama import OllamaLLMProvider


def test_runtime_asset_candidates_cross_platform() -> None:
    assert get_runtime_asset_candidates("win32", "AMD64") == ["bin-win-vulkan-x64", "bin-win-cpu-x64"]
    assert get_runtime_asset_candidates("win32", "ARM64") == ["bin-win-cpu-arm64", "bin-win-cpu-x64"]
    assert get_runtime_asset_candidates("darwin", "arm64") == ["bin-macos-arm64"]
    assert get_runtime_asset_candidates("darwin", "x86_64") == ["bin-macos-x64"]
    assert get_runtime_asset_candidates("linux", "x86_64") == ["bin-ubuntu-x64"]


@pytest.mark.asyncio
async def test_download_file_resumable_http_206_and_sha256(tmp_path: Path) -> None:
    payload = b"LoopTalr-GGUF-Test-Payload-1234567890"
    expected_sha = hashlib.sha256(payload).hexdigest()
    dest = tmp_path / "model.gguf"
    part = tmp_path / "model.gguf.part"
    part.write_bytes(payload[:10])

    seen_ranges: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        rng = request.headers.get("range", "")
        seen_ranges.append(rng)
        if rng == "bytes=10-":
            return httpx.Response(
                206,
                content=payload[10:],
                headers={
                    "Content-Length": str(len(payload) - 10),
                    "Content-Range": f"bytes 10-{len(payload) - 1}/{len(payload)}",
                },
            )
        return httpx.Response(200, content=payload, headers={"Content-Length": str(len(payload))})

    transport = httpx.MockTransport(_handler)
    async with httpx.AsyncClient(transport=transport) as client:
        out = await download_file_resumable(
            "https://example.invalid/model.gguf",
            dest,
            client=client,
            expected_sha256=expected_sha,
        )

    assert seen_ranges == ["bytes=10-"]
    assert out == dest
    assert dest.read_bytes() == payload
    assert not part.exists()


def test_extract_llama_archive_zip_and_targz(tmp_path: Path) -> None:
    zip_path = tmp_path / "llama-win.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("build/bin/llama-server.exe", b"MZ-FAKE-EXE")
        zf.writestr("build/bin/ggml.dll", b"DLL")

    target_win = tmp_path / "runtime_win"
    bin_win = extract_llama_archive(zip_path, target_win, release_tag="b5000", variant="bin-win-vulkan-x64")
    assert bin_win.is_file()
    assert bin_win.name == "llama-server.exe"
    manifest = json.loads((target_win / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["variant"] == "bin-win-vulkan-x64"
    assert manifest["release_tag"] == "b5000"

    tgz_path = tmp_path / "llama-mac.tar.gz"
    with tarfile.open(tgz_path, "w:gz") as tf:
        info = tarfile.TarInfo("build/bin/llama-server")
        data = b"MACHO-FAKE-BIN"
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))

    target_mac = tmp_path / "runtime_mac"
    bin_mac = extract_llama_archive(tgz_path, target_mac, release_tag="b5000", variant="bin-macos-arm64")
    assert bin_mac.is_file()
    assert bin_mac.name == "llama-server"


def test_managed_provider_gemma4_defaults_and_spawn_flags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.providers.llm.llama_server import MIN_DOWNLOAD_DISK_MB

    provider = ManagedLlamaServerProvider(data_dir=tmp_path)
    assert provider.model_filename == "gemma-4-E4B-it-Q4_K_M.gguf"
    assert "gemma-4-E4B-it-GGUF" in provider.model_url
    assert provider.default_model == "gemma-4-e4b"
    assert MIN_DOWNLOAD_DISK_MB == 6144.0

    fake_bin = tmp_path / "llama-server.exe"
    fake_bin.write_bytes(b"binary")
    captured_cmd: list[str] = []
    captured_kwargs: dict[str, Any] = {}

    class _FakeProc:
        pass

    def _fake_popen(cmd, **kwargs):
        captured_cmd.extend(cmd)
        captured_kwargs.update(kwargs)
        return _FakeProc()

    monkeypatch.setattr(
        "backend.providers.llm.llama_server.subprocess.Popen",
        _fake_popen,
    )
    provider._spawn_process(fake_bin, 12345)
    assert "--jinja" in captured_cmd
    assert "--cache-type-k" in captured_cmd
    assert "--cache-type-v" in captured_cmd
    assert "q8_0" in captured_cmd
    # stderr must be a log file handle, never subprocess.PIPE (which deadlocks on Windows)
    assert captured_kwargs["stderr"] is not subprocess.PIPE
    assert (tmp_path / "logs" / "llama-server.log").is_file()
    provider._close_stderr_file()


@pytest.mark.asyncio
async def test_managed_provider_vulkan_fallback_and_unload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    provider = ManagedLlamaServerProvider(data_dir=tmp_path)
    provider.runtime_dir.mkdir(parents=True, exist_ok=True)
    exe_name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    fake_bin = provider.runtime_dir / exe_name
    fake_bin.write_bytes(b"binary")
    (provider.runtime_dir / "manifest.json").write_text(
        json.dumps({"release_tag": "b5000", "variant": "bin-win-vulkan-x64", "binary_relpath": exe_name}),
        encoding="utf-8",
    )
    provider.models_dir.mkdir(parents=True, exist_ok=True)
    provider.model_path.write_bytes(b"GGUF")

    class _DummyProc:
        def __init__(self, alive: bool) -> None:
            self._alive = alive
            self.terminated = False
            self.stderr = io.BytesIO(b"vulkan init error")

        def poll(self) -> int | None:
            return None if self._alive else 1

        def terminate(self) -> None:
            self.terminated = True
            self._alive = False

        def kill(self) -> None:
            self._alive = False

        def wait(self, timeout: float | None = None) -> int:
            return 0

    procs = [_DummyProc(alive=False), _DummyProc(alive=True)]
    spawned_bins: list[Path] = []
    downloaded_variants: list[str] = []

    def _fake_spawn(binary_path: Path, port: int) -> Any:
        spawned_bins.append(binary_path)
        return procs.pop(0)

    async def _fake_wait(proc: Any, port: int) -> bool:
        return proc.poll() is None

    async def _fake_download_runtime(variant_token: str, queue: Any) -> Path:
        downloaded_variants.append(variant_token)
        cpu_bin = provider.runtime_dir / exe_name
        cpu_bin.write_bytes(b"cpu-binary")
        return cpu_bin

    monkeypatch.setattr(provider, "_spawn_process", _fake_spawn)
    monkeypatch.setattr(provider, "_wait_for_server", _fake_wait)
    monkeypatch.setattr(provider, "_download_runtime", _fake_download_runtime)
    monkeypatch.setattr("backend.providers.llm.llama_server.get_runtime_asset_candidates", lambda: ["bin-win-vulkan-x64", "bin-win-cpu-x64"])

    import asyncio

    queue: asyncio.Queue[LLMChunk | None] = asyncio.Queue()
    port = await provider._start_server(queue)
    assert port > 0
    assert downloaded_variants == ["bin-win-cpu-x64"]
    assert len(spawned_bins) == 2
    assert provider.is_running()

    await provider.unload()
    assert not provider.is_running()


@pytest.mark.asyncio
async def test_auto_llm_provider_routing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ollama = OllamaLLMProvider()
    managed = ManagedLlamaServerProvider(data_dir=tmp_path)
    calls: list[str] = []

    async def _ollama_stream(prompt: str, **kwargs: Any):
        calls.append("ollama")
        yield LLMChunk(text="Tu Ollama", done=True, model="qwen2.5:3b")

    async def _managed_stream(prompt: str, **kwargs: Any):
        calls.append("managed")
        yield LLMChunk(text="Tu Managed", done=True, model="qwen2.5:3b")

    monkeypatch.setattr(ollama, "generate_story_stream", _ollama_stream)
    monkeypatch.setattr(managed, "generate_story_stream", _managed_stream)

    auto = AutoLLMProvider(ollama, managed, backend_mode="auto")

    async def _up() -> bool:
        return True

    async def _down() -> bool:
        return False

    monkeypatch.setattr(auto, "_is_ollama_running", _up)
    chunks_up = [c async for c in auto.generate_story_stream("hello")]
    assert chunks_up[0].text == "Tu Ollama"

    monkeypatch.setattr(auto, "_is_ollama_running", _down)
    chunks_down = [c async for c in auto.generate_story_stream("hello")]
    assert chunks_down[0].text == "Tu Managed"
    assert calls == ["ollama", "managed"]


def test_health_and_story_status_include_managed_llm_fields(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path))
    with TestClient(app) as client:
        health_resp = client.get("/api/health")
        assert health_resp.status_code == 200
        health_data = health_resp.json()
        assert health_data["llm_backend"] in ("ollama", "managed")
        assert health_data["llm_on_demand_supported"] is True
        assert "llm_runtime_ready" in health_data
        assert "llm_model_ready" in health_data

        story_resp = client.get("/api/story/status")
        assert story_resp.status_code == 200
        story_data = story_resp.json()
        assert story_data["llm_on_demand_supported"] is True
        assert "llm_backend" in story_data


def test_setup_logging_handles_none_stderr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stderr", None)
    setup_logging(tmp_path)
    test_logger = logging.getLogger("looptalr.test_windowed")
    test_logger.info("windowed diagnostic log entry")

    for handler in list(logging.getLogger("looptalr").handlers):
        handler.flush()
        handler.close()
        logging.getLogger("looptalr").removeHandler(handler)

    log_content = (tmp_path / "looptalr.log").read_text(encoding="utf-8")
    assert "windowed diagnostic log entry" in log_content
