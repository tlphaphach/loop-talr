from __future__ import annotations

import asyncio
import math
import re
import shutil
import time
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import FileResponse

from PIL import Image

from backend.core.errors import AppError
from backend.providers.video.base import ExportPreset
from backend.providers.video.template_overlay import render_thumbnail_images
from backend.schemas import (
    BackgroundInfoResponse,
    BgmInfoResponse,
    BrandPresetSaveRequest,
    JobResponse,
    StickerUploadResponse,
    ThumbnailInfoResponse,
    VideoRenderRequest,
    VideoTemplateConfig,
)

router = APIRouter(prefix="/api", tags=["video"])

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
ALLOWED_STICKER_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_STICKER_GIF_EXTS = {".gif", ".mp4", ".webm", ".mov"}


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

    raw_tpl = project.get("video_template") or {}
    try:
        tpl_cfg = VideoTemplateConfig(**raw_tpl) if isinstance(raw_tpl, dict) else VideoTemplateConfig()
    except Exception:
        tpl_cfg = VideoTemplateConfig()

    thumb_raw = project.get("thumbnail_path")
    thumb_path = Path(thumb_raw) if thumb_raw else None
    thumb_present = bool(thumb_path and thumb_path.exists() and thumb_path.is_file())
    out_thumb_raw = project.get("output_thumbnail_path")
    out_thumb_path = Path(out_thumb_raw) if out_thumb_raw else None
    out_thumb_ready = bool(out_thumb_path and out_thumb_path.exists() and out_thumb_path.is_file())
    thumb_info = ThumbnailInfoResponse(
        present=thumb_present,
        filename=thumb_path.name if thumb_present and thumb_path else None,
        preview_url=f"/api/projects/{project_id}/video/thumbnail/file" if thumb_present else None,
        export_url=f"/api/projects/{project_id}/video/thumbnail/export" if (thumb_present or out_thumb_ready) else None,
        download_url=f"/api/projects/{project_id}/video/thumbnail/export?download=true" if (thumb_present or out_thumb_ready) else None,
        width=1280 if out_thumb_ready else None,
        height=720 if out_thumb_ready else None,
    )

    bgm_raw = project.get("bgm_audio_path")
    bgm_path = Path(bgm_raw) if bgm_raw else None
    bgm_present = bool(bgm_path and bgm_path.exists() and bgm_path.is_file())
    bgm_info = BgmInfoResponse(
        present=bgm_present,
        filename=bgm_path.name if bgm_present and bgm_path else None,
        audio_url=f"/api/projects/{project_id}/video/bgm/file" if bgm_present else None,
        duration_sec=project.get("bgm_audio_duration_sec") if bgm_present else None,
    )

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
        intro_audio_duration_sec=project.get("intro_audio_duration_sec"),
        loop_count=loop_count,
        export_preset=preset,
        output_ready=out_ready,
        output_url=f"/api/projects/{project_id}/video/output" if out_ready else None,
        thumbnail=thumb_info,
        bgm=bgm_info,
        video_template=tpl_cfg,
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


@router.post("/projects/{project_id}/video/thumbnail", response_model=ThumbnailInfoResponse)
async def upload_project_thumbnail(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
) -> ThumbnailInfoResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    orig_name = Path(file.filename or "thumbnail.png").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise AppError(
            error_code="INVALID_IMAGE_FORMAT",
            status_code=422,
            message_en=f"Unsupported image format '{ext}'. Allowed: .jpg, .jpeg, .png, .webp.",
            message_vi=f"Định dạng ảnh '{ext}' không được hỗ trợ. Chỉ hỗ trợ: .jpg, .jpeg, .png, .webp.",
        )

    data = await file.read()
    if not data:
        raise AppError(
            error_code="INVALID_IMAGE",
            status_code=422,
            message_en="Uploaded thumbnail image is empty.",
            message_vi="Tệp ảnh thumbnail tải lên bị trống.",
        )

    proj_dir = storage.ensure_project_dir(project_id)
    tmp_path = proj_dir / f"thumb_tmp_{int(time.time() * 1000)}{ext}"
    tmp_path.write_bytes(data)

    try:
        with Image.open(tmp_path) as img:
            img.verify()
    except Exception as exc:
        tmp_path.unlink(missing_ok=True)
        raise AppError(
            error_code="INVALID_IMAGE",
            status_code=422,
            message_en="The uploaded file is not a valid image.",
            message_vi="Tệp tải lên không phải là hình ảnh hợp lệ.",
        ) from exc

    for old in proj_dir.glob("thumbnail_source.*"):
        old.unlink(missing_ok=True)
    final_src = proj_dir / f"thumbnail_source{ext}"
    tmp_path.replace(final_src)

    raw_tpl = project.get("video_template") or {}
    fit_mode = str(raw_tpl.get("thumbnail_fit_mode") or "cover")
    blur_strength = int(raw_tpl.get("blur_strength") or 28)
    export_1280 = proj_dir / "thumbnail_1280x720.jpg"
    await asyncio.to_thread(
        render_thumbnail_images,
        final_src,
        export_1280,
        None,
        fit_mode,
        blur_strength,
    )

    await projects_repo.update(
        project_id,
        {
            "thumbnail_path": str(final_src),
            "output_thumbnail_path": str(export_1280),
            "status": "in_progress" if project["status"] == "draft" else project["status"],
        },
    )

    return ThumbnailInfoResponse(
        present=True,
        filename=final_src.name,
        preview_url=f"/api/projects/{project_id}/video/thumbnail/file",
        export_url=f"/api/projects/{project_id}/video/thumbnail/export",
        download_url=f"/api/projects/{project_id}/video/thumbnail/export?download=true",
        width=1280,
        height=720,
    )


@router.delete("/projects/{project_id}/video/thumbnail", response_model=ThumbnailInfoResponse)
async def delete_project_thumbnail(project_id: str, request: Request) -> ThumbnailInfoResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    proj_dir = storage.project_dir(project_id)
    if proj_dir.exists():
        for old in proj_dir.glob("thumbnail_source.*"):
            old.unlink(missing_ok=True)
        (proj_dir / "thumbnail_1280x720.jpg").unlink(missing_ok=True)

    await projects_repo.update(
        project_id,
        {"thumbnail_path": None, "output_thumbnail_path": None},
    )
    return ThumbnailInfoResponse(present=False)


@router.get("/projects/{project_id}/video/thumbnail/file")
async def get_project_thumbnail_file(project_id: str, request: Request) -> FileResponse:
    projects_repo = request.app.state.projects_repo
    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    raw = project.get("thumbnail_path")
    target = Path(raw) if raw else None
    if not target or not target.exists() or not target.is_file():
        raise AppError(
            error_code="THUMBNAIL_NOT_FOUND",
            status_code=404,
            message_en="Thumbnail image was not found.",
            message_vi="Không tìm thấy ảnh thumbnail.",
        )
    media_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }
    return FileResponse(target, media_type=media_map.get(target.suffix.lower(), "image/jpeg"), filename=target.name)


@router.get("/projects/{project_id}/video/thumbnail/export")
async def get_project_thumbnail_export(
    project_id: str,
    request: Request,
    download: bool = Query(False),
) -> FileResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage
    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    proj_dir = storage.project_dir(project_id)
    out_raw = project.get("output_thumbnail_path")
    target = Path(out_raw) if out_raw else (proj_dir / "thumbnail_1280x720.jpg")
    if not target.exists() and project.get("thumbnail_path"):
        src = Path(project["thumbnail_path"])
        if src.exists():
            raw_tpl = project.get("video_template") or {}
            await asyncio.to_thread(
                render_thumbnail_images,
                src,
                target,
                None,
                str(raw_tpl.get("thumbnail_fit_mode") or "cover"),
                int(raw_tpl.get("blur_strength") or 28),
            )
    if not target.exists() or not target.is_file():
        raise AppError(
            error_code="THUMBNAIL_NOT_FOUND",
            status_code=404,
            message_en="Exported 1280x720 thumbnail was not found.",
            message_vi="Không tìm thấy ảnh thumbnail 1280x720 đã xuất.",
        )

    if download:
        safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", project.get("title") or "looptalr").strip("_") or "looptalr"
        return FileResponse(target, media_type="image/jpeg", filename=f"{safe_title}_thumbnail_1280x720.jpg")
    return FileResponse(target, media_type="image/jpeg")


@router.post("/projects/{project_id}/video/bgm", response_model=BgmInfoResponse)
async def upload_project_bgm(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
) -> BgmInfoResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage
    composer = request.app.state.video_composer

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    orig_name = Path(file.filename or "bgm.mp3").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise AppError(
            error_code="INVALID_AUDIO_FORMAT",
            status_code=422,
            message_en=f"Unsupported audio format '{ext}'. Allowed: .mp3, .wav, .m4a, .aac, .ogg, .flac.",
            message_vi=f"Định dạng âm thanh '{ext}' không được hỗ trợ. Chỉ hỗ trợ: .mp3, .wav, .m4a, .aac, .ogg, .flac.",
        )

    data = await file.read()
    if not data:
        raise AppError(
            error_code="INVALID_AUDIO",
            status_code=422,
            message_en="Uploaded background music file is empty.",
            message_vi="Tệp nhạc nền tải lên bị trống.",
        )

    proj_dir = storage.ensure_project_dir(project_id)
    tmp_path = proj_dir / f"bgm_tmp_{int(time.time() * 1000)}{ext}"
    tmp_path.write_bytes(data)

    try:
        duration_sec = await asyncio.to_thread(composer.probe_audio_duration, tmp_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    for old in proj_dir.glob("bgm.*"):
        old.unlink(missing_ok=True)
    final_path = proj_dir / f"bgm{ext}"
    tmp_path.replace(final_path)

    await projects_repo.update(
        project_id,
        {
            "bgm_audio_path": str(final_path),
            "bgm_audio_duration_sec": duration_sec,
            "status": "in_progress" if project["status"] == "draft" else project["status"],
        },
    )

    return BgmInfoResponse(
        present=True,
        filename=final_path.name,
        audio_url=f"/api/projects/{project_id}/video/bgm/file",
        duration_sec=duration_sec,
    )


@router.delete("/projects/{project_id}/video/bgm", response_model=BgmInfoResponse)
async def delete_project_bgm(project_id: str, request: Request) -> BgmInfoResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    proj_dir = storage.project_dir(project_id)
    if proj_dir.exists():
        for old in proj_dir.glob("bgm.*"):
            old.unlink(missing_ok=True)

    await projects_repo.update(
        project_id,
        {"bgm_audio_path": None, "bgm_audio_duration_sec": None},
    )
    return BgmInfoResponse(present=False)


@router.get("/projects/{project_id}/video/bgm/file")
async def get_project_bgm_file(project_id: str, request: Request) -> FileResponse:
    projects_repo = request.app.state.projects_repo
    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    raw = project.get("bgm_audio_path")
    target = Path(raw) if raw else None
    if not target or not target.exists() or not target.is_file():
        raise AppError(
            error_code="BGM_NOT_FOUND",
            status_code=404,
            message_en="Background music file was not found.",
            message_vi="Không tìm thấy tệp nhạc nền.",
        )
    media_map = {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".aac": "audio/aac",
        ".ogg": "audio/ogg",
        ".flac": "audio/flac",
    }
    return FileResponse(target, media_type=media_map.get(target.suffix.lower(), "audio/mpeg"), filename=target.name)


@router.post("/projects/{project_id}/video/stickers/upload", response_model=StickerUploadResponse)
async def upload_sticker_asset(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
) -> StickerUploadResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage
    composer = request.app.state.video_composer

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    orig_name = Path(file.filename or "sticker.png").name
    ext = Path(orig_name).suffix.lower()
    if ext in ALLOWED_STICKER_IMAGE_EXTS:
        kind = "image"
    elif ext in ALLOWED_STICKER_GIF_EXTS:
        kind = "gif"
    else:
        raise AppError(
            error_code="INVALID_STICKER_FORMAT",
            status_code=422,
            message_en=f"Unsupported sticker format '{ext}'. Allowed: .png, .jpg, .webp, .gif, .mp4, .webm, .mov.",
            message_vi=f"Định dạng sticker '{ext}' không được hỗ trợ. Chỉ hỗ trợ: .png, .jpg, .webp, .gif, .mp4, .webm, .mov.",
        )

    data = await file.read()
    if not data:
        raise AppError(
            error_code="INVALID_STICKER",
            status_code=422,
            message_en="Uploaded sticker file is empty.",
            message_vi="Tệp sticker tải lên bị trống.",
        )

    stickers_dir = storage.ensure_project_dir(project_id) / "stickers"
    stickers_dir.mkdir(parents=True, exist_ok=True)
    asset_filename = f"stk_{uuid4().hex[:10]}{ext}"
    dest = stickers_dir / asset_filename
    dest.write_bytes(data)

    width = 256
    height = 256
    try:
        if ext in ALLOWED_STICKER_IMAGE_EXTS or ext == ".gif":
            with Image.open(dest) as img:
                width, height = img.size
        else:
            meta = await asyncio.to_thread(composer.probe, dest, False)
            width, height = meta.width, meta.height
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise AppError(
            error_code="INVALID_STICKER",
            status_code=422,
            message_en="The uploaded sticker file is invalid or corrupted.",
            message_vi="Tệp sticker tải lên không hợp lệ hoặc bị hỏng.",
        ) from exc

    return StickerUploadResponse(
        asset_filename=asset_filename,
        kind="gif" if kind == "gif" else "image",
        preview_url=f"/api/projects/{project_id}/video/stickers/{asset_filename}",
        width=width,
        height=height,
    )


@router.get("/projects/{project_id}/video/stickers/{filename}")
async def get_sticker_asset(project_id: str, filename: str, request: Request) -> FileResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    stickers_dir = (storage.project_dir(project_id) / "stickers").resolve()
    safe_name = Path(filename).name
    target = (stickers_dir / safe_name).resolve()
    if target.parent != stickers_dir or not target.exists() or not target.is_file():
        raise AppError(
            error_code="STICKER_NOT_FOUND",
            status_code=404,
            message_en="Sticker asset was not found.",
            message_vi="Không tìm thấy tệp sticker.",
        )

    media_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
    }
    return FileResponse(target, media_type=media_map.get(target.suffix.lower(), "application/octet-stream"), filename=safe_name)


@router.delete("/projects/{project_id}/video/stickers/{filename}")
async def delete_sticker_asset(project_id: str, filename: str, request: Request) -> dict[str, bool]:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    stickers_dir = (storage.project_dir(project_id) / "stickers").resolve()
    safe_name = Path(filename).name
    target = (stickers_dir / safe_name).resolve()
    if target.parent == stickers_dir and target.exists():
        target.unlink(missing_ok=True)
    return {"deleted": True}


@router.post("/channel-presets")
async def save_brand_preset(payload: BrandPresetSaveRequest, request: Request) -> dict[str, Any]:
    prefs_repo = request.app.state.prefs_repo
    storage = request.app.state.storage
    settings = request.app.state.settings

    preset_id = f"bp_{uuid4().hex[:10]}"
    preset_assets_dir = settings.data_dir / "channel_presets" / preset_id
    proj_stickers_dir = storage.project_dir(payload.project_id) / "stickers"

    for st in payload.template.stickers:
        if st.asset_filename:
            src = proj_stickers_dir / Path(st.asset_filename).name
            if src.exists() and src.is_file():
                preset_assets_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, preset_assets_dir / src.name)

    existing_pref = await prefs_repo.get("channel_presets")
    presets: list[dict[str, Any]] = list(existing_pref["value"]) if existing_pref and isinstance(existing_pref.get("value"), list) else []

    new_item = {
        "id": preset_id,
        "name": payload.name.strip(),
        "template": payload.template.model_dump(),
    }
    presets = [p for p in presets if str(p.get("name", "")).lower() != payload.name.strip().lower()]
    presets.insert(0, new_item)
    presets = presets[:15]
    await prefs_repo.set("channel_presets", presets)
    return {"preset": new_item, "presets": presets}


@router.post("/projects/{project_id}/channel-presets/{preset_id}/apply", response_model=VideoTemplateConfig)
async def apply_brand_preset(project_id: str, preset_id: str, request: Request) -> VideoTemplateConfig:
    projects_repo = request.app.state.projects_repo
    prefs_repo = request.app.state.prefs_repo
    storage = request.app.state.storage
    settings = request.app.state.settings

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    existing_pref = await prefs_repo.get("channel_presets")
    presets: list[dict[str, Any]] = list(existing_pref["value"]) if existing_pref and isinstance(existing_pref.get("value"), list) else []
    match = next((p for p in presets if p.get("id") == preset_id), None)
    if not match:
        raise AppError(
            error_code="PRESET_NOT_FOUND",
            status_code=404,
            message_en="Brand preset was not found.",
            message_vi="Không tìm thấy mẫu thương hiệu đã lưu.",
        )

    preset_assets_dir = settings.data_dir / "channel_presets" / preset_id
    proj_stickers_dir = storage.ensure_project_dir(project_id) / "stickers"
    if preset_assets_dir.exists():
        proj_stickers_dir.mkdir(parents=True, exist_ok=True)
        for item in preset_assets_dir.iterdir():
            if item.is_file():
                shutil.copy2(item, proj_stickers_dir / item.name)

    raw_tpl = match.get("template") or {}
    if not raw_tpl and match.get("channel_name"):
        raw_tpl = {"enabled": True, "channel_name": match["channel_name"]}
    tpl = VideoTemplateConfig(**raw_tpl)
    tpl.enabled = True
    await projects_repo.update(project_id, {"video_template": tpl.model_dump(), "export_preset": "youtube_16_9"})
    return tpl


@router.delete("/channel-presets/{preset_id}")
async def delete_brand_preset(preset_id: str, request: Request) -> dict[str, Any]:
    prefs_repo = request.app.state.prefs_repo
    settings = request.app.state.settings

    existing_pref = await prefs_repo.get("channel_presets")
    presets: list[dict[str, Any]] = list(existing_pref["value"]) if existing_pref and isinstance(existing_pref.get("value"), list) else []
    presets = [p for p in presets if p.get("id") != preset_id]
    await prefs_repo.set("channel_presets", presets)

    preset_assets_dir = settings.data_dir / "channel_presets" / Path(preset_id).name
    if preset_assets_dir.exists():
        shutil.rmtree(preset_assets_dir, ignore_errors=True)
    return {"presets": presets}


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
    raw_tpl = (
        payload.video_template.model_dump()
        if payload.video_template is not None
        else (project.get("video_template") or {})
    )
    try:
        tpl_cfg = VideoTemplateConfig(**raw_tpl) if isinstance(raw_tpl, dict) else VideoTemplateConfig()
    except Exception:
        tpl_cfg = VideoTemplateConfig()

    if tpl_cfg.enabled:
        preset = "youtube_16_9"

    update_fields: dict[str, Any] = {}
    if payload.export_preset and payload.export_preset != project.get("export_preset"):
        update_fields["export_preset"] = preset
    elif tpl_cfg.enabled and project.get("export_preset") != "youtube_16_9":
        update_fields["export_preset"] = "youtube_16_9"
    if payload.video_template is not None:
        update_fields["video_template"] = tpl_cfg.model_dump()
    if update_fields:
        project = await projects_repo.update(project_id, update_fields) or project

    estimated_mb = max(10.0, (audio_duration_sec / 60.0) * 18.0)
    health.check_preflight_resources(estimated_output_mb=estimated_mb)

    bg_path, bg_source = _resolve_bg_path(project, settings.assets_dir)
    tmp_dir = storage.project_tmp_dir(project_id)
    output_path = proj_dir / "output.mp4"
    output_thumbnail_path = proj_dir / "thumbnail_1280x720.jpg"

    intro_raw = project.get("intro_audio_path")
    intro_audio_path = Path(intro_raw) if intro_raw else None
    intro_audio_duration_sec = project.get("intro_audio_duration_sec")

    bgm_raw = project.get("bgm_audio_path")
    bgm_audio_path = Path(bgm_raw) if bgm_raw else None

    thumb_raw = project.get("thumbnail_path")
    thumbnail_path = Path(thumb_raw) if thumb_raw else None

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
                template_config=tpl_cfg,
                assets_dir=settings.assets_dir,
                intro_audio_path=intro_audio_path,
                intro_audio_duration_sec=intro_audio_duration_sec,
                bgm_audio_path=bgm_audio_path,
                thumbnail_path=thumbnail_path,
                output_thumbnail_path=output_thumbnail_path,
                stickers_dir=proj_dir / "stickers",
            )
        finally:
            storage.cleanup_tmp(project_id)

        ended_iso = datetime.now(timezone.utc).isoformat()
        duration_ms = int((time.perf_counter() - started_perf) * 1000)

        project_updates: dict[str, Any] = {
            "output_video_path": str(output_path),
            "export_preset": result.preset,
            "status": "completed",
        }
        if result.output_thumbnail_path:
            project_updates["output_thumbnail_path"] = result.output_thumbnail_path

        updated_project = await projects_repo.update(project_id, project_updates)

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
            "output_thumbnail_url": (
                f"/api/projects/{project_id}/video/thumbnail/export"
                if result.output_thumbnail_path
                else None
            ),
            "width": result.width,
            "height": result.height,
            "duration_sec": result.duration_sec,
            "preset": result.preset,
            "loop_count": result.loop_count,
            "used_preframe": result.used_preframe,
            "effective_intro_sec": result.effective_intro_sec,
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
