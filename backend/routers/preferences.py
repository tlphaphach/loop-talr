from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from backend.core.errors import AppError
from backend.schemas import PreferenceValue

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


@router.get("")
async def get_all_preferences(request: Request) -> dict[str, Any]:
    repo = request.app.state.prefs_repo
    return {"preferences": await repo.get_all()}


@router.get("/{key}")
async def get_preference(key: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.prefs_repo
    item = await repo.get(key)
    if not item:
        raise AppError(
            error_code="PREFERENCE_NOT_FOUND",
            status_code=404,
            message_en=f"Preference '{key}' is not set.",
            message_vi=f"Tùy chọn '{key}' chưa được thiết lập.",
            suggestion_en="Save the preference first using PUT.",
            suggestion_vi="Hãy lưu tùy chọn trước bằng yêu cầu PUT.",
        )
    return item


@router.put("/{key}")
async def set_preference(key: str, payload: PreferenceValue, request: Request) -> dict[str, Any]:
    repo = request.app.state.prefs_repo
    return await repo.set(key, payload.value)
