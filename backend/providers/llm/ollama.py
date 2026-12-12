from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator

import httpx

from backend.core.errors import AppError
from backend.providers.llm.base import (
    LLMChunk,
    SamplingConfig,
    build_vietnamese_story_prompt,
    stream_outline_guided_story,
)

logger = logging.getLogger("looptalr.llm.ollama")

_build_system_prompt = build_vietnamese_story_prompt


class OllamaLLMProvider:
    """Local Ollama streaming provider with on-demand model pull."""

    def __init__(self, base_url: str = "http://127.0.0.1:11434", default_model: str = "qwen2.5:3b") -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model

    async def _list_local_models(self) -> set[str]:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(connect=3.0, read=5.0, write=5.0, pool=3.0)) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                models = resp.json().get("models", [])
                return {m.get("name", "") for m in models if isinstance(m, dict) and m.get("name")}
        except httpx.HTTPError as exc:
            logger.warning("Ollama unreachable at %s: %s", self.base_url, exc)
            raise AppError(
                error_code="OLLAMA_UNAVAILABLE",
                status_code=503,
                message_en="Local Ollama server is not running.",
                message_vi="Máy chủ Ollama cục bộ chưa được bật.",
                suggestion_en="Start Ollama locally or switch to Paste Story mode.",
                suggestion_vi="Hãy khởi động Ollama trên máy hoặc chuyển sang chế độ Dán truyện có sẵn.",
            ) from exc

    @staticmethod
    def _has_model(installed: set[str], target_model: str) -> bool:
        if target_model in installed:
            return True
        if ":" not in target_model:
            return any(name == target_model or name.startswith(f"{target_model}:") for name in installed)
        return False

    async def _pull_model_stream(self, target_model: str) -> AsyncIterator[LLMChunk]:
        timeout = httpx.Timeout(connect=5.0, read=300.0, write=10.0, pool=5.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/pull",
                json={"name": target_model, "stream": True},
            ) as resp:
                resp.raise_for_status()
                last_pct = -1.0
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if data.get("error"):
                        raise AppError(
                            error_code="OLLAMA_PULL_FAILED",
                            status_code=502,
                            message_en=f"Failed to download Ollama model '{target_model}': {data['error']}",
                            message_vi=f"Không thể tải mô hình Ollama '{target_model}': {data['error']}",
                            suggestion_en="Check your internet connection for first-time model download, or use Paste Story.",
                            suggestion_vi="Kiểm tra kết nối mạng cho lần tải đầu tiên, hoặc dùng chế độ Dán truyện.",
                        )
                    total = data.get("total") or 0
                    completed = data.get("completed") or 0
                    pct = round((completed / total) * 100.0, 1) if total > 0 else 5.0
                    if pct - last_pct >= 2.0 or data.get("status") == "success":
                        last_pct = pct
                        yield LLMChunk(
                            stage="pulling_model",
                            progress=min(99.0, max(1.0, pct)),
                            message_en=f"Downloading {target_model} ({pct:.0f}%)...",
                            message_vi=f"Đang tải mô hình {target_model} ({pct:.0f}%)...",
                            model=target_model,
                        )

    async def _stream_chat_once(
        self,
        target_model: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        sampling: SamplingConfig | None = None,
    ) -> AsyncIterator[LLMChunk]:
        cfg = sampling or SamplingConfig.for_scene()
        payload: dict[str, Any] = {
            "model": target_model,
            "stream": True,
            "options": {
                "num_ctx": 8192,
                "num_predict": max_tokens,
                "temperature": cfg.temperature,
                "top_p": cfg.top_p,
                "min_p": cfg.min_p,
                "repeat_penalty": max(cfg.repeat_penalty, 1.07),
                "repeat_last_n": cfg.repeat_last_n,
                "presence_penalty": cfg.presence_penalty,
                "frequency_penalty": cfg.frequency_penalty,
            },
            "messages": messages,
        }
        if cfg.json_mode:
            payload["format"] = "json"

        timeout = httpx.Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0)
        prompt_tokens = 0
        completion_tokens = 0

        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if data.get("error"):
                        raise AppError(
                            error_code="OLLAMA_GENERATION_FAILED",
                            status_code=502,
                            message_en=f"Ollama error: {data['error']}",
                            message_vi=f"Lỗi từ Ollama: {data['error']}",
                            suggestion_en="Verify the Ollama model is intact or try again.",
                            suggestion_vi="Kiểm tra lại mô hình Ollama hoặc thử lại.",
                        )

                    content = (data.get("message") or {}).get("content", "")
                    if content:
                        yield LLMChunk(text=content, model=target_model)

                    if data.get("done"):
                        prompt_tokens = int(data.get("prompt_eval_count") or prompt_tokens)
                        completion_tokens = int(data.get("eval_count") or completion_tokens)
                        yield LLMChunk(
                            done=True,
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            model=target_model,
                        )
                        return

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

        installed = await self._list_local_models()
        if not self._has_model(installed, target_model):
            async for status_chunk in self._pull_model_stream(target_model):
                yield status_chunk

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
                    target_model, msgs, max_toks, cfg
                ),
            ):
                yield chunk
        except AppError:
            raise
        except httpx.HTTPError as exc:
            logger.warning("Ollama streaming failed: %s", exc)
            raise AppError(
                error_code="OLLAMA_STREAM_ERROR",
                status_code=502,
                message_en="Connection to local Ollama was interrupted while generating.",
                message_vi="Kết nối tới Ollama cục bộ bị gián đoạn trong khi tạo truyện.",
                suggestion_en="Ensure Ollama is running and try generating again.",
                suggestion_vi="Đảm bảo Ollama vẫn đang chạy và thử tạo lại.",
            ) from exc

    async def unload(self) -> None:
        """Ollama manages its own server lifecycle."""
        return None
