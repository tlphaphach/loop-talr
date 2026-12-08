from __future__ import annotations

import asyncio
import math
import re
import time
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import FileResponse

from backend.core.errors import AppError
from backend.providers.video.base import ExportPreset
from backend.schemas import BackgroundInfoResponse, JobResponse, VideoRenderRequest

router = APIRouter(prefix="/api", tags=["video"])

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}


def _project_not_found(project_id: str) -> AppError:
    return AppError(
        error_code="PROJECT_NOT_FOUND",
        status_code=404,
        message_en=f"Project '{project_id}' was not found.",
        message_vi=f"Không tìm thấy dự án '{project_id}'.",
        suggestion_en="Return to the Projects Dashboard and select an existing project.",
        suggestion_vi="Quay lại Bảng điều khiển Dự án và chọn một dự án hiện có.",
    )


def _resolve_bg_path(project: dict[str, Any], assets_dir: Path) -> tuple[Path, str]:
    custom_raw = project.get("bg_video_path")
    if custom_raw:
        custom_path = Path(custom_raw)
        if custom_path.exists() and custom_path.is_file():
            return custom_path, "custom"
    default_path = assets_dir / "default-bg.mp4"
    return default_path, "default"


def _read_wav_duration(audio_path: Path) -> float:
    try:
        with wave.open(str(audio_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            return round(frames / float(rate), 3) if rate > 0 else 1.0
    except Exception:
        return 1.0


def _build_background_info(
    project: dict[str, Any],
    assets_dir: Path,
    composer: Any,
) -> BackgroundInfoResponse:
    bg_path, source = _resolve_bg_path(project, assets_dir)
    meta = composer.probe(bg_path, use_cache=(source == "default"))
    audio_dur = project.get("audio_duration_sec")
    if audio_dur and audio_dur > 0:
        loop_count = max(1, math.ceil(float(audio_dur) / max(0.1, meta.duration_sec)))
    else:
        loop_count = 1

    out_raw = project.get("output_video_path")
    out_ready = bool(out_raw and Path(out_raw).exists() and Path(out_raw).is_file())
    project_id = project["id"]
    preset: ExportPreset = project.get("export_preset") or "keep_original"
    if preset not in {"keep_original", "youtube_16_9", "tiktok_9_16"}:
        preset = "keep_original"

    return BackgroundInfoResponse(
        source="custom" if source == "custom" else "default",
        filename=bg_path.name,
        preview_url=f"/api/projects/{project_id}/video/background/file",
        width=meta.width,
        height=meta.height,
        duration_sec=meta.duration_sec,
        fps=meta.fps,
        codec=meta.codec,
        file_size_bytes=meta.file_size_bytes,
        audio_duration_sec=audio_dur,
        loop_count=loop_count,
        export_preset=preset,
        output_ready=out_ready,
        output_url=f"/api/projects/{project_id}/video/output" if out_ready else None,
    )


@router.get("/projects/{project_id}/video/background", response_model=BackgroundInfoResponse)
async def get_background_info(project_id: str, request: Request) -> BackgroundInfoResponse:
    projects_repo = request.app.state.projects_repo
    settings = request.app.state.settings
    composer = request.app.state.video_composer

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    return _build_background_info(project, settings.assets_dir, composer)


@router.post("/projects/{project_id}/video/background", response_model=BackgroundInfoResponse)
async def upload_custom_background(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
) -> BackgroundInfoResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage
    settings = request.app.state.settings
    composer = request.app.state.video_composer

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    orig_name = Path(file.filename or "background.mp4").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise AppError(
            error_code="INVALID_VIDEO_FORMAT",
            status_code=422,
            message_en=f"Unsupported video format '{ext}'. Allowed: .mp4, .mov, .mkv, .webm.",
            message_vi=f"Định dạng video '{ext}' không được hỗ trợ. Chỉ hỗ trợ: .mp4, .mov, .mkv, .webm.",
            suggestion_en="Convert or choose an MP4, MOV, MKV, or WebM video file.",
            suggestion_vi="Hãy chọn tệp video có định dạng MP4, MOV, MKV hoặc WebM.",
        )

    started_iso = datetime.now(timezone.utc).isoformat()
    started_perf = time.perf_counter()

    proj_dir = storage.ensure_project_dir(project_id)
    tmp_upload = proj_dir / f"upload_tmp_{int(time.time() * 1000)}{ext}"
    data = await file.read()
    if not data:
        raise AppError(
            error_code="INVALID_VIDEO",
            status_code=422,
            message_en="Uploaded video file is empty.",
            message_vi="Tệp video tải lên bị trống.",
            suggestion_en="Choose a non-empty video file and try again.",
            suggestion_vi="Hãy chọn một tệp video hợp lệ và thử lại.",
        )

    tmp_upload.write_bytes(data)
    try:
        meta = await asyncio.to_thread(composer.probe, tmp_upload, False)
    except Exception:
        tmp_upload.unlink(missing_ok=True)
        raise

    for old in proj_dir.glob("custom_bg.*"):
        old.unlink(missing_ok=True)
    final_path = proj_dir / f"custom_bg{ext}"
    tmp_upload.replace(final_path)

    updated = await projects_repo.update(
        project_id,
        {
            "bg_video_path": str(final_path),
            "status": "in_progress" if project["status"] == "draft" else project["status"],
        },
    )
    assert updated is not None

    duration_ms = int((time.perf_counter() - started_perf) * 1000)
    await projects_repo.record_step_metric(
        project_id=project_id,
        step_name="background",
        started_at=started_iso,
        ended_at=datetime.now(timezone.utc).isoformat(),
        duration_ms=duration_ms,
        metadata={
            "source": "custom",
            "filename": orig_name,
            "width": meta.width,
            "height": meta.height,
            "duration_sec": meta.duration_sec,
        },
    )

    return _build_background_info(updated, settings.assets_dir, composer)


@router.post("/projects/{project_id}/video/background/reset", response_model=BackgroundInfoResponse)
async def reset_default_background(project_id: str, request: Request) -> BackgroundInfoResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage
    settings = request.app.state.settings
    composer = request.app.state.video_composer

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    proj_dir = storage.project_dir(project_id)
    if proj_dir.exists():
        for old in proj_dir.glob("custom_bg.*"):
            old.unlink(missing_ok=True)

    updated = await projects_repo.update(project_id, {"bg_video_path": None})
    assert updated is not None
    return _build_background_info(updated, settings.assets_dir, composer)


@router.get("/projects/{project_id}/video/background/file")
async def get_background_file(project_id: str, request: Request) -> FileResponse:
    projects_repo = request.app.state.projects_repo
    settings = request.app.state.settings

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    bg_path, _ = _resolve_bg_path(project, settings.assets_dir)
    if not bg_path.exists():
        raise AppError(
            error_code="BACKGROUND_NOT_FOUND",
            status_code=404,
            message_en="Background video file was not found.",
            message_vi="Không tìm thấy tệp video nền.",
        )

    ext = bg_path.suffix.lower()
    media_map = {
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".mkv": "video/x-matroska",
        ".webm": "video/webm",
    }
    return FileResponse(bg_path, media_type=media_map.get(ext, "video/mp4"), filename=bg_path.name)


@router.post("/projects/{project_id}/video/render", response_model=JobResponse, status_code=202)
async def render_project_video(
    project_id: str,
    payload: VideoRenderRequest,
    request: Request,
) -> JobResponse:
    projects_repo = request.app.state.projects_repo
    health = request.app.state.health
    jobs = request.app.state.jobs
    storage = request.app.state.storage
    settings = request.app.state.settings
    composer = request.app.state.video_composer

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    proj_dir = storage.ensure_project_dir(project_id)
    audio_raw = project.get("audio_path")
    audio_path = Path(audio_raw) if audio_raw else (proj_dir / "narration.wav")
    if not audio_path.exists() or not audio_path.is_file():
        raise AppError(
            error_code="AUDIO_NOT_FOUND",
            status_code=404,
            message_en="Narration audio has not been generated yet.",
            message_vi="Âm thanh thuyết minh chưa được tạo.",
            suggestion_en="Return to Step 2 (Narrator) and generate the narration first.",
            suggestion_vi="Quay lại Bước 2 (Giọng đọc) và tạo thuyết minh trước.",
        )

    audio_duration_sec = float(project.get("audio_duration_sec") or 0.0)
    if audio_duration_sec <= 0:
        audio_duration_sec = _read_wav_duration(audio_path)

    preset: ExportPreset = payload.export_preset or project.get("export_preset") or "keep_original"
    if payload.export_preset and payload.export_preset != project.get("export_preset"):
        project = await projects_repo.update(project_id, {"export_preset": preset}) or project

    estimated_mb = max(10.0, (audio_duration_sec / 60.0) * 18.0)
    health.check_preflight_resources(estimated_output_mb=estimated_mb)

    bg_path, bg_source = _resolve_bg_path(project, settings.assets_dir)
    tmp_dir = storage.project_tmp_dir(project_id)
    output_path = proj_dir / "output.mp4"

    job = jobs.create_job(project_id=project_id, job_type="video_render")

    async def _run_render() -> dict[str, Any]:
        started_iso = datetime.now(timezone.utc).isoformat()
        started_perf = time.perf_counter()

        jobs.emit(
            job.job_id,
            stage="validating_inputs",
            progress=5.0,
            message_en="Validating background video & narration audio...",
            message_vi="Đang kiểm tra video nền & âm thanh thuyết minh...",
            technical={
                "preset": preset,
                "bg_source": bg_source,
                "audio_duration_sec": round(audio_duration_sec, 2),
                "ram_available_mb": health.get_resource_snapshot()["ram_available_mb"],
            },
        )

        def _on_render_progress(
            stage: str,
            progress: float,
            msg_en: str,
            msg_vi: str,
            technical: dict[str, Any] | None,
        ) -> None:
            tech = dict(technical or {})
            tech["ram_available_mb"] = health.get_resource_snapshot()["ram_available_mb"]
            jobs.emit(
                job.job_id,
                stage=stage,
                progress=progress,
                message_en=msg_en,
                message_vi=msg_vi,
                technical=tech,
            )

        try:
            result = await composer.render(
                bg_path=bg_path,
                audio_path=audio_path,
                output_path=output_path,
                tmp_dir=tmp_dir,
                preset=preset,
                audio_duration_sec=audio_duration_sec,
                on_progress=_on_render_progress,
                cancel_event=job.cancel_event,
            )
        finally:
            storage.cleanup_tmp(project_id)

        ended_iso = datetime.now(timezone.utc).isoformat()
        duration_ms = int((time.perf_counter() - started_perf) * 1000)

        updated_project = await projects_repo.update(
            project_id,
            {
                "output_video_path": str(output_path),
                "export_preset": preset,
                "status": "completed",
            },
        )

        await projects_repo.record_step_metric(
            project_id=project_id,
            step_name="render",
            started_at=started_iso,
            ended_at=ended_iso,
            duration_ms=duration_ms,
            metadata={
                "preset": preset,
                "bg_source": bg_source,
                "width": result.width,
                "height": result.height,
                "duration_sec": result.duration_sec,
                "loop_count": result.loop_count,
                "used_preframe": result.used_preframe,
                "file_size_bytes": result.file_size_bytes,
            },
        )

        output_url = f"/api/projects/{project_id}/video/output"
        return {
            "output_url": output_url,
            "output_path": str(output_path),
            "width": result.width,
            "height": result.height,
            "duration_sec": result.duration_sec,
            "preset": result.preset,
            "loop_count": result.loop_count,
            "used_preframe": result.used_preframe,
            "file_size_bytes": result.file_size_bytes,
            "duration_ms": duration_ms,
            "project": updated_project,
        }

    jobs.run_job(job.job_id, _run_render)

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


@router.get("/projects/{project_id}/video/output")
async def get_output_video(
    project_id: str,
    request: Request,
    download: bool = Query(False),
) -> FileResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    proj_dir = storage.project_dir(project_id).resolve()
    out_raw = project.get("output_video_path")
    target = Path(out_raw).resolve() if out_raw else (proj_dir / "output.mp4").resolve()
    if target.parent != proj_dir:
        target = (proj_dir / "output.mp4").resolve()

    if not target.exists() or not target.is_file():
        raise AppError(
            error_code="OUTPUT_VIDEO_NOT_FOUND",
            status_code=404,
            message_en="Rendered video was not found.",
            message_vi="Không tìm thấy video đã xuất.",
            suggestion_en="Render the video in Step 3 / Step 4 first.",
            suggestion_vi="Hãy xuất video ở Bước 3 / Bước 4 trước.",
        )

    if download:
        safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", project.get("title") or "looptalr").strip("_") or "looptalr"
        filename = f"{safe_title}.mp4"
        return FileResponse(target, media_type="video/mp4", filename=filename)

    return FileResponse(target, media_type="video/mp4")
