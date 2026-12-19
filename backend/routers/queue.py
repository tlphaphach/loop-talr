from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from backend.core.errors import AppError
from backend.schemas import QueueStateResponse

router = APIRouter(prefix="/api/queue", tags=["queue"])


@router.get("", response_model=QueueStateResponse)
async def get_queue_state(request: Request) -> dict[str, Any]:
    scheduler = request.app.state.scheduler
    return await scheduler.get_state()


@router.post("/pause", response_model=QueueStateResponse)
async def pause_queue(request: Request) -> dict[str, Any]:
    scheduler = request.app.state.scheduler
    await scheduler.pause()
    return await scheduler.get_state()


@router.post("/resume", response_model=QueueStateResponse)
async def resume_queue(request: Request) -> dict[str, Any]:
    scheduler = request.app.state.scheduler
    await scheduler.resume()
    return await scheduler.get_state()


@router.post("/recover")
async def recover_interrupted_jobs(request: Request) -> dict[str, Any]:
    queue_repo = request.app.state.queue_repo
    scheduler = request.app.state.scheduler
    count = await queue_repo.requeue_all_interrupted()
    scheduler.notify()
    return {"requeued": count}


@router.post("/jobs/{job_id}/cancel")
async def cancel_queue_job(job_id: str, request: Request) -> dict[str, Any]:
    scheduler = request.app.state.scheduler
    job = await scheduler.cancel_job(job_id)
    if not job:
        raise AppError(
            error_code="JOB_NOT_FOUND",
            status_code=404,
            message_en=f"Queue job '{job_id}' was not found.",
            message_vi=f"Không tìm thấy tác vụ '{job_id}'.",
            suggestion_en="Refresh the queue list.",
            suggestion_vi="Hãy tải lại hàng đợi.",
        )
    return {"job": job}


@router.post("/jobs/{job_id}/retry")
async def retry_queue_job(job_id: str, request: Request) -> dict[str, Any]:
    queue_repo = request.app.state.queue_repo
    episodes_repo = request.app.state.episodes_repo
    scheduler = request.app.state.scheduler
    job = await queue_repo.requeue_job(job_id)
    if not job:
        raise AppError(
            error_code="JOB_NOT_FOUND",
            status_code=404,
            message_en=f"Queue job '{job_id}' was not found.",
            message_vi=f"Không tìm thấy tác vụ '{job_id}'.",
            suggestion_en="Refresh the queue list.",
            suggestion_vi="Hãy tải lại hàng đợi.",
        )
    await episodes_repo.update(
        job["episode_id"],
        {"status": "queued", "current_stage": job["stage_name"], "error_summary": None},
    )
    scheduler.notify()
    return {"job": job}


@router.get("/events")
async def stream_queue_events(request: Request) -> StreamingResponse:
    scheduler = request.app.state.scheduler
    return StreamingResponse(
        scheduler.subscribe(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
