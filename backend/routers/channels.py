from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse

from backend.core.errors import AppError
from backend.schemas import ChannelAssetResponse, ChannelCreate, ChannelResponse, ChannelUpdate

router = APIRouter(prefix="/api/channels", tags=["channels"])

ALLOWED_ASSET_TYPES = {"bg_video", "bgm", "thumbnail_template", "sticker_image", "sticker_gif"}


def _channel_not_found(channel_id: str) -> AppError:
    return AppError(
        error_code="CHANNEL_NOT_FOUND",
        status_code=404,
        message_en=f"Channel '{channel_id}' was not found.",
        message_vi=f"Không tìm thấy kênh '{channel_id}'.",
        suggestion_en="Refresh the channel list or create a new channel.",
        suggestion_vi="Hãy tải lại danh sách kênh hoặc tạo kênh mới.",
    )


@router.get("", response_model=dict[str, list[ChannelResponse]])
async def list_channels(request: Request, include_archived: bool = False) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    return {"channels": await repo.list_all(include_archived=include_archived)}


@router.post("", response_model=ChannelResponse, status_code=201)
async def create_channel(payload: ChannelCreate, request: Request) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    return await repo.create(payload.model_dump())


@router.get("/{channel_id}", response_model=ChannelResponse)
async def get_channel(channel_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    ch = await repo.get(channel_id)
    if not ch:
        raise _channel_not_found(channel_id)
    return ch


@router.patch("/{channel_id}", response_model=ChannelResponse)
async def update_channel(channel_id: str, payload: ChannelUpdate, request: Request) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    updated = await repo.update(channel_id, payload.model_dump(exclude_unset=True))
    if not updated:
        raise _channel_not_found(channel_id)
    return updated


@router.delete("/{channel_id}")
async def delete_channel(channel_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    deleted = await repo.delete(channel_id)
    if not deleted:
        raise _channel_not_found(channel_id)
    return {"deleted": True, "channel_id": channel_id}


@router.post("/{channel_id}/clone", response_model=ChannelResponse, status_code=201)
async def clone_channel(channel_id: str, request: Request, name: str | None = None) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    cloned = await repo.clone(channel_id, new_name=name)
    if not cloned:
        raise _channel_not_found(channel_id)
    return cloned


@router.post("/{channel_id}/pause", response_model=ChannelResponse)
async def pause_channel(channel_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    updated = await repo.update(channel_id, {"is_paused": True})
    if not updated:
        raise _channel_not_found(channel_id)
    return updated


@router.post("/{channel_id}/resume", response_model=ChannelResponse)
async def resume_channel(channel_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    updated = await repo.update(channel_id, {"is_paused": False})
    if not updated:
        raise _channel_not_found(channel_id)
    return updated


# --- Channel Asset Library ---

@router.get("/{channel_id}/assets", response_model=dict[str, list[ChannelAssetResponse]])
async def list_channel_assets(
    channel_id: str,
    request: Request,
    asset_type: str | None = None,
) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    if not await repo.get(channel_id):
        raise _channel_not_found(channel_id)
    return {"assets": await repo.list_assets(channel_id, asset_type=asset_type)}


@router.post("/{channel_id}/assets", response_model=ChannelAssetResponse, status_code=201)
async def upload_channel_asset(
    channel_id: str,
    request: Request,
    asset_type: str = Form(...),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    storage = request.app.state.storage
    if not await repo.get(channel_id):
        raise _channel_not_found(channel_id)
    if asset_type not in ALLOWED_ASSET_TYPES:
        raise AppError(
            error_code="INVALID_ASSET_TYPE",
            status_code=400,
            message_en=f"Unsupported asset_type '{asset_type}'.",
            message_vi=f"Loại tài nguyên '{asset_type}' không hợp lệ.",
            suggestion_en="Use bg_video, bgm, thumbnail_template, sticker_image, or sticker_gif.",
            suggestion_vi="Chọn bg_video, bgm, thumbnail_template, sticker_image hoặc sticker_gif.",
        )

    raw_name = Path(file.filename or "asset.bin").name
    ext = Path(raw_name).suffix.lower() or ".bin"
    stored_name = f"{asset_type}_{uuid4().hex[:8]}{ext}"
    assets_dir = storage.channel_assets_dir(channel_id)
    target = assets_dir / stored_name
    data = await file.read()
    target.write_bytes(data)

    return await repo.add_asset(
        channel_id=channel_id,
        asset_type=asset_type,
        filename=raw_name,
        file_path=str(target),
        metadata={"size_bytes": len(data)},
    )


@router.get("/{channel_id}/assets/{asset_id}/file")
async def get_channel_asset_file(channel_id: str, asset_id: str, request: Request) -> FileResponse:
    repo = request.app.state.channels_repo
    asset = await repo.get_asset(channel_id, asset_id)
    if not asset:
        raise AppError(
            error_code="ASSET_NOT_FOUND",
            status_code=404,
            message_en="Channel asset was not found.",
            message_vi="Không tìm thấy tài nguyên của kênh.",
            suggestion_en="Refresh the channel asset library.",
            suggestion_vi="Hãy tải lại thư viện tài nguyên của kênh.",
        )
    path = Path(asset["file_path"])
    if not path.exists() or not path.is_file():
        raise AppError(
            error_code="ASSET_FILE_MISSING",
            status_code=404,
            message_en="Asset file is missing on disk.",
            message_vi="Tệp tài nguyên không còn trên ổ đĩa.",
            suggestion_en="Re-upload the asset to this channel.",
            suggestion_vi="Hãy tải lại tài nguyên cho kênh này.",
        )
    return FileResponse(path, filename=asset["filename"])


@router.delete("/{channel_id}/assets/{asset_id}")
async def delete_channel_asset(channel_id: str, asset_id: str, request: Request) -> dict[str, Any]:
    repo = request.app.state.channels_repo
    deleted = await repo.delete_asset(channel_id, asset_id)
    if not deleted:
        raise AppError(
            error_code="ASSET_NOT_FOUND",
            status_code=404,
            message_en="Channel asset was not found.",
            message_vi="Không tìm thấy tài nguyên của kênh.",
            suggestion_en="Refresh the channel asset library.",
            suggestion_vi="Hãy tải lại thư viện tài nguyên của kênh.",
        )
    path = Path(deleted["file_path"])
    if path.exists() and path.is_file():
        try:
            path.unlink()
        except OSError:
            pass
    return {"deleted": True, "asset_id": asset_id}
