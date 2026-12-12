from __future__ import annotations

import asyncio
import inspect
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator
from uuid import uuid4

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import StreamingResponse

from backend.core.errors import AppError, build_error_payload
from backend.logging_config import trace_id_var
from backend.providers.llm.harness import StoryMemoryStore
from backend.schemas import StoryGenerateRequest, StoryMemoryResponse, StoryStatusResponse, StoryTranscribeResponse

logger = logging.getLogger("looptalr.story")

router = APIRouter(prefix="/api", tags=["story"])

MAX_STT_AUDIO_BYTES = 25 * 1024 * 1024


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _project_not_found(project_id: str) -> AppError:
    return AppError(
        error_code="PROJECT_NOT_FOUND",
        status_code=404,
        message_en=f"Project '{project_id}' was not found.",
        message_vi=f"Không tìm thấy dự án '{project_id}'.",
        suggestion_en="Return to the Projects Dashboard and select an existing project.",
        suggestion_vi="Quay lại Bảng điều khiển Dự án và chọn một dự án hiện có.",
    )


@router.get("/story/status", response_model=StoryStatusResponse)
async def get_story_status(request: Request) -> StoryStatusResponse:
    health = request.app.state.health
    stt = request.app.state.stt_provider
    ollama = await health._check_ollama()
    llm_status = health.get_llm_status(ollama)
    return StoryStatusResponse(
        ollama_running=ollama["running"],
        ollama_model_ready=ollama["model_ready"],
        ollama_model=ollama["model"],
        llm_backend=llm_status["llm_backend"],
        llm_runtime_ready=llm_status["llm_runtime_ready"],
        llm_model_ready=llm_status["llm_model_ready"],
        llm_on_demand_supported=llm_status["llm_on_demand_supported"],
        stt_available=stt.is_available(),
        whisper_model=stt.model_size,
    )


@router.get("/projects/{project_id}/story/memory", response_model=StoryMemoryResponse)
async def get_story_memory(project_id: str, request: Request) -> StoryMemoryResponse:
    repo = request.app.state.projects_repo
    project = await repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    memory_repo = getattr(request.app.state, "story_memory_repo", None)
    if memory_repo is None:
        return StoryMemoryResponse(project_id=project_id)

    bible_row = await memory_repo.get_bible(project_id)
    checkpoints = await memory_repo.list_checkpoints(project_id)
    compact_cps = [
        {
            "scene_index": cp["scene_index"],
            "beat_summary": cp["beat_summary"],
            "scene_summary": cp["scene_summary"],
            "word_count": cp["word_count"],
        }
        for cp in checkpoints
    ]
    return StoryMemoryResponse(
        project_id=project_id,
        genre_mode=(bible_row or {}).get("genre_mode", "general"),
        narrative_bridge=(bible_row or {}).get("narrative_bridge", ""),
        outline=(bible_row or {}).get("outline", []),
        checkpoints=compact_cps,
    )


@router.post("/projects/{project_id}/story/generate")
async def generate_story(
    project_id: str,
    payload: StoryGenerateRequest,
    request: Request,
) -> StreamingResponse:
    repo = request.app.state.projects_repo
    health = request.app.state.health
    jobs = request.app.state.jobs
    llm = request.app.state.llm_provider
    cfg = request.app.state.settings

    project = await repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    health.check_preflight_resources()

    # Persist prompt, target_words & source immediately so user input is never lost.
    initial_update: dict[str, Any] = {
        "prompt_text": payload.prompt,
        "story_source": "ai",
        "status": "in_progress" if project["status"] == "draft" else project["status"],
    }
    if payload.target_words is not None:
        initial_update["target_words"] = payload.target_words
    await repo.update(project_id, initial_update)

    req_trace_id = trace_id_var.get("-")

    async def event_stream() -> AsyncIterator[str]:
        token = trace_id_var.set(req_trace_id)
        started_iso = datetime.now(timezone.utc).isoformat()
        started_perf = time.perf_counter()

        accumulated_parts: list[str] = []
        scene_start_offsets: dict[int, int] = {}
        current_word_count = 0
        used_model = payload.model or llm.default_model
        prompt_tokens = 0
        completion_tokens = 0
        extra_metadata: dict[str, Any] = {}

        try:
            async with jobs.heavy_job_semaphore:
                yield _sse(
                    {
                        "type": "status",
                        "stage": "generating",
                        "progress": 5.0,
                        "message_en": "Generating Vietnamese story...",
                        "message_vi": "Đang tạo truyện tiếng Việt...",
                        "trace_id": req_trace_id,
                    }
                )

                memory_repo = getattr(request.app.state, "story_memory_repo", None)
                memory_store = StoryMemoryStore(memory_repo, project_id) if memory_repo is not None else None

                gen_kwargs: dict[str, Any] = {
                    "length": payload.length,
                    "model": payload.model,
                    "max_words": cfg.max_story_words,
                }
                sig = inspect.signature(llm.generate_story_stream)
                accepts_kwargs = any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                )
                if "target_words" in sig.parameters or accepts_kwargs:
                    gen_kwargs["target_words"] = payload.target_words
                if "memory_store" in sig.parameters or accepts_kwargs:
                    gen_kwargs["memory_store"] = memory_store
                if "resume_from_scene" in sig.parameters or accepts_kwargs:
                    gen_kwargs["resume_from_scene"] = payload.resume_from_scene

                async for chunk in llm.generate_story_stream(
                    payload.prompt,
                    **gen_kwargs,
                ):
                    if await request.is_disconnected():
                        logger.info("Story generation cancelled by client disconnect (trace_id=%s)", req_trace_id)
                        return
                    if chunk.model:
                        used_model = chunk.model

                    if chunk.outline is not None:
                        outline_payload: dict[str, Any] = {"type": "outline", "beats": chunk.outline}
                        if chunk.narrative_bridge:
                            outline_payload["narrative_bridge"] = chunk.narrative_bridge
                        yield _sse(outline_payload)
                        continue

                    if chunk.scene_replace_index is not None and chunk.scene_replace_text is not None:
                        offset = scene_start_offsets.get(chunk.scene_replace_index, len("".join(accumulated_parts)))
                        prefix = "".join(accumulated_parts)[:offset].rstrip()
                        full_text = (
                            f"{prefix}\n\n{chunk.scene_replace_text}"
                            if prefix
                            else chunk.scene_replace_text
                        )
                        accumulated_parts = [full_text]
                        current_word_count = len(full_text.split())
                        yield _sse(
                            {
                                "type": "scene_replace",
                                "scene_index": chunk.scene_replace_index,
                                "text": chunk.scene_replace_text,
                                "full_text": full_text,
                                "word_count": current_word_count,
                            }
                        )
                        continue

                    if chunk.stage:
                        if chunk.stage == "writing_scene" and chunk.active_beat is not None and chunk.active_beat not in scene_start_offsets:
                            scene_start_offsets[chunk.active_beat] = len("".join(accumulated_parts))
                        status_payload: dict[str, Any] = {
                            "type": "status",
                            "stage": chunk.stage,
                            "progress": chunk.progress or 5.0,
                            "message_en": chunk.message_en or "Preparing model...",
                            "message_vi": chunk.message_vi or "Đang chuẩn bị mô hình...",
                            "trace_id": req_trace_id,
                        }
                        if chunk.active_beat is not None:
                            status_payload["active_beat"] = chunk.active_beat
                        yield _sse(status_payload)
                        continue

                    if chunk.text:
                        text_to_emit = chunk.text
                        tentative_text = "".join(accumulated_parts) + text_to_emit
                        tentative_words = tentative_text.split()
                        if cfg.max_story_words > 0 and len(tentative_words) > cfg.max_story_words:
                            capped_text = " ".join(tentative_words[: cfg.max_story_words])
                            prev_text = "".join(accumulated_parts)
                            text_to_emit = capped_text[len(prev_text) :] if capped_text.startswith(prev_text) else ""
                            accumulated_parts = [capped_text]
                            current_word_count = cfg.max_story_words
                            if text_to_emit:
                                yield _sse(
                                    {
                                        "type": "chunk",
                                        "text": text_to_emit,
                                        "word_count": current_word_count,
                                    }
                                )
                            break

                        accumulated_parts.append(text_to_emit)
                        current_word_count = len(tentative_words)
                        yield _sse(
                            {
                                "type": "chunk",
                                "text": text_to_emit,
                                "word_count": current_word_count,
                            }
                        )

                    if chunk.done:
                        prompt_tokens = chunk.prompt_tokens
                        completion_tokens = chunk.completion_tokens
                        if chunk.metadata:
                            extra_metadata.update(chunk.metadata)

                final_story = "".join(accumulated_parts).strip()
                ended_iso = datetime.now(timezone.utc).isoformat()
                duration_ms = int((time.perf_counter() - started_perf) * 1000)

                updated = await repo.update(
                    project_id,
                    {
                        "story_text": final_story,
                        "llm_model": used_model,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "status": "in_progress" if project["status"] == "draft" else project["status"],
                    },
                )

                await repo.record_step_metric(
                    project_id=project_id,
                    step_name="story",
                    started_at=started_iso,
                    ended_at=ended_iso,
                    duration_ms=duration_ms,
                    metadata={
                        "source": "ai",
                        "length": payload.length,
                        "model": used_model,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "word_count": updated["word_count"] if updated else current_word_count,
                        **extra_metadata,
                    },
                )

                yield _sse(
                    {
                        "type": "done",
                        "project": updated,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "duration_ms": duration_ms,
                        "trace_id": req_trace_id,
                    }
                )
        except asyncio.CancelledError:
            logger.info("Story generation stream cancelled (trace_id=%s)", req_trace_id)
            return
        except AppError as exc:
            logger.warning("Story generation AppError %s: %s", exc.error_code, exc.message_en)
            err_payload = build_error_payload(
                error_code=exc.error_code,
                message_en=exc.message_en,
                message_vi=exc.message_vi,
                suggestion_en=exc.suggestion_en,
                suggestion_vi=exc.suggestion_vi,
                trace_id=req_trace_id,
                details=exc.details,
            )
            yield _sse({"type": "error", "error": err_payload})
        except Exception as exc:
            logger.exception("Unhandled story generation error", exc_info=exc)
            err_payload = build_error_payload(
                error_code="STORY_GENERATION_FAILED",
                message_en="Story generation failed unexpectedly.",
                message_vi="Quá trình tạo truyện gặp lỗi ngoài ý muốn.",
                suggestion_en="Check looptalr.log with the Diagnostic ID or switch to Paste Story.",
                suggestion_vi="Kiểm tra tệp looptalr.log với Mã chẩn đoán hoặc chuyển sang Dán truyện.",
                trace_id=req_trace_id,
            )
            yield _sse({"type": "error", "error": err_payload})
        finally:
            trace_id_var.reset(token)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/projects/{project_id}/story/transcribe", response_model=StoryTranscribeResponse)
async def transcribe_story_audio(
    project_id: str,
    request: Request,
    audio: UploadFile = File(...),
    language: str = Form("vi"),
) -> StoryTranscribeResponse:
    repo = request.app.state.projects_repo
    storage = request.app.state.storage
    jobs = request.app.state.jobs
    stt = request.app.state.stt_provider

    project = await repo.get(project_id)
    if not project:
        raise _project_not_found(project_id)

    data = await audio.read()
    if not data:
        raise AppError(
            error_code="STT_EMPTY_AUDIO",
            status_code=400,
            message_en="Recorded audio is empty.",
            message_vi="Đoạn ghi âm bị rỗng.",
            suggestion_en="Hold or speak into the microphone for at least 1 second and try again.",
            suggestion_vi="Hãy nói vào micro ít nhất 1 giây rồi thử lại.",
        )
    if len(data) > MAX_STT_AUDIO_BYTES:
        raise AppError(
            error_code="STT_FILE_TOO_LARGE",
            status_code=413,
            message_en="Audio recording exceeds the 25 MB limit.",
            message_vi="Tệp ghi âm vượt quá giới hạn 25 MB.",
            suggestion_en="Record a shorter voice prompt.",
            suggestion_vi="Hãy ghi âm ý tưởng ngắn gọn hơn.",
        )

    suffix = Path(audio.filename or "recording.webm").suffix or ".webm"
    tmp_dir = storage.project_tmp_dir(project_id)
    tmp_path = tmp_dir / f"stt_{uuid4().hex[:8]}{suffix}"
    tmp_path.write_bytes(data)

    try:
        async with jobs.heavy_job_semaphore:
            result = await stt.transcribe(tmp_path, language=language)
        return StoryTranscribeResponse(
            text=result.text,
            language=result.language,
            duration_sec=result.duration_sec,
            model=result.model,
        )
    finally:
        tmp_path.unlink(missing_ok=True)
