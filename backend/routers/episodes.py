from __future__ import annotations

import os
import platform
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse

from backend.core.errors import AppError
from backend.schemas import (
    EpisodeCreate,
    EpisodeResponse,
    EpisodeStageRunResponse,
    EpisodeUpdate,
    GateDecisionRequest,
    OpenFolderResponse,
    RetryStageRequest,
)

router = APIRouter(prefix="/api/episodes", tags=["episodes"])


def _episode_not_found(episode_id: str) -> AppError:
    return AppError(
        error_code="EPISODE_NOT_FOUND",
        status_code=404,
        message_en=f"Episode '{episode_id}' was not found.",
        message_vi=f"Không tìm thấy tập '{episode_id}'.",
        suggestion_en="Refresh the pipeline board.",
        suggestion_vi="Hãy tải lại bảng quy trình.",
    )


@router.get("", response_model=dict[str, list[EpisodeResponse]])
async def list_episodes(
    request: Request,
    channel_id: str | None = None,
    status: str | None = None,
    stage: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    return {
        "episodes": await repo.list_all(
            channel_id=channel_id,
            status=status,
            stage=stage,
            search=search,
        )
    }


@router.post("", response_model=EpisodeResponse, status_code=201)
async def create_episode(payload: EpisodeCreate, request: Request) -> dict[str, Any]:
    channels_repo = request.app.state.channels_repo
    episodes_repo = request.app.state.episodes_repo
    scheduler = request.app.state.scheduler

    ch = await channels_repo.get(payload.channel_id)
    if not ch:
        raise AppError(
            error_code="CHANNEL_NOT_FOUND",
            status_code=404,
            message_en=f"Channel '{payload.channel_id}' was not found.",
            message_vi=f"Không tìm thấy kênh '{payload.channel_id}'.",
            suggestion_en="Select an existing channel.",
            suggestion_vi="Hãy chọn một kênh đang có.",
        )

    ep = await episodes_repo.create(
        channel_id=payload.channel_id,
        title=payload.title,
        prompt_text=payload.prompt_text,
        story_text=payload.story_text,
        story_source=payload.story_source,
        target_words=payload.target_words,
        intro_text=payload.intro_text,
        priority=payload.priority,
        channel_defaults=ch,
    )
    if payload.auto_enqueue:
        stage = "narrator" if (ep["story_source"] == "paste" and ep["word_count"] > 0) else "story"
        await scheduler.enqueue_episode_stage(ep["id"], stage, priority=ep["priority"])
        ep = await episodes_repo.get(ep["id"]) or ep
    return ep


@router.get("/{episode_id}", response_model=EpisodeResponse)
async def get_episode(episode_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)
    return ep


@router.patch("/{episode_id}", response_model=EpisodeResponse)
async def update_episode(episode_id: str, payload: EpisodeUpdate, request: Request) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    updated = await repo.update(episode_id, payload.model_dump(exclude_unset=True))
    if not updated:
        raise _episode_not_found(episode_id)
    return updated


@router.delete("/{episode_id}")
async def delete_episode(episode_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    scheduler = request.app.state.scheduler
    storage = request.app.state.storage
    if not await repo.get(episode_id):
        raise _episode_not_found(episode_id)
    await scheduler.cancel_episode(episode_id)
    deleted = await repo.delete(episode_id)
    storage.delete_project_dir(episode_id)
    return {"deleted": deleted, "episode_id": episode_id}


@router.post("/{episode_id}/enqueue", response_model=dict[str, Any])
async def enqueue_episode(episode_id: str, request: Request, stage_name: str | None = None) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    scheduler = request.app.state.scheduler
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)

    target_stage = stage_name
    if not target_stage:
        if ep["current_stage"] in {"story", "narrator", "render", "package"}:
            target_stage = ep["current_stage"]
        elif ep["story_source"] == "paste" and ep["word_count"] > 0:
            target_stage = "narrator"
        else:
            target_stage = "story"

    job = await scheduler.enqueue_episode_stage(episode_id, target_stage, priority=ep.get("priority", 0))
    return {"episode": await repo.get(episode_id), "job": job}


@router.post("/{episode_id}/approve", response_model=dict[str, Any])
async def approve_episode_gate(
    episode_id: str,
    request: Request,
    payload: GateDecisionRequest | None = None,
) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    scheduler = request.app.state.scheduler
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)
    if ep["status"] != "awaiting_approval":
        raise AppError(
            error_code="EPISODE_NOT_AWAITING_APPROVAL",
            status_code=400,
            message_en="Episode is not currently waiting at an approval gate.",
            message_vi="Tập này hiện không ở trạng thái chờ duyệt.",
            suggestion_en="Only episodes in 'awaiting_approval' can be approved.",
            suggestion_vi="Chỉ có thể duyệt tập đang ở trạng thái chờ duyệt.",
        )

    gate = ep.get("approval_gate")
    if gate == "publish" or ep.get("current_stage") == "done":
        updated = await repo.update(
            episode_id,
            {"status": "completed", "current_stage": "done", "approval_gate": None},
        )
        return {"episode": updated, "job": None}

    next_stage = ep["current_stage"] if ep["current_stage"] in {"story", "narrator", "render", "package"} else "narrator"
    await repo.update(episode_id, {"approval_gate": None})
    job = await scheduler.enqueue_episode_stage(episode_id, next_stage, priority=ep.get("priority", 0))
    return {"episode": await repo.get(episode_id), "job": job}


@router.post("/{episode_id}/reject", response_model=EpisodeResponse)
async def reject_episode_gate(
    episode_id: str,
    request: Request,
    payload: GateDecisionRequest | None = None,
) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)
    note = (payload.note if payload else "").strip()
    updated = await repo.update(
        episode_id,
        {
            "status": "backlog",
            "approval_gate": None,
            "error_summary": note or None,
        },
    )
    assert updated is not None
    return updated


@router.post("/{episode_id}/retry", response_model=dict[str, Any])
async def retry_episode_stage(
    episode_id: str,
    request: Request,
    payload: RetryStageRequest | None = None,
) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    scheduler = request.app.state.scheduler
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)

    stage = (payload.stage_name if payload else None) or ep.get("current_stage") or "story"
    if stage not in {"story", "narrator", "render", "package"}:
        stage = "story"
    job = await scheduler.enqueue_episode_stage(episode_id, stage, priority=ep.get("priority", 0))
    return {"episode": await repo.get(episode_id), "job": job}


@router.post("/{episode_id}/cancel", response_model=dict[str, Any])
async def cancel_episode(episode_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    scheduler = request.app.state.scheduler
    if not await repo.get(episode_id):
        raise _episode_not_found(episode_id)
    cancelled_ids = await scheduler.cancel_episode(episode_id)
    return {"episode": await repo.get(episode_id), "cancelled_job_ids": cancelled_ids}


@router.get("/{episode_id}/runs", response_model=dict[str, list[EpisodeStageRunResponse]])
async def list_episode_runs(episode_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    if not await repo.get(episode_id):
        raise _episode_not_found(episode_id)
    return {"runs": await repo.list_stage_runs(episode_id)}


@router.get("/{episode_id}/audio")
async def get_episode_audio(episode_id: str, request: Request) -> FileResponse:
    repo = request.app.state.episodes_repo
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)
    raw = ep.get("audio_path")
    if not raw or not Path(raw).exists():
        raise AppError(
            error_code="AUDIO_NOT_FOUND",
            status_code=404,
            message_en="Episode narration audio is not available yet.",
            message_vi="Tệp âm thanh thuyết minh của tập chưa sẵn sàng.",
            suggestion_en="Run the Narrator stage first.",
            suggestion_vi="Hãy chạy bước Giọng đọc trước.",
        )
    return FileResponse(Path(raw), media_type="audio/wav", filename=f"{episode_id}_narration.wav")


@router.get("/{episode_id}/thumbnail")
async def get_episode_thumbnail(episode_id: str, request: Request) -> FileResponse:
    repo = request.app.state.episodes_repo
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)
    raw = ep.get("output_thumbnail_path") or ep.get("thumbnail_path")
    if not raw or not Path(raw).exists():
        raise AppError(
            error_code="THUMBNAIL_NOT_FOUND",
            status_code=404,
            message_en="Episode thumbnail is not available.",
            message_vi="Ảnh thumbnail của tập chưa sẵn sàng.",
            suggestion_en="Upload a thumbnail or render the episode first.",
            suggestion_vi="Hãy tải lên thumbnail hoặc xuất video trước.",
        )
    return FileResponse(Path(raw), filename=Path(raw).name)


@router.get("/{episode_id}/output")
async def get_episode_output(episode_id: str, request: Request, download: bool = False) -> FileResponse:
    repo = request.app.state.episodes_repo
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)
    raw = ep.get("output_video_path")
    if not raw or not Path(raw).exists():
        raise AppError(
            error_code="OUTPUT_VIDEO_NOT_FOUND",
            status_code=404,
            message_en="Output video is not available yet.",
            message_vi="Video đầu ra chưa sẵn sàng.",
            suggestion_en="Run the Render stage first.",
            suggestion_vi="Hãy chạy bước Xuất video trước.",
        )
    filename = f"{episode_id}.mp4" if download else None
    return FileResponse(Path(raw), media_type="video/mp4", filename=filename)


@router.post("/{episode_id}/open-folder", response_model=OpenFolderResponse)
async def open_episode_folder(episode_id: str, request: Request) -> OpenFolderResponse:
    repo = request.app.state.episodes_repo
    storage = request.app.state.storage
    ep = await repo.get(episode_id)
    if not ep:
        raise _episode_not_found(episode_id)

    folder = Path(ep["delivery_path"]) if ep.get("delivery_path") and Path(ep["delivery_path"]).exists() else storage.episode_dir(episode_id)
    sys_name = platform.system().lower()
    opened = False
    try:
        if sys_name == "windows":
            os.startfile(str(folder))  # type: ignore[attr-defined]
            opened = True
        elif sys_name == "darwin":
            subprocess.Popen(["open", str(folder)])
            opened = True
        else:
            subprocess.Popen(["xdg-open", str(folder)])
            opened = True
    except Exception:
        opened = False

    return OpenFolderResponse(opened=opened, folder_path=str(folder), platform=sys_name)
