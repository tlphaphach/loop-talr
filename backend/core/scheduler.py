from __future__ import annotations

import asyncio
import json
import logging
import threading
from typing import Any, AsyncIterator
from uuid import uuid4

from backend.core.pipeline import EpisodePipelineEngine
from backend.db.factory_repos import ChannelRepository, EpisodeRepository, QueueRepository
from backend.logging_config import trace_id_var

logger = logging.getLogger("looptalr.scheduler")


class StageBatchedScheduler:
    """Persistent SQLite-backed worker loop using Stage-Batched Resource Affinity."""

    def __init__(
        self,
        *,
        queue_repo: QueueRepository,
        episodes_repo: EpisodeRepository,
        channels_repo: ChannelRepository,
        pipeline: EpisodePipelineEngine,
        llm_provider: Any,
        tts_manager: Any,
    ) -> None:
        self.queue_repo = queue_repo
        self.episodes_repo = episodes_repo
        self.channels_repo = channels_repo
        self.pipeline = pipeline
        self.llm_provider = llm_provider
        self.tts_manager = tts_manager

        self.paused = False
        self.active_resource: str | None = None
        self.active_job: dict[str, Any] | None = None
        self._cancel_events: dict[str, threading.Event] = {}
        self._wake_event = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None
        self._subscribers: list[asyncio.Queue[dict[str, Any]]] = []

    async def start(self) -> None:
        recovered = await self.queue_repo.recover_interrupted_on_boot()
        if recovered:
            logger.info("Marked %d interrupted pipeline jobs on boot", recovered)
        self._stop_event.clear()
        self._worker_task = asyncio.create_task(self._worker_loop(), name="looptalr-factory-scheduler")

    async def stop(self) -> None:
        self._stop_event.set()
        for ev in self._cancel_events.values():
            ev.set()
        self._wake_event.set()
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        self._worker_task = None

    def notify(self) -> None:
        self._wake_event.set()

    async def pause(self) -> None:
        self.paused = True
        await self._broadcast("queue_paused")

    async def resume(self) -> None:
        self.paused = False
        self._wake_event.set()
        await self._broadcast("queue_resumed")

    async def cancel_job(self, job_id: str) -> dict[str, Any] | None:
        ev = self._cancel_events.get(job_id)
        if ev:
            ev.set()
        await self.queue_repo.mark_cancelled(job_id)
        job = await self.queue_repo.get(job_id)
        await self._broadcast("job_cancelled", job=job)
        return job

    async def cancel_episode(self, episode_id: str) -> list[str]:
        if self.active_job and self.active_job.get("episode_id") == episode_id:
            ev = self._cancel_events.get(self.active_job["id"])
            if ev:
                ev.set()
        cancelled_ids = await self.queue_repo.cancel_episode_jobs(episode_id)
        await self.episodes_repo.update(episode_id, {"status": "cancelled"})
        await self._broadcast("episode_cancelled", episode_id=episode_id)
        return cancelled_ids

    async def enqueue_episode_stage(
        self,
        episode_id: str,
        stage_name: str,
        *,
        priority: int | None = None,
    ) -> dict[str, Any]:
        episode = await self.episodes_repo.get(episode_id)
        if not episode:
            raise ValueError(f"Episode '{episode_id}' not found")
        channel = await self.channels_repo.get(episode["channel_id"])
        max_retries = int((channel or {}).get("max_retries", 2))
        prio = int(priority if priority is not None else episode.get("priority", 0))
        trace_id = trace_id_var.get("-")
        if trace_id == "-":
            trace_id = uuid4().hex[:12]

        await self.episodes_repo.update(
            episode_id,
            {"status": "queued", "current_stage": stage_name, "error_summary": None},
        )
        job = await self.queue_repo.enqueue(
            episode_id=episode_id,
            channel_id=episode["channel_id"],
            stage_name=stage_name,
            priority=prio,
            max_attempts=max_retries + 1,
            trace_id=trace_id,
        )
        self._wake_event.set()
        await self._broadcast("job_enqueued", job=job)
        return job

    async def get_state(self) -> dict[str, Any]:
        counts = await self.queue_repo.get_counts()
        jobs = await self.queue_repo.list_jobs(limit=100)
        return {
            "paused": self.paused,
            "active_resource": self.active_resource,
            "active_job": self.active_job,
            "counts": counts,
            "jobs": jobs,
        }

    async def subscribe(self) -> AsyncIterator[str]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.append(q)
        try:
            initial = await self.get_state()
            yield f"data: {json.dumps({'event': 'snapshot', 'state': initial}, ensure_ascii=False)}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(msg, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            if q in self._subscribers:
                self._subscribers.remove(q)

    async def _broadcast(self, event: str, **extra: Any) -> None:
        if not self._subscribers:
            return
        state = await self.get_state()
        payload = {"event": event, "state": state, **extra}
        for q in list(self._subscribers):
            q.put_nowait(payload)

    async def _switch_resource(self, next_resource: str) -> None:
        if self.active_resource == next_resource:
            return
        if self.active_resource == "llm":
            logger.info("Stage batch switch: unloading LLM before %s batch", next_resource)
            try:
                await self.llm_provider.unload()
            except Exception as exc:
                logger.warning("LLM unload warning: %s", exc)
        elif self.active_resource == "tts":
            logger.info("Stage batch switch: unloading TTS before %s batch", next_resource)
            try:
                self.tts_manager.unload_all()
            except Exception as exc:
                logger.warning("TTS unload warning: %s", exc)
        self.active_resource = next_resource

    async def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                if self.paused:
                    self._wake_event.clear()
                    try:
                        await asyncio.wait_for(self._wake_event.wait(), timeout=2.0)
                    except asyncio.TimeoutError:
                        pass
                    continue

                job = await self.queue_repo.pick_next_job(self.active_resource)
                if not job:
                    if self.active_resource is not None:
                        await self._switch_resource("idle")
                        self.active_resource = None
                    self._wake_event.clear()
                    try:
                        await asyncio.wait_for(self._wake_event.wait(), timeout=2.0)
                    except asyncio.TimeoutError:
                        pass
                    continue

                await self._execute_job(job)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Scheduler loop error: %s", exc)
                await asyncio.sleep(1.0)

    async def _execute_job(self, job: dict[str, Any]) -> None:
        job_id = job["id"]
        trace_id = uuid4().hex[:12]
        token = trace_id_var.set(trace_id)
        cancel_ev = threading.Event()
        self._cancel_events[job_id] = cancel_ev

        try:
            await self._switch_resource(job["resource_type"])
            running_job = await self.queue_repo.mark_running(job_id, trace_id)
            self.active_job = running_job
            await self._broadcast("job_started", job=running_job)

            outcome = await self.pipeline.execute_stage(
                episode_id=job["episode_id"],
                stage_name=job["stage_name"],
                attempt=int((running_job or job).get("attempts", 1)),
                trace_id=trace_id,
                cancel_event=cancel_ev,
            )

            await self.queue_repo.mark_completed(job_id)
            next_stage = outcome.get("next_stage")
            if next_stage:
                await self.enqueue_episode_stage(
                    job["episode_id"],
                    next_stage,
                    priority=int(job.get("priority", 0)),
                )
            await self._broadcast("job_completed", job_id=job_id, episode_id=job["episode_id"])

        except asyncio.CancelledError:
            await self.queue_repo.mark_cancelled(job_id)
            await self._broadcast("job_cancelled", job_id=job_id, episode_id=job["episode_id"])
        except Exception as exc:
            err_payload = {
                "error_code": getattr(exc, "error_code", "JOB_FAILED"),
                "message_en": getattr(exc, "message_en", str(exc)),
                "message_vi": getattr(exc, "message_vi", str(exc)),
                "trace_id": trace_id,
            }
            logger.exception("Pipeline job %s failed (%s)", job_id, trace_id, exc_info=exc)
            await self.queue_repo.mark_failed(job_id, err_payload)

            # Automatic retry if attempts < max_attempts
            latest = await self.queue_repo.get(job_id)
            if latest and int(latest.get("attempts", 1)) < int(latest.get("max_attempts", 1)):
                await self.queue_repo.requeue_job(job_id)
                await self._broadcast("job_requeued", job=latest)
            else:
                await self._broadcast("job_failed", job=latest, error=err_payload)
        finally:
            self._cancel_events.pop(job_id, None)
            self.active_job = None
            trace_id_var.reset(token)
