from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse

from backend.core.errors import AppError
from backend.schemas import (
    JobResponse,
    NarratorGenerateRequest,
    NarratorSampleRequest,
    NarratorSampleResponse,
    TTSDownloadRequest,
    TTSEnginesResponse,
)

router = APIRouter(prefix="/api", tags=["narrator"])


def _project_not_found(project_id: str) -> AppError:
    return AppError(
        error_code="PROJECT_NOT_FOUND",
        status_code=404,
        message_en=f"Project '{project_id}' was not found.",
        message_vi=f"Không tìm thấy dự án '{project_id}'.",
        suggestion_en="Return to the Projects Dashboard and select an existing project.",
        suggestion_vi="Quay lại Bảng điều khiển Dự án và chọn một dự án hiện có.",
    )


async def _persist_tts_settings(
    request: Request,
    project_id: str,
    project: dict[str, Any],
    engine: str,
    voice: str,
    speed: float,
    options: dict[str, Any],
) -> None:
    projects_repo = request.app.state.projects_repo
    prefs_repo = request.app.state.prefs_repo
    await projects_repo.update(
        project_id,
        {
            "tts_engine": engine,
            "tts_voice": voice,
            "tts_speed": speed,
            "tts_options": options,
            "status": "in_progress" if project["status"] == "draft" else project["status"],
        },
    )
    await prefs_repo.set(
        "default_tts_config",
        {
            "engine": engine,
            "voice": voice,
            "speed": speed,
            "options": options,
        },
    )


@router.get("/tts/engines", response_model=TTSEnginesResponse)
async def list_tts_engines(request: Request) -> TTSEnginesResponse:
    tts_manager = request.app.state.tts_manager
    prefs_repo = request.app.state.prefs_repo
    pref = await prefs_repo.get("default_tts_config")
    return TTSEnginesResponse(
        engines=tts_manager.list_engines(),
        default_tts_config=pref["value"] if pref else None,
    )


@router.post("/tts/engines/{engine_id}/download", response_model=JobResponse, status_code=202)
async def download_tts_engine_model(
    engine_id: str,
    payload: TTSDownloadRequest,
    request: Request,
) -> JobResponse:
    health = request.app.state.health
    jobs = request.app.state.jobs
    tts_manager = request.app.state.tts_manager

    tts_manager.validate_engine_ready(engine_id)
    health.check_preflight_resources(estimated_output_mb=700.0)

    job = jobs.create_job(project_id="__tts_download__", job_type="tts_model_download")

    async def _run_download() -> dict[str, Any]:
        llm_provider = getattr(request.app.state, "llm_provider", None)
        if llm_provider is not None and hasattr(llm_provider, "unload"):
            await llm_provider.unload()

        jobs.emit(
            job.job_id,
            stage="downloading_tts_model",
            progress=2.0,
            message_en=f"Preparing {engine_id} model download...",
            message_vi=f"Đang chuẩn bị tải mô hình {engine_id}...",
            technical={"engine": engine_id, "voice": payload.voice, "force_replace": payload.force_replace},
        )

        def _on_progress(downloaded_bytes: int, total_bytes: int, filename: str) -> None:
            dl_mb = round(downloaded_bytes / (1024 * 1024), 1)
            tot_mb = round(total_bytes / (1024 * 1024), 1) if total_bytes > 0 else 0.0
            pct = (downloaded_bytes / total_bytes * 95.0) if total_bytes > 0 else 15.0
            jobs.emit(
                job.job_id,
                stage="downloading_tts_model",
                progress=round(max(2.0, min(97.0, pct)), 1),
                message_en=f"Downloading {filename} ({dl_mb} / {tot_mb} MB)" if tot_mb > 0 else f"Downloading {filename} ({dl_mb} MB)",
                message_vi=f"Đang tải {filename} ({dl_mb} / {tot_mb} MB)" if tot_mb > 0 else f"Đang tải {filename} ({dl_mb} MB)",
                technical={
                    "engine": engine_id,
                    "voice": payload.voice,
                    "file": filename,
                    "downloaded_mb": dl_mb,
                    "total_mb": tot_mb,
                },
            )

        provider = await tts_manager.ensure_engine_model(
            engine_id,
            payload.voice,
            force_replace=payload.force_replace,
            on_progress=_on_progress,
        )
        return {
            "engine": engine_id,
            "voice": payload.voice,
            "model_cached": provider.is_model_cached(payload.voice),
        }

    jobs.run_job(job.job_id, _run_download)

    return JobResponse(
        job_id=job.job_id,
        project_id=job.project_id,
        job_type=job.job_type,
        trace_id=job.trace_id,
        status=job.status,
        stage=job.stage,
        progress=job.progress,
        message_en=job.message_en,
        message_vi=job.message_vi,
        result=job.result,
        error=job.error,
    )


@router.post("/projects/{project_id}/narrator/sample", response_model=NarratorSampleResponse)
async def synthesize_narrator_sample(
    project_id: str,
    payload: NarratorSampleRequest,
    request: Request,
) -> NarratorSampleResponse:
    projects_repo = request.app.state.projects_repo
    health = request.app.state.health
    jobs = request.app.state.jobs
    storage = request.app.state.storage
    tts_manager = request.app.state.tts_manager

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    health.check_preflight_resources()
    tts_manager.validate_engine_ready(payload.engine)

    await _persist_tts_settings(
        request,
        project_id,
        project,
        payload.engine,
        payload.voice,
        payload.speed,
        payload.options,
    )

    async with jobs.heavy_job_semaphore:
        llm_provider = getattr(request.app.state, "llm_provider", None)
        if llm_provider is not None and hasattr(llm_provider, "unload"):
            await llm_provider.unload()
        wav_path, duration, used_text = await tts_manager.synthesize_sample(
            project_id=project_id,
            engine_id=payload.engine,
            voice=payload.voice,
            speed=payload.speed,
            options=payload.options,
            sample_text=payload.sample_text,
            storage=storage,
        )

    return NarratorSampleResponse(
        audio_url=f"/api/projects/{project_id}/narrator/audio?kind=sample&file={wav_path.name}",
        duration_sec=duration,
        engine=payload.engine,
        voice=payload.voice,
        sample_text=used_text,
    )


@router.post("/projects/{project_id}/narrator/generate", response_model=JobResponse, status_code=202)
async def generate_full_narration(
    project_id: str,
    payload: NarratorGenerateRequest,
    request: Request,
) -> JobResponse:
    projects_repo = request.app.state.projects_repo
    health = request.app.state.health
    jobs = request.app.state.jobs
    storage = request.app.state.storage
    tts_manager = request.app.state.tts_manager

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    story_text = (project.get("story_text") or "").strip()
    if not story_text:
        raise AppError(
            error_code="STORY_EMPTY",
            status_code=400,
            message_en="Story text is empty. Write or generate a story in Step 1 first.",
            message_vi="Nội dung truyện đang trống. Hãy viết hoặc tạo truyện ở Bước 1 trước.",
            suggestion_en="Return to Step 1 (Story) and enter your story.",
            suggestion_vi="Quay lại Bước 1 (Truyện) để nhập nội dung.",
        )

    intro_text = (
        payload.intro_text if payload.intro_text is not None else (project.get("intro_text") or "")
    ).strip()
    intro_words = len(intro_text.split()) if intro_text else 0
    if intro_words > 100:
        raise AppError(
            error_code="INTRO_TEXT_TOO_LONG",
            status_code=422,
            message_en=f"Intro text exceeds the 100-word limit ({intro_words} words).",
            message_vi=f"Lời mở đầu vượt quá giới hạn 100 từ ({intro_words} từ).",
            suggestion_en="Shorten the intro text to 100 words or fewer.",
            suggestion_vi="Hãy rút gọn lời mở đầu xuống còn tối đa 100 từ.",
            details={"word_count": intro_words, "max_words": 100},
        )

    tts_manager.validate_engine_ready(payload.engine)

    estimated_mb = max(5.0, (project.get("word_count", 0) / 1000.0) * 6.0)
    health.check_preflight_resources(estimated_output_mb=estimated_mb)

    await projects_repo.update(project_id, {"intro_text": intro_text})
    await _persist_tts_settings(
        request,
        project_id,
        project,
        payload.engine,
        payload.voice,
        payload.speed,
        payload.options,
    )

    job = jobs.create_job(project_id=project_id, job_type="narrator_synthesize")
    ffmpeg_path = health._get_ffmpeg_path()

    async def _run_synthesis() -> dict[str, Any]:
        llm_provider = getattr(request.app.state, "llm_provider", None)
        if llm_provider is not None and hasattr(llm_provider, "unload"):
            await llm_provider.unload()
        started_iso = datetime.now(timezone.utc).isoformat()
        started_perf = time.perf_counter()

        jobs.emit(
            job.job_id,
            stage="preparing_tts",
            progress=4.0,
            message_en=f"Loading {payload.engine} voice model...",
            message_vi=f"Đang nạp mô hình giọng đọc {payload.engine}...",
            technical={
                "engine": payload.engine,
                "voice": payload.voice,
                "speed": payload.speed,
                "ram_available_mb": health.get_resource_snapshot()["ram_available_mb"],
            },
        )

        async def _on_chunk_progress(idx: int, total: int, resumed: int, chunk_ms: float) -> None:
            pct = 8.0 + (idx / max(1, total)) * 84.0
            snap = health.get_resource_snapshot()
            jobs.emit(
                job.job_id,
                stage="synthesizing_chunks",
                progress=round(pct, 1),
                message_en=f"Synthesizing sentence {idx}/{total} ({int(round(idx / total * 100))}%)",
                message_vi=f"Đang đọc câu {idx}/{total} ({int(round(idx / total * 100))}%)",
                technical={
                    "chunk_index": idx,
                    "total_chunks": total,
                    "resumed_chunks": resumed,
                    "chunk_ms": round(chunk_ms, 1),
                    "ram_available_mb": snap["ram_available_mb"],
                    "engine": payload.engine,
                    "voice": payload.voice,
                },
            )

        def _on_download_progress(downloaded_bytes: int, total_bytes: int, filename: str) -> None:
            dl_mb = round(downloaded_bytes / (1024 * 1024), 1)
            tot_mb = round(total_bytes / (1024 * 1024), 1) if total_bytes > 0 else 0.0
            pct = (downloaded_bytes / total_bytes * 7.0) if total_bytes > 0 else 2.0
            jobs.emit(
                job.job_id,
                stage="downloading_tts_model",
                progress=round(max(1.0, min(7.5, pct)), 1),
                message_en=f"Downloading {filename} ({dl_mb} / {tot_mb} MB)" if tot_mb > 0 else f"Downloading {filename} ({dl_mb} MB)",
                message_vi=f"Đang tải {filename} ({dl_mb} / {tot_mb} MB)" if tot_mb > 0 else f"Đang tải {filename} ({dl_mb} MB)",
                technical={
                    "engine": payload.engine,
                    "file": filename,
                    "downloaded_mb": dl_mb,
                    "total_mb": tot_mb,
                },
            )

        intro_audio_path: str | None = None
        intro_audio_duration_sec: float | None = None
        proj_dir = storage.ensure_project_dir(project_id)
        if intro_text:
            jobs.emit(
                job.job_id,
                stage="synthesizing_intro",
                progress=6.0,
                message_en="Synthesizing intro voice-over...",
                message_vi="Đang tạo giọng đọc lời mở đầu...",
                technical={"intro_words": intro_words, "engine": payload.engine, "voice": payload.voice},
            )
            intro_result = await tts_manager.synthesize_full(
                project_id=project_id,
                text=intro_text,
                engine_id=payload.engine,
                voice=payload.voice,
                speed=payload.speed,
                options=payload.options,
                storage=storage,
                ffmpeg_path=ffmpeg_path,
                on_download_progress=_on_download_progress,
                cancel_event=job.cancel_event,
                output_filename="intro_narration.wav",
                chunks_subdir="tts_intro_chunks",
            )
            intro_audio_path = intro_result["audio_path"]
            intro_audio_duration_sec = intro_result["audio_duration_sec"]
        else:
            stale_intro = proj_dir / "intro_narration.wav"
            if stale_intro.exists():
                stale_intro.unlink(missing_ok=True)

        result = await tts_manager.synthesize_full(
            project_id=project_id,
            text=story_text,
            engine_id=payload.engine,
            voice=payload.voice,
            speed=payload.speed,
            options=payload.options,
            storage=storage,
            ffmpeg_path=ffmpeg_path,
            on_progress=_on_chunk_progress,
            on_download_progress=_on_download_progress,
            cancel_event=job.cancel_event,
        )

        jobs.emit(
            job.job_id,
            stage="merging_audio",
            progress=95.0,
            message_en="Finalizing narration audio...",
            message_vi="Đang hoàn tất tệp âm thanh thuyết minh...",
        )

        ended_iso = datetime.now(timezone.utc).isoformat()
        duration_ms = int((time.perf_counter() - started_perf) * 1000)

        updated_project = await projects_repo.update(
            project_id,
            {
                "audio_path": result["audio_path"],
                "audio_duration_sec": result["audio_duration_sec"],
                "intro_text": intro_text,
                "intro_audio_path": intro_audio_path,
                "intro_audio_duration_sec": intro_audio_duration_sec,
                "status": "in_progress" if project["status"] == "draft" else project["status"],
            },
        )

        await projects_repo.record_step_metric(
            project_id=project_id,
            step_name="narrator",
            started_at=started_iso,
            ended_at=ended_iso,
            duration_ms=duration_ms,
            metadata={
                "engine": payload.engine,
                "voice": payload.voice,
                "speed": payload.speed,
                "chunks_total": result["chunks_total"],
                "chunks_resumed": result["chunks_resumed"],
                "audio_duration_sec": result["audio_duration_sec"],
                "intro_audio_duration_sec": intro_audio_duration_sec,
            },
        )

        audio_url = f"/api/projects/{project_id}/narrator/audio?kind=narration"
        intro_audio_url = (
            f"/api/projects/{project_id}/narrator/intro-audio" if intro_audio_path else None
        )
        return {
            **result,
            "audio_url": audio_url,
            "intro_audio_path": intro_audio_path,
            "intro_audio_duration_sec": intro_audio_duration_sec,
            "intro_audio_url": intro_audio_url,
            "duration_ms": duration_ms,
            "project": updated_project,
        }

    jobs.run_job(job.job_id, _run_synthesis)

    return JobResponse(
        job_id=job.job_id,
        project_id=job.project_id,
        job_type=job.job_type,
        trace_id=job.trace_id,
        status=job.status,
        stage=job.stage,
        progress=job.progress,
        message_en=job.message_en,
        message_vi=job.message_vi,
        result=job.result,
        error=job.error,
    )


@router.get("/projects/{project_id}/narrator/audio")
async def get_narrator_audio(
    project_id: str,
    request: Request,
    kind: Literal["narration", "sample", "intro"] = Query("narration"),
    file: str | None = Query(None),
) -> FileResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    proj_dir = storage.project_dir(project_id).resolve()
    if kind == "sample":
        if not file:
            raise AppError(
                error_code="AUDIO_NOT_FOUND",
                status_code=404,
                message_en="Sample audio file was not specified.",
                message_vi="Chưa chỉ định tệp âm thanh nghe thử.",
                suggestion_en="Click Hear Sample to generate a preview.",
                suggestion_vi="Nhấn Nghe thử để tạo bản xem trước.",
            )
        safe_name = Path(file).name
        target = (proj_dir / safe_name).resolve()
        if target.parent != proj_dir or not safe_name.startswith("sample_"):
            raise AppError(
                error_code="AUDIO_NOT_FOUND",
                status_code=404,
                message_en="Sample audio file not found.",
                message_vi="Không tìm thấy tệp âm thanh nghe thử.",
            )
    elif kind == "intro":
        intro_path_str = project.get("intro_audio_path")
        target = (
            Path(intro_path_str).resolve()
            if intro_path_str
            else (proj_dir / "intro_narration.wav").resolve()
        )
        if target.parent != proj_dir:
            target = (proj_dir / "intro_narration.wav").resolve()
    else:
        audio_path_str = project.get("audio_path")
        target = Path(audio_path_str).resolve() if audio_path_str else (proj_dir / "narration.wav").resolve()
        if target.parent != proj_dir:
            target = (proj_dir / "narration.wav").resolve()

    if not target.exists() or not target.is_file():
        raise AppError(
            error_code="AUDIO_NOT_FOUND",
            status_code=404,
            message_en="Narration audio has not been generated yet.",
            message_vi="Âm thanh thuyết minh chưa được tạo.",
            suggestion_en="Click Confirm & Generate Narration first.",
            suggestion_vi="Hãy nhấn Xác nhận & Tạo Giọng Đọc trước.",
        )

    return FileResponse(target, media_type="audio/wav", filename=target.name)


@router.get("/projects/{project_id}/narrator/intro-audio")
async def get_narrator_intro_audio(project_id: str, request: Request) -> FileResponse:
    return await get_narrator_audio(project_id=project_id, request=request, kind="intro", file=None)
