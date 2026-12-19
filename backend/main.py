from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import Settings
from backend.core.errors import TraceIdMiddleware, register_exception_handlers
from backend.core.health import HealthService
from backend.core.jobs import JobManager
from backend.core.packager import DeliveryPackager
from backend.core.pipeline import EpisodePipelineEngine
from backend.core.scheduler import StageBatchedScheduler
from backend.core.storage import LocalStorageService
from backend.db.database import Database
from backend.db.factory_repos import ChannelRepository, EpisodeRepository, QueueRepository
from backend.db.repositories import PreferencesRepository, ProjectRepository, StoryMemoryRepository
from backend.logging_config import setup_logging
from backend.providers.llm.auto import AutoLLMProvider
from backend.providers.llm.llama_server import ManagedLlamaServerProvider
from backend.providers.llm.ollama import OllamaLLMProvider
from backend.providers.stt.faster_whisper import FasterWhisperSTTProvider
from backend.providers.tts.manager import TTSManager
from backend.providers.video.ffmpeg import FFmpegVideoComposer
from backend.routers import (
    analytics,
    channels,
    episodes,
    events,
    health,
    intake,
    narrator,
    preferences,
    projects,
    queue,
    report,
    story,
    video,
)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        setup_logging(cfg.logs_dir)

        db = Database(cfg.db_path)
        await db.connect()
        await db.run_v2_migration(cfg.data_dir)

        storage = LocalStorageService(cfg.outputs_dir)
        ollama_provider = OllamaLLMProvider(
            base_url=cfg.ollama_base_url,
            default_model=cfg.ollama_model,
        )
        managed_llm = ManagedLlamaServerProvider(
            data_dir=cfg.data_dir,
            release_tag=cfg.llama_cpp_release,
            model_filename=cfg.llama_model_filename,
            model_url=cfg.llama_model_url,
            idle_timeout_sec=cfg.llama_idle_timeout_sec,
            default_model=cfg.llama_model_name,
        )
        llm_provider = AutoLLMProvider(
            ollama_provider=ollama_provider,
            managed_provider=managed_llm,
            backend_mode=cfg.llm_backend,
        )
        health_service = HealthService(
            outputs_dir=cfg.outputs_dir,
            ollama_base_url=cfg.ollama_base_url,
            ollama_model=cfg.ollama_model,
            managed_llm=managed_llm,
        )
        jobs = JobManager()

        app.state.settings = cfg
        app.state.db = db
        app.state.storage = storage
        app.state.health = health_service
        app.state.jobs = jobs
        app.state.projects_repo = ProjectRepository(db, max_story_words=cfg.max_story_words)
        app.state.prefs_repo = PreferencesRepository(db)
        app.state.story_memory_repo = StoryMemoryRepository(db)
        app.state.llm_provider = llm_provider
        app.state.stt_provider = FasterWhisperSTTProvider(
            model_size=cfg.whisper_model,
            cache_dir=cfg.models_dir / "whisper",
        )
        tts_manager = TTSManager(models_dir=cfg.models_dir / "tts")
        app.state.tts_manager = tts_manager
        video_composer = FFmpegVideoComposer(ffmpeg_path=health_service._get_ffmpeg_path())
        app.state.video_composer = video_composer

        # v2.0 Multi-Channel Factory Services
        channels_repo = ChannelRepository(db)
        episodes_repo = EpisodeRepository(db, max_story_words=cfg.max_story_words)
        queue_repo = QueueRepository(db)
        packager = DeliveryPackager(storage)
        pipeline_engine = EpisodePipelineEngine(
            settings=cfg,
            storage=storage,
            channels_repo=channels_repo,
            episodes_repo=episodes_repo,
            story_memory_repo=app.state.story_memory_repo,
            llm_provider=llm_provider,
            tts_manager=tts_manager,
            video_composer=video_composer,
            packager=packager,
            ffmpeg_path_fn=health_service._get_ffmpeg_path,
        )
        scheduler = StageBatchedScheduler(
            queue_repo=queue_repo,
            episodes_repo=episodes_repo,
            channels_repo=channels_repo,
            pipeline=pipeline_engine,
            llm_provider=llm_provider,
            tts_manager=tts_manager,
        )
        app.state.channels_repo = channels_repo
        app.state.episodes_repo = episodes_repo
        app.state.queue_repo = queue_repo
        app.state.packager = packager
        app.state.pipeline_engine = pipeline_engine
        app.state.scheduler = scheduler
        await scheduler.start()

        try:
            yield
        finally:
            await scheduler.stop()
            await llm_provider.unload()
            tts_manager.unload_all()
            await db.close()

    app = FastAPI(
        title="LoopTalr API",
        version="1.3.1",
        lifespan=lifespan,
    )

    app.add_middleware(TraceIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(projects.router)
    app.include_router(preferences.router)
    app.include_router(events.router)
    app.include_router(story.router)
    app.include_router(narrator.router)
    app.include_router(video.router)
    app.include_router(report.router)
    app.include_router(channels.router)
    app.include_router(episodes.router)
    app.include_router(intake.router)
    app.include_router(queue.router)
    app.include_router(analytics.router)

    if cfg.assets_dir.exists():
        app.mount("/brand-assets", StaticFiles(directory=str(cfg.assets_dir)), name="brand-assets")
        fonts_dir = cfg.assets_dir / "fonts"
        if fonts_dir.exists():
            app.mount("/api/fonts", StaticFiles(directory=str(fonts_dir)), name="bundled-fonts")

    dist_dir = cfg.frontend_dist_dir
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        static_assets = dist_dir / "assets"
        if static_assets.exists():
            app.mount("/assets", StaticFiles(directory=str(static_assets)), name="frontend-static")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> FileResponse:
            if full_path == "api" or full_path.startswith("api/"):
                from fastapi import HTTPException

                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = dist_dir / Path(full_path)
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
