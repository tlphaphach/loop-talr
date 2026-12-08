from __future__ import annotations

from pathlib import Path
from typing import AsyncIterator

import httpx
import pytest

from backend.config import Settings
from backend.main import create_app


@pytest.fixture
async def client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        data_dir=tmp_path / "looptalr_data",
        ollama_base_url="http://127.0.0.1:19999",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        app.state.health.check_preflight_resources = lambda estimated_output_mb=0.0: None  # type: ignore[method-assign]
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            ac._test_app = app  # type: ignore[attr-defined]
            yield ac
