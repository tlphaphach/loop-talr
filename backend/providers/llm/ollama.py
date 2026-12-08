from __future__ import annotations

import json
import logging
from typing import AsyncIterator

import httpx

from backend.core.errors import AppError
from backend.providers.llm.base import LLMChunk

logger = logging.getLogger("looptalr.llm.ollama")

LENGTH_TARGETS: dict[str, int] = {
    "short": 1000,
    "medium": 2500,
    "long": 4500,
}


def _build_system_prompt(target_words: int, max_words: int) -> str:
    return (
        "Bạn là một nhà văn kể chuyện tiếng Việt giàu cảm xúc, chuyên viết truyện để đọc thành tiếng (audio story). "
        f"Hãy viết một câu chuyện hoàn chỉnh bằng tiếng Việt tự nhiên, mạch lạc, độ dài khoảng {target_words} từ "
        f"(tuyệt đối không vượt quá {max_words} từ). "
        "Chỉ xuất ra nội dung truyện thuần túy theo từng đoạn văn mượt mà; không dùng tiêu đề markdown (#), "
        "không dùng gạch đầu dòng hay lời bình luận ngoài lề."
    )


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

    async def generate_story_stream(
        self,
        prompt: str,
        *,
        length: str = "medium",
        model: str | None = None,
        max_words: int = 5000,
    ) -> AsyncIterator[LLMChunk]:
        target_model = model or self.default_model
        target_words = min(max_words, LENGTH_TARGETS.get(length, LENGTH_TARGETS["medium"]))

        installed = await self._list_local_models()
        if not self._has_model(installed, target_model):
            async for status_chunk in self._pull_model_stream(target_model):
                yield status_chunk

        system_prompt = _build_system_prompt(target_words, max_words)
        payload = {
            "model": target_model,
            "stream": True,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
        }

        timeout = httpx.Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0)
        word_count = 0
        prompt_tokens = 0
        completion_tokens = 0

        try:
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
                            chunk_words = content.split()
                            if word_count + len(chunk_words) >= max_words:
                                remaining = max(0, max_words - word_count)
                                if remaining > 0:
                                    trimmed = " ".join(chunk_words[:remaining])
                                    yield LLMChunk(text=trimmed, model=target_model)
                                yield LLMChunk(
                                    done=True,
                                    prompt_tokens=int(data.get("prompt_eval_count") or prompt_tokens),
                                    completion_tokens=int(data.get("eval_count") or completion_tokens),
                                    model=target_model,
                                )
                                return
                            word_count += len(chunk_words)
                            yield LLMChunk(text=content, model=target_model)

                        if data.get("done"):
                            prompt_tokens = int(data.get("prompt_eval_count") or 0)
                            completion_tokens = int(data.get("eval_count") or 0)
                            yield LLMChunk(
                                done=True,
                                prompt_tokens=prompt_tokens,
                                completion_tokens=completion_tokens,
                                model=target_model,
                            )
                            return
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
