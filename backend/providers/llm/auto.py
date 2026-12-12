from __future__ import annotations

from typing import Any, AsyncIterator

import httpx

from backend.providers.llm.base import LLMChunk
from backend.providers.llm.llama_server import ManagedLlamaServerProvider
from backend.providers.llm.ollama import OllamaLLMProvider


class AutoLLMProvider:
    """Routes to local Ollama when running, otherwise to ManagedLlamaServerProvider."""

    def __init__(
        self,
        ollama_provider: OllamaLLMProvider,
        managed_provider: ManagedLlamaServerProvider,
        *,
        backend_mode: str = "auto",
    ) -> None:
        self.ollama_provider = ollama_provider
        self.managed_provider = managed_provider
        self.backend_mode = (backend_mode or "auto").lower()
        self.default_model = ollama_provider.default_model

    async def _is_ollama_running(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=0.3) as client:
                resp = await client.get(f"{self.ollama_provider.base_url}/api/tags")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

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
        if self.backend_mode == "ollama":
            target = self.ollama_provider
        elif self.backend_mode == "managed":
            target = self.managed_provider
        else:
            target = self.ollama_provider if await self._is_ollama_running() else self.managed_provider

        async for chunk in target.generate_story_stream(
            prompt,
            length=length,
            target_words=target_words,
            model=model,
            max_words=max_words,
            memory_store=memory_store,
            resume_from_scene=resume_from_scene,
        ):
            yield chunk

    async def unload(self) -> None:
        await self.managed_provider.unload()

    def get_managed_status(self) -> dict[str, Any]:
        return self.managed_provider.get_status()
