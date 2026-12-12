from __future__ import annotations

import asyncio
import json
import logging
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
import psutil

from backend.core.errors import AppError
from backend.providers.llm.base import LLMChunk, SamplingConfig, stream_outline_guided_story
from backend.providers.llm.downloads import (
    download_file_resumable,
    extract_llama_archive,
    get_runtime_asset_candidates,
    resolve_llama_release_asset,
)

logger = logging.getLogger("looptalr.llm.llama_server")

MIN_DOWNLOAD_DISK_MB = 6144.0
STARTUP_TIMEOUT_SEC = 60.0


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        return int(sock.getsockname()[1])


class ManagedLlamaServerProvider:
    """On-demand managed llama.cpp server (`llama-server`) with resumable GGUF download."""

    def __init__(
        self,
        data_dir: Path,
        *,
        release_tag: str = "latest",
        model_filename: str = "gemma-4-E4B-it-Q4_K_M.gguf",
        model_url: str = "https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF/resolve/main/gemma-4-E4B-it-Q4_K_M.gguf",
        idle_timeout_sec: int = 300,
        default_model: str = "gemma-4-e4b",
    ) -> None:
        self.data_dir = Path(data_dir)
        self.release_tag = release_tag
        self.model_filename = model_filename
        self.model_url = model_url
        self.idle_timeout_sec = idle_timeout_sec
        self.default_model = default_model

        self.runtime_dir = self.data_dir / "bin" / "llama-server"
        self.models_dir = self.data_dir / "models" / "llm"
        self.model_path = self.models_dir / self.model_filename
        self._stderr_log_path = self.data_dir / "logs" / "llama-server.log"

        self._process: subprocess.Popen[bytes] | None = None
        self._stderr_file: Any = None
        self._port: int | None = None
        self._idle_task: asyncio.Task[None] | None = None
        self._last_used_at: float = 0.0
        self._lifecycle_lock = asyncio.Lock()

    def _close_stderr_file(self) -> None:
        if self._stderr_file is not None:
            try:
                self._stderr_file.close()
            except Exception:
                pass
            self._stderr_file = None

    def _read_manifest(self) -> dict[str, Any]:
        manifest_path = self.runtime_dir / "manifest.json"
        if not manifest_path.is_file():
            return {}
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def get_binary_path(self) -> Path | None:
        manifest = self._read_manifest()
        rel = manifest.get("binary_relpath")
        if isinstance(rel, str) and rel:
            candidate = self.runtime_dir / rel
            if candidate.is_file():
                return candidate
        exe_name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
        matches = list(self.runtime_dir.rglob(exe_name)) if self.runtime_dir.exists() else []
        return matches[0] if matches and matches[0].is_file() else None

    def is_runtime_ready(self) -> bool:
        return self.get_binary_path() is not None

    def is_model_ready(self) -> bool:
        return self.model_path.is_file() and self.model_path.stat().st_size > 0

    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None and self._port is not None

    def get_status(self) -> dict[str, Any]:
        manifest = self._read_manifest()
        return {
            "runtime_ready": self.is_runtime_ready(),
            "model_ready": self.is_model_ready(),
            "running": self.is_running(),
            "variant": manifest.get("variant"),
            "release_tag": manifest.get("release_tag"),
            "model": self.default_model,
        }

    def _check_disk_before_download(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        free_mb = round(psutil.disk_usage(str(self.data_dir)).free / (1024 * 1024), 1)
        if free_mb < MIN_DOWNLOAD_DISK_MB:
            raise AppError(
                error_code="RESOURCE_LOW",
                status_code=507,
                message_en=f"Free disk space is too low ({free_mb:.0f} MB < {MIN_DOWNLOAD_DISK_MB:.0f} MB) for initial AI setup.",
                message_vi=f"Dung lượng ổ đĩa trống quá thấp ({free_mb:.0f} MB < {MIN_DOWNLOAD_DISK_MB:.0f} MB) để tải AI.",
                suggestion_en="Free up at least 6 GB of disk space or switch to Paste Pre-written Story.",
                suggestion_vi="Hãy giải phóng ít nhất 6 GB dung lượng hoặc chuyển sang chế độ Dán Truyện.",
            )

    def _cancel_idle_timer(self) -> None:
        if self._idle_task is not None and not self._idle_task.done():
            self._idle_task.cancel()
        self._idle_task = None

    def _schedule_idle_unload(self) -> None:
        self._cancel_idle_timer()
        if self.idle_timeout_sec <= 0:
            return
        self._last_used_at = time.monotonic()

        async def _watchdog() -> None:
            try:
                await asyncio.sleep(self.idle_timeout_sec)
                if time.monotonic() - self._last_used_at >= self.idle_timeout_sec:
                    await self.unload()
            except asyncio.CancelledError:
                return

        try:
            loop = asyncio.get_running_loop()
            self._idle_task = loop.create_task(_watchdog())
        except RuntimeError:
            pass

    async def unload(self) -> None:
        """Terminate the managed llama-server subprocess cleanly."""
        self._cancel_idle_timer()
        async with self._lifecycle_lock:
            proc = self._process
            self._process = None
            self._port = None
            if proc is None:
                self._close_stderr_file()
                return
            if proc.poll() is None:
                try:
                    proc.terminate()
                    await asyncio.to_thread(proc.wait, 5)
                except Exception:
                    try:
                        proc.kill()
                        await asyncio.to_thread(proc.wait, 3)
                    except Exception:
                        pass
            self._close_stderr_file()
            logger.info("Managed llama-server unloaded")

    async def _download_runtime(
        self,
        variant_token: str,
        queue: asyncio.Queue[LLMChunk | None],
    ) -> Path:
        timeout = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=10.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            asset = await resolve_llama_release_asset(self.release_tag, variant_token, client)
            archive_path = self.data_dir / "bin" / asset["name"]

            async def _on_progress(downloaded: int, total: int) -> None:
                pct = 2.0 + (downloaded / total) * 13.0 if total > 0 else 5.0
                mb_done = downloaded / (1024 * 1024)
                mb_total = total / (1024 * 1024) if total > 0 else 0.0
                msg_en = (
                    f"Downloading local AI engine ({mb_done:.0f} / {mb_total:.0f} MB)..."
                    if mb_total > 0
                    else "Downloading local AI engine..."
                )
                msg_vi = (
                    f"Đang tải bộ chạy AI cục bộ ({mb_done:.0f} / {mb_total:.0f} MB)..."
                    if mb_total > 0
                    else "Đang tải bộ chạy AI cục bộ..."
                )
                await queue.put(
                    LLMChunk(
                        stage="downloading_runtime",
                        progress=round(min(15.0, pct), 1),
                        message_en=msg_en,
                        message_vi=msg_vi,
                    )
                )

            await download_file_resumable(
                asset["url"],
                archive_path,
                client=client,
                on_progress=_on_progress,
                expected_sha256=asset.get("sha256"),
            )

        binary_path = await asyncio.to_thread(
            extract_llama_archive,
            archive_path,
            self.runtime_dir,
            release_tag=asset["tag"],
            variant=variant_token,
        )
        archive_path.unlink(missing_ok=True)
        return binary_path

    async def _download_model(self, queue: asyncio.Queue[LLMChunk | None]) -> Path:
        timeout = httpx.Timeout(connect=10.0, read=300.0, write=10.0, pool=10.0)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            async def _on_progress(downloaded: int, total: int) -> None:
                pct = 15.0 + (downloaded / total) * 75.0 if total > 0 else 25.0
                gb_done = downloaded / (1024 * 1024 * 1024)
                gb_total = total / (1024 * 1024 * 1024) if total > 0 else 0.0
                msg_en = (
                    f"Downloading Vietnamese story model ({gb_done:.2f} / {gb_total:.2f} GB)..."
                    if gb_total > 0
                    else "Downloading Vietnamese story model..."
                )
                msg_vi = (
                    f"Đang tải mô hình viết truyện ({gb_done:.2f} / {gb_total:.2f} GB)..."
                    if gb_total > 0
                    else "Đang tải mô hình viết truyện..."
                )
                await queue.put(
                    LLMChunk(
                        stage="downloading_model",
                        progress=round(min(90.0, pct), 1),
                        message_en=msg_en,
                        message_vi=msg_vi,
                    )
                )

            return await download_file_resumable(
                self.model_url,
                self.model_path,
                client=client,
                on_progress=_on_progress,
            )

    def _resolve_context_size(self) -> int:
        try:
            avail_bytes = psutil.virtual_memory().available
            return 12288 if avail_bytes > 8 * 1024 * 1024 * 1024 else 8192
        except Exception:
            return 8192

    def _spawn_process(self, binary_path: Path, port: int) -> subprocess.Popen[bytes]:
        self._close_stderr_file()
        self._stderr_log_path.parent.mkdir(parents=True, exist_ok=True)
        self._stderr_file = open(self._stderr_log_path, "wb")
        ctx_size = self._resolve_context_size()
        cmd = [
            str(binary_path),
            "-m",
            str(self.model_path),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "-c",
            str(ctx_size),
            "--cache-type-k",
            "q8_0",
            "--cache-type-v",
            "q8_0",
            "--jinja",
            "-ngl",
            "auto",
        ]
        kwargs: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": self._stderr_file,
            "cwd": str(binary_path.parent),
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return subprocess.Popen(cmd, **kwargs)

    async def _wait_for_server(self, proc: subprocess.Popen[bytes], port: int) -> bool:
        deadline = time.monotonic() + STARTUP_TIMEOUT_SEC
        url = f"http://127.0.0.1:{port}/health"
        async with httpx.AsyncClient(timeout=2.0) as client:
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    return False
                try:
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        return True
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.25)
        return False

    async def _start_server(self, queue: asyncio.Queue[LLMChunk | None]) -> int:
        async with self._lifecycle_lock:
            if self.is_running() and self._port is not None:
                return self._port

            binary_path = self.get_binary_path()
            if binary_path is None:
                raise AppError(
                    error_code="LLM_RUNTIME_MISSING",
                    status_code=503,
                    message_en="Built-in AI engine binary was not found.",
                    message_vi="Không tìm thấy tệp thực thi bộ chạy AI tích hợp.",
                    suggestion_en="Try generating again to re-download the AI engine.",
                    suggestion_vi="Hãy thử tạo lại để tải lại bộ chạy AI.",
                )

            port = _find_free_port()
            proc = self._spawn_process(binary_path, port)
            ready = await self._wait_for_server(proc, port)

            if not ready:
                stderr_tail = ""
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        await asyncio.to_thread(proc.wait, 3)
                    except Exception:
                        proc.kill()
                self._close_stderr_file()
                if self._stderr_log_path.is_file():
                    try:
                        stderr_tail = self._stderr_log_path.read_bytes()[-400:].decode("utf-8", errors="ignore")
                    except Exception:
                        pass

                manifest = self._read_manifest()
                candidates = get_runtime_asset_candidates()
                current_variant = manifest.get("variant")
                if current_variant == "bin-win-vulkan-x64" and "bin-win-cpu-x64" in candidates:
                    logger.warning(
                        "Vulkan llama-server failed to start (%s); falling back to CPU build",
                        stderr_tail or "health timeout",
                    )
                    await queue.put(
                        LLMChunk(
                            stage="downloading_runtime",
                            progress=5.0,
                            message_en="GPU driver unavailable; switching to CPU AI engine...",
                            message_vi="Không dùng được GPU; đang chuyển sang bộ chạy AI CPU...",
                        )
                    )
                    cpu_binary = await self._download_runtime("bin-win-cpu-x64", queue)
                    port = _find_free_port()
                    proc = self._spawn_process(cpu_binary, port)
                    ready = await self._wait_for_server(proc, port)

            if not ready:
                if proc.poll() is None:
                    proc.kill()
                raise AppError(
                    error_code="LLM_STARTUP_FAILED",
                    status_code=503,
                    message_en="Failed to start the built-in local AI engine.",
                    message_vi="Không thể khởi động bộ chạy AI cục bộ tích hợp.",
                    suggestion_en="Check available RAM or switch to Paste Pre-written Story mode.",
                    suggestion_vi="Kiểm tra RAM khả dụng hoặc chuyển sang chế độ Dán Truyện.",
                )

            self._process = proc
            self._port = port
            return port

    async def _ensure_ready(self, queue: asyncio.Queue[LLMChunk | None]) -> int:
        if not self.is_runtime_ready() or not self.is_model_ready():
            self._check_disk_before_download()

        if not self.is_runtime_ready():
            await queue.put(
                LLMChunk(
                    stage="downloading_runtime",
                    progress=2.0,
                    message_en="Downloading local AI engine...",
                    message_vi="Đang tải bộ chạy AI cục bộ...",
                )
            )
            candidates = get_runtime_asset_candidates()
            await self._download_runtime(candidates[0], queue)

        if not self.is_model_ready():
            await queue.put(
                LLMChunk(
                    stage="downloading_model",
                    progress=15.0,
                    message_en="Downloading Vietnamese story model (~4.98 GB)...",
                    message_vi="Đang tải mô hình viết truyện tiếng Việt (~4,98 GB)...",
                )
            )
            await self._download_model(queue)

        if not self.is_running():
            await queue.put(
                LLMChunk(
                    stage="starting_runtime",
                    progress=92.0,
                    message_en="Starting local AI engine...",
                    message_vi="Đang khởi động bộ chạy AI cục bộ...",
                )
            )
        return await self._start_server(queue)

    async def _stream_chat_once(
        self,
        port: int,
        target_model: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        sampling: SamplingConfig | None = None,
    ) -> AsyncIterator[LLMChunk]:
        cfg = sampling or SamplingConfig.for_scene()
        payload: dict[str, Any] = {
            "model": target_model,
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_tokens": max_tokens,
            "temperature": cfg.temperature,
            "top_p": cfg.top_p,
            "min_p": cfg.min_p,
            "repeat_penalty": cfg.repeat_penalty,
            "repeat_last_n": cfg.repeat_last_n,
            "presence_penalty": cfg.presence_penalty,
            "frequency_penalty": cfg.frequency_penalty,
            "dry_multiplier": cfg.dry_multiplier,
            "dry_base": cfg.dry_base,
            "dry_allowed_length": cfg.dry_allowed_length,
            "dry_penalty_last_n": cfg.dry_penalty_last_n,
            "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": cfg.enable_thinking},
            "messages": messages,
        }
        if cfg.json_mode:
            payload["response_format"] = {"type": "json_object"}

        timeout = httpx.Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0)
        prompt_tokens = 0
        completion_tokens = 0

        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json=payload,
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    stripped = line.strip()
                    if not stripped or not stripped.startswith("data:"):
                        continue
                    data_str = stripped[5:].strip()
                    if data_str == "[DONE]":
                        yield LLMChunk(
                            done=True,
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            model=target_model,
                        )
                        return

                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    usage = data.get("usage")
                    if isinstance(usage, dict):
                        prompt_tokens = int(usage.get("prompt_tokens") or prompt_tokens)
                        completion_tokens = int(usage.get("completion_tokens") or completion_tokens)

                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content") or ""
                    if content:
                        yield LLMChunk(text=content, model=target_model)

        yield LLMChunk(
            done=True,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            model=target_model,
        )

    async def generate_story_stream(
        self,
        prompt: str,
        *,
        length: str = "medium",
        target_words: int | None = None,
        model: str | None = None,
        max_words: int = 0,
        memory_store: Any | None = None,
        resume_from_scene: int | None = None,
    ) -> AsyncIterator[LLMChunk]:
        target_model = model or self.default_model

        queue: asyncio.Queue[LLMChunk | None] = asyncio.Queue()

        async def _prepare() -> int:
            try:
                return await self._ensure_ready(queue)
            finally:
                await queue.put(None)

        prep_task = asyncio.create_task(_prepare())
        while True:
            item = await queue.get()
            if item is None:
                break
            yield item
        port = await prep_task

        yield LLMChunk(
            stage="generating",
            progress=95.0,
            message_en="Generating Vietnamese story...",
            message_vi="Đang tạo truyện tiếng Việt...",
        )

        try:
            async for chunk in stream_outline_guided_story(
                prompt,
                length=length,
                target_words=target_words,
                model_name=target_model,
                max_words=max_words,
                memory_store=memory_store,
                resume_from_scene=resume_from_scene,
                stream_once_fn=lambda msgs, max_toks, cfg: self._stream_chat_once(
                    port, target_model, msgs, max_toks, cfg
                ),
            ):
                yield chunk
        except AppError:
            raise
        except httpx.HTTPError as exc:
            logger.warning("Managed llama-server streaming failed: %s", exc)
            raise AppError(
                error_code="LLM_STREAM_ERROR",
                status_code=502,
                message_en="Connection to local AI engine was interrupted while generating.",
                message_vi="Kết nối tới bộ chạy AI cục bộ bị gián đoạn trong khi tạo truyện.",
                suggestion_en="Try generating again or switch to Paste Pre-written Story mode.",
                suggestion_vi="Hãy thử tạo lại hoặc chuyển sang chế độ Dán Truyện Có Sẵn.",
            ) from exc
        finally:
            self._schedule_idle_unload()
