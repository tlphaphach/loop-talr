from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from backend.core.errors import AppError
from backend.schemas import JobResponse

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _job_not_found(job_id: str) -> AppError:
    return AppError(
        error_code="JOB_NOT_FOUND",
        status_code=404,
        message_en=f"Job '{job_id}' was not found.",
        message_vi=f"Không tìm thấy tác vụ '{job_id}'.",
        suggestion_en="Start a new task or refresh the page.",
        suggestion_vi="Hãy bắt đầu một tác vụ mới hoặc tải lại trang.",
    )


@router.get("/{job_id}", response_model=JobResponse)
async def get_job_status(job_id: str, request: Request) -> JobResponse:
    jobs = request.app.state.jobs
    job = jobs.get_job(job_id)
    if not job:
        raise _job_not_found(job_id)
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


@router.get("/{job_id}/events")
async def stream_job_events(job_id: str, request: Request) -> StreamingResponse:
    jobs = request.app.state.jobs
    job = jobs.get_job(job_id)
    if not job:
        raise _job_not_found(job_id)
    return StreamingResponse(
        jobs.subscribe(job_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{job_id}/cancel", response_model=JobResponse)
async def cancel_job(job_id: str, request: Request) -> JobResponse:
    jobs = request.app.state.jobs
    job = jobs.cancel_job(job_id)
    if not job:
        raise _job_not_found(job_id)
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
