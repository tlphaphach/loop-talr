from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile

from backend.core.errors import AppError
from backend.schemas import BatchImportItem, BatchImportRequest, SeriesPlanRequest, SeriesPlanResponse

router = APIRouter(prefix="/api/intake", tags=["intake"])


async def _create_batch_episodes(
    *,
    request: Request,
    channel: dict[str, Any],
    source_type: str,
    batch_name: str,
    items: list[BatchImportItem],
    auto_enqueue: bool,
) -> dict[str, Any]:
    episodes_repo = request.app.state.episodes_repo
    scheduler = request.app.state.scheduler

    batch = await episodes_repo.create_batch(
        channel_id=channel["id"],
        source_type=source_type,
        name=batch_name,
        total_items=len(items),
    )
    created: list[dict[str, Any]] = []
    for idx, item in enumerate(items, start=1):
        source = item.story_source or ("paste" if item.story_text.strip() else "ai")
        ep = await episodes_repo.create(
            channel_id=channel["id"],
            title=item.title,
            prompt_text=item.prompt,
            story_text=item.story_text,
            story_source=source,
            target_words=item.target_words,
            intro_text=item.intro_text,
            priority=item.priority,
            batch_id=batch["id"],
            series_index=idx if source_type == "series_planner" else None,
            channel_defaults=channel,
        )
        if auto_enqueue:
            stage = "narrator" if (ep["story_source"] == "paste" and ep["word_count"] > 0) else "story"
            await scheduler.enqueue_episode_stage(ep["id"], stage, priority=ep["priority"])
            ep = await episodes_repo.get(ep["id"]) or ep
        created.append(ep)

    return {"batch": batch, "episodes": created}


@router.get("/batches")
async def list_batches(request: Request, channel_id: str | None = None) -> dict[str, Any]:
    repo = request.app.state.episodes_repo
    return {"batches": await repo.list_batches(channel_id=channel_id)}


@router.post("/json", status_code=201)
async def import_json_batch(payload: BatchImportRequest, request: Request) -> dict[str, Any]:
    channels_repo = request.app.state.channels_repo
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
    return await _create_batch_episodes(
        request=request,
        channel=ch,
        source_type="json",
        batch_name=payload.batch_name,
        items=payload.items,
        auto_enqueue=payload.auto_enqueue,
    )


@router.post("/csv", status_code=201)
async def import_csv_batch(
    request: Request,
    channel_id: str = Form(...),
    batch_name: str = Form("CSV Batch"),
    auto_enqueue: bool = Form(False),
    csv_text: str | None = Form(None),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    channels_repo = request.app.state.channels_repo
    ch = await channels_repo.get(channel_id)
    if not ch:
        raise AppError(
            error_code="CHANNEL_NOT_FOUND",
            status_code=404,
            message_en=f"Channel '{channel_id}' was not found.",
            message_vi=f"Không tìm thấy kênh '{channel_id}'.",
            suggestion_en="Select an existing channel.",
            suggestion_vi="Hãy chọn một kênh đang có.",
        )

    raw_text = (csv_text or "").strip()
    if not raw_text and file is not None:
        raw_bytes = await file.read()
        raw_text = raw_bytes.decode("utf-8-sig", errors="replace").strip()

    if not raw_text:
        raise AppError(
            error_code="CSV_EMPTY",
            status_code=400,
            message_en="CSV content is empty.",
            message_vi="Nội dung CSV đang trống.",
            suggestion_en="Upload a CSV file or paste CSV rows with a title column.",
            suggestion_vi="Hãy tải lên tệp CSV hoặc dán các dòng CSV có cột title.",
        )

    reader = csv.DictReader(io.StringIO(raw_text))
    items: list[BatchImportItem] = []
    for row in reader:
        norm = {str(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        title = norm.get("title") or norm.get("tieu_de") or norm.get("name") or ""
        if not title:
            continue
        prompt = norm.get("prompt") or norm.get("prompt_text") or norm.get("idea") or ""
        story_text = norm.get("story_text") or norm.get("script") or ""
        intro_text = norm.get("intro_text") or ""
        tw_raw = norm.get("target_words") or ""
        target_words = int(tw_raw) if tw_raw.isdigit() and 300 <= int(tw_raw) <= 100000 else None
        prio_raw = norm.get("priority") or "0"
        try:
            priority = max(-100, min(100, int(prio_raw)))
        except ValueError:
            priority = 0

        items.append(
            BatchImportItem(
                title=title[:200],
                prompt=prompt,
                story_text=story_text,
                story_source="paste" if story_text else "ai",
                target_words=target_words,
                intro_text=intro_text,
                priority=priority,
            )
        )

    if not items:
        raise AppError(
            error_code="CSV_NO_VALID_ROWS",
            status_code=400,
            message_en="No valid rows found in CSV (requires a 'title' column).",
            message_vi="Không tìm thấy dòng hợp lệ trong CSV (cần có cột 'title').",
            suggestion_en="Include header columns: title,prompt,target_words,intro_text,priority",
            suggestion_vi="Hãy dùng tiêu đề cột: title,prompt,target_words,intro_text,priority",
        )

    return await _create_batch_episodes(
        request=request,
        channel=ch,
        source_type="csv",
        batch_name=batch_name,
        items=items,
        auto_enqueue=auto_enqueue,
    )


def _fallback_series_items(premise: str, num_episodes: int, target_words: int | None) -> list[BatchImportItem]:
    items: list[BatchImportItem] = []
    short_premise = premise.strip()[:80]
    for i in range(1, num_episodes + 1):
        items.append(
            BatchImportItem(
                title=f"Tập {i}: {short_premise}"[:200],
                prompt=(
                    f"Phần {i}/{num_episodes} của loạt truyện: {premise.strip()}\n"
                    f"Hãy phát triển mạch truyện tiếp nối tự nhiên, giữ đúng nhân vật và bối cảnh."
                ),
                target_words=target_words,
                priority=num_episodes - i,
            )
        )
    return items


@router.post("/series-plan", response_model=SeriesPlanResponse, status_code=201)
async def plan_ai_series(payload: SeriesPlanRequest, request: Request) -> SeriesPlanResponse:
    channels_repo = request.app.state.channels_repo
    llm_provider = request.app.state.llm_provider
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

    used_llm = False
    items: list[BatchImportItem] = []

    planner_prompt = (
        f"Bạn là biên kịch chuyên nghiệp. Hãy lập dàn ý cho một loạt truyện gồm đúng {payload.num_episodes} tập "
        f"dựa trên ý tưởng sau:\n{payload.premise}\n\n"
        "Trả về DUY NHẤT một mảng JSON hợp lệ (không giải thích thêm) gồm các phần tử có dạng:\n"
        '[{"title": "Tập 1: ...", "prompt": "Tóm tắt chi tiết bối cảnh, xung đột và diễn biến tập 1..."}]'
    )
    managed_status = llm_provider.get_managed_status() if hasattr(llm_provider, "get_managed_status") else {}
    managed_ready = bool(managed_status.get("runtime_ready") and managed_status.get("model_ready"))
    ollama_ready = await llm_provider._is_ollama_running() if hasattr(llm_provider, "_is_ollama_running") else False

    if managed_ready or ollama_ready:
        try:
            raw_parts: list[str] = []
            async for chunk in llm_provider.generate_story_stream(
                planner_prompt,
                length="short",
                target_words=400,
                max_words=1200,
            ):
                if chunk.text:
                    raw_parts.append(chunk.text)
            raw_out = "".join(raw_parts).strip()
            match = re.search(r"\[.*\]", raw_out, re.DOTALL)
            if match:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, list) and parsed:
                    for idx, entry in enumerate(parsed[: payload.num_episodes], start=1):
                        if isinstance(entry, dict) and entry.get("title"):
                            items.append(
                                BatchImportItem(
                                    title=str(entry["title"])[:200],
                                    prompt=str(entry.get("prompt") or payload.premise),
                                    target_words=payload.target_words,
                                    priority=payload.num_episodes - idx,
                                )
                            )
                    if items:
                        used_llm = True
        except Exception:
            items = []

    if not items:
        items = _fallback_series_items(payload.premise, payload.num_episodes, payload.target_words)

    res = await _create_batch_episodes(
        request=request,
        channel=ch,
        source_type="series_planner",
        batch_name=f"Series: {payload.premise[:60]}",
        items=items,
        auto_enqueue=payload.auto_enqueue,
    )
    return SeriesPlanResponse(
        batch_id=res["batch"]["id"],
        channel_id=ch["id"],
        episodes=res["episodes"],
        used_llm=used_llm,
    )
