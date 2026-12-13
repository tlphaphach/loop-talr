from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request

from backend.core.errors import AppError
from backend.schemas import (
    OpenFolderResponse,
    OutputVideoInfo,
    ProjectReportResponse,
    ProjectResponse,
    StepTimingItem,
)

router = APIRouter(prefix="/api/projects", tags=["report"])

CANONICAL_STEPS: tuple[Literal["story", "narrator", "background", "render"], ...] = (
    "story",
    "narrator",
    "background",
    "render",
)


def _project_not_found(project_id: str) -> AppError:
    return AppError(
        error_code="PROJECT_NOT_FOUND",
        status_code=404,
        message_en=f"Project '{project_id}' was not found.",
        message_vi=f"Không tìm thấy dự án '{project_id}'.",
        suggestion_en="Return to the Projects Dashboard and select an existing project.",
        suggestion_vi="Quay lại Bảng điều khiển Dự án và chọn một dự án hiện có.",
    )


def open_local_folder(folder: Path) -> None:
    """Open a local directory in the OS file manager without blocking."""
    target = str(folder)
    if sys.platform == "darwin":
        subprocess.Popen(["open", target])
    elif sys.platform == "win32":
        try:
            os.startfile(target)  # type: ignore[attr-defined]
        except OSError:
            subprocess.Popen(["explorer", target])
    else:
        subprocess.Popen(["xdg-open", target])


@router.get("/{project_id}/report", response_model=ProjectReportResponse)
async def get_project_report(project_id: str, request: Request) -> ProjectReportResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    metrics = await projects_repo.get_step_metrics(project_id)
    grouped: dict[str, list[dict[str, Any]]] = {name: [] for name in CANONICAL_STEPS}
    for row in metrics:
        name = row.get("step_name")
        if name in grouped:
            grouped[name].append(row)

    steps: list[StepTimingItem] = []
    for name in CANONICAL_STEPS:
        rows = grouped[name]
        duration_ms = sum(int(r.get("duration_ms") or 0) for r in rows)
        last_row = rows[-1] if rows else None
        steps.append(
            StepTimingItem(
                step_name=name,
                duration_ms=duration_ms,
                runs=len(rows),
                last_ended_at=last_row.get("ended_at") if last_row else None,
                metadata=dict(last_row.get("metadata") or {}) if last_row else {},
            )
        )

    total_duration_ms = sum(s.duration_ms for s in steps)
    prompt_tokens = int(project.get("prompt_tokens") or 0)
    completion_tokens = int(project.get("completion_tokens") or 0)
    total_tokens = prompt_tokens + completion_tokens
    ai_used = project.get("story_source") == "ai" and (
        total_tokens > 0 or bool(project.get("llm_model"))
    )

    proj_dir = storage.ensure_project_dir(project_id).resolve()
    out_raw = project.get("output_video_path")
    output_path = Path(out_raw).resolve() if out_raw else (proj_dir / "output.mp4").resolve()
    if output_path.parent != proj_dir:
        output_path = (proj_dir / "output.mp4").resolve()

    ready = output_path.exists() and output_path.is_file()
    render_meta = steps[-1].metadata if steps else {}

    file_size_bytes: int | None = render_meta.get("file_size_bytes")
    if ready and file_size_bytes is None:
        try:
            file_size_bytes = output_path.stat().st_size
        except OSError:
            file_size_bytes = None

    out_thumb_raw = project.get("output_thumbnail_path")
    out_thumb_path = Path(out_thumb_raw).resolve() if out_thumb_raw else (proj_dir / "thumbnail_1280x720.jpg").resolve()
    thumb_ready = out_thumb_path.exists() and out_thumb_path.is_file()

    output_video = OutputVideoInfo(
        ready=ready,
        path=str(output_path) if ready else None,
        folder_path=str(proj_dir),
        stream_url=f"/api/projects/{project_id}/video/output" if ready else None,
        download_url=f"/api/projects/{project_id}/video/output?download=true" if ready else None,
        width=render_meta.get("width"),
        height=render_meta.get("height"),
        duration_sec=render_meta.get("duration_sec"),
        fps=render_meta.get("fps"),
        file_size_bytes=file_size_bytes,
        export_preset=project.get("export_preset") or "keep_original",
        output_thumbnail_url=f"/api/projects/{project_id}/video/thumbnail/export" if thumb_ready else None,
        output_thumbnail_download_url=f"/api/projects/{project_id}/video/thumbnail/export?download=true" if thumb_ready else None,
        output_thumbnail_path=str(out_thumb_path) if thumb_ready else None,
    )

    return ProjectReportResponse(
        project=ProjectResponse(**project),
        steps=steps,
        total_duration_ms=total_duration_ms,
        ai_used=ai_used,
        llm_model=project.get("llm_model"),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        output_video=output_video,
    )


@router.post("/{project_id}/open-folder", response_model=OpenFolderResponse)
async def open_project_folder(project_id: str, request: Request) -> OpenFolderResponse:
    projects_repo = request.app.state.projects_repo
    storage = request.app.state.storage

    project = await projects_repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    folder = storage.ensure_project_dir(project_id).resolve()
    try:
        open_local_folder(folder)
    except OSError as exc:
        raise AppError(
            error_code="OPEN_FOLDER_FAILED",
            status_code=500,
            message_en=f"Could not open folder '{folder}': {exc}",
            message_vi=f"Không thể mở thư mục '{folder}': {exc}",
            suggestion_en="Open the output path manually in your file manager.",
            suggestion_vi="Hãy mở đường dẫn thư mục đầu ra thủ công trong trình quản lý tệp.",
        ) from exc

    return OpenFolderResponse(
        opened=True,
        folder_path=str(folder),
        platform=sys.platform,
    )
