from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable
from uuid import uuid4

from backend.logging_config import trace_id_var

logger = logging.getLogger("looptalr.jobs")


@dataclass
class JobRecord:
    job_id: str
    project_id: str
    job_type: str
    trace_id: str
    status: str = "queued"
    stage: str = "queued"
    progress: float = 0.0
    message_en: str = "Queued"
    message_vi: str = "Đang chờ"
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    events: list[dict[str, Any]] = field(default_factory=list)
    subscribers: list[asyncio.Queue[dict[str, Any]]] = field(default_factory=list)
    cancel_event: threading.Event = field(default_factory=threading.Event)


class JobManager:
    """In-memory SSE job runner with single heavy-job semaphore (NFR-4)."""

    def __init__(self) -> None:
        self.heavy_job_semaphore = asyncio.Semaphore(1)
        self._jobs: dict[str, JobRecord] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def create_job(self, project_id: str, job_type: str, trace_id: str | None = None) -> JobRecord:
        job_id = uuid4().hex[:12]
        tid = trace_id or trace_id_var.get("-")
        job = JobRecord(
            job_id=job_id,
            project_id=project_id,
            job_type=job_type,
            trace_id=tid,
        )
        self._jobs[job_id] = job
        return job

    def get_job(self, job_id: str) -> JobRecord | None:
        return self._jobs.get(job_id)

    def _push_event(self, job: JobRecord, payload: dict[str, Any]) -> None:
        job.events.append(payload)
        for queue in list(job.subscribers):
            queue.put_nowait(payload)

    def emit(
        self,
        job_id: str,
        stage: str,
        progress: float,
        message_en: str,
        message_vi: str,
        status: str | None = None,
        technical: dict[str, Any] | None = None,
    ) -> None:
        job = self._jobs.get(job_id)
        if not job or job.status in {"completed", "failed", "cancelled"}:
            return
        if status is not None:
            job.status = status
        elif job.status == "queued":
            job.status = "running"
        job.stage = stage
        job.progress = max(0.0, min(100.0, float(progress)))
        job.message_en = message_en
        job.message_vi = message_vi
        job.updated_at = time.time()

        payload: dict[str, Any] = {
            "job_id": job.job_id,
            "project_id": job.project_id,
            "job_type": job.job_type,
            "trace_id": job.trace_id,
            "status": job.status,
            "stage": job.stage,
            "progress": job.progress,
            "message_en": message_en,
            "message_vi": message_vi,
            "timestamp": job.updated_at,
        }
        if technical is not None:
            payload["technical"] = technical
        self._push_event(job, payload)

    def complete_job(
        self,
        job_id: str,
        result: dict[str, Any] | None = None,
        message_en: str = "Completed",
        message_vi: str = "Hoàn thành",
    ) -> None:
        job = self._jobs.get(job_id)
        if not job:
            return
        job.status = "completed"
        job.stage = "completed"
        job.progress = 100.0
        job.result = result
        job.message_en = message_en
        job.message_vi = message_vi
        job.updated_at = time.time()

        payload: dict[str, Any] = {
            "job_id": job.job_id,
            "project_id": job.project_id,
            "job_type": job.job_type,
            "trace_id": job.trace_id,
            "status": "completed",
            "stage": "completed",
            "progress": 100.0,
            "message_en": message_en,
            "message_vi": message_vi,
            "result": result,
            "timestamp": job.updated_at,
        }
        self._push_event(job, payload)

    def fail_job(self, job_id: str, error_payload: dict[str, Any]) -> None:
        job = self._jobs.get(job_id)
        if not job:
            return
        job.status = "failed"
        job.stage = "failed"
        job.error = error_payload
        job.message_en = error_payload.get("message_en", "Job failed")
        job.message_vi = error_payload.get("message_vi", "Tác vụ thất bại")
        job.updated_at = time.time()

        payload: dict[str, Any] = {
            "job_id": job.job_id,
            "project_id": job.project_id,
            "job_type": job.job_type,
            "trace_id": job.trace_id,
            "status": "failed",
            "stage": "failed",
            "progress": job.progress,
            "message_en": job.message_en,
            "message_vi": job.message_vi,
            "error": error_payload,
            "timestamp": job.updated_at,
        }
        self._push_event(job, payload)

    def cancel_job(self, job_id: str) -> JobRecord | None:
        job = self._jobs.get(job_id)
        if not job:
            return None
        if job.status in {"completed", "failed", "cancelled"}:
            return job
        job.cancel_event.set()
        task = self._tasks.get(job_id)
        if task and not task.done():
            task.cancel()
        job.status = "cancelled"
        job.stage = "cancelled"
        job.message_en = "Generation cancelled."
        job.message_vi = "Đã hủy quá trình tạo."
        job.updated_at = time.time()

        payload: dict[str, Any] = {
            "job_id": job.job_id,
            "project_id": job.project_id,
            "job_type": job.job_type,
            "trace_id": job.trace_id,
            "status": "cancelled",
            "stage": "cancelled",
            "progress": job.progress,
            "message_en": job.message_en,
            "message_vi": job.message_vi,
            "timestamp": job.updated_at,
        }
        self._push_event(job, payload)
        return job

    def run_job(self, job_id: str, coro_factory: Callable[[], Awaitable[dict[str, Any] | None]]) -> asyncio.Task[None]:
        async def _runner() -> None:
            job = self._jobs[job_id]
            token = trace_id_var.set(job.trace_id)
            try:
                async with self.heavy_job_semaphore:
                    if job.cancel_event.is_set() or job.status == "cancelled":
                        if job.status != "cancelled":
                            self.cancel_job(job_id)
                        return
                    self.emit(
                        job_id,
                        stage="starting",
                        progress=1.0,
                        message_en="Starting task...",
                        message_vi="Đang bắt đầu tác vụ...",
                        status="running",
                    )
                    result = await coro_factory()
                    if job.cancel_event.is_set() or job.status == "cancelled":
                        if job.status != "cancelled":
                            self.cancel_job(job_id)
                        return
                    if job.status not in {"completed", "failed", "cancelled"}:
                        self.complete_job(job_id, result=result)
            except asyncio.CancelledError:
                logger.info("Background job %s cancelled", job_id)
                if job.status != "cancelled":
                    self.cancel_job(job_id)
            except Exception as exc:
                if job.cancel_event.is_set() or job.status == "cancelled":
                    logger.info("Background job %s stopped after cancel", job_id)
                    if job.status != "cancelled":
                        self.cancel_job(job_id)
                    return
                logger.exception("Background job %s failed", job_id, exc_info=exc)
                self.fail_job(
                    job_id,
                    {
                        "error_code": getattr(exc, "error_code", "JOB_FAILED"),
                        "message_en": getattr(exc, "message_en", str(exc)),
                        "message_vi": getattr(exc, "message_vi", str(exc)),
                        "suggestion_en": getattr(exc, "suggestion_en", "Check looptalr.log with the trace_id."),
                        "suggestion_vi": getattr(exc, "suggestion_vi", "Kiểm tra looptalr.log với mã trace_id."),
                        "trace_id": job.trace_id,
                    },
                )
            finally:
                trace_id_var.reset(token)

        task = asyncio.create_task(_runner())
        self._tasks[job_id] = task
        return task

    async def subscribe(self, job_id: str) -> AsyncIterator[str]:
        job = self._jobs.get(job_id)
        if not job:
            return

        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        job.subscribers.append(queue)
        try:
            # Replay history first
            sent_count = 0
            for event in list(job.events):
                sent_count += 1
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                if event.get("status") in {"completed", "failed", "cancelled"}:
                    return

            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    if event.get("status") in {"completed", "failed", "cancelled"}:
                        return
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            if queue in job.subscribers:
                job.subscribers.remove(queue)
