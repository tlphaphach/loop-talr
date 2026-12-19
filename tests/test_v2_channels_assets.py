from __future__ import annotations

import httpx
import pytest


@pytest.mark.asyncio
async def test_channel_crud_clone_pause_and_asset_library(client: httpx.AsyncClient) -> None:
    # Default channel exists
    res = await client.get("/api/channels")
    assert res.status_code == 200
    channels = res.json()["channels"]
    assert any(c["id"] == "ch_default" for c in channels)

    # Create channel
    create_res = await client.post(
        "/api/channels",
        json={
            "name": "Kể Chuyện Đêm",
            "description": "16:9 bedtime stories",
            "export_preset": "youtube_16_9",
            "gate_policy": "full_auto",
        },
    )
    assert create_res.status_code == 201
    ch = create_res.json()
    ch_id = ch["id"]
    assert ch["name"] == "Kể Chuyện Đêm"

    # Pause & Resume
    assert (await client.post(f"/api/channels/{ch_id}/pause")).json()["is_paused"] is True
    assert (await client.post(f"/api/channels/{ch_id}/resume")).json()["is_paused"] is False

    # Upload asset
    up_res = await client.post(
        f"/api/channels/{ch_id}/assets",
        data={"asset_type": "bgm"},
        files={"file": ("ambient.mp3", b"ID3fakeaudio", "audio/mpeg")},
    )
    assert up_res.status_code == 201
    asset_id = up_res.json()["id"]

    # List & download asset
    list_res = await client.get(f"/api/channels/{ch_id}/assets?asset_type=bgm")
    assert list_res.status_code == 200
    assert len(list_res.json()["assets"]) == 1
    assert (await client.get(f"/api/channels/{ch_id}/assets/{asset_id}/file")).status_code == 200

    # Clone channel
    clone_res = await client.post(f"/api/channels/{ch_id}/clone?name=Kenh%202")
    assert clone_res.status_code == 201
    clone_id = clone_res.json()["id"]
    assert clone_id != ch_id

    # Delete asset & channels
    assert (await client.delete(f"/api/channels/{ch_id}/assets/{asset_id}")).status_code == 200
    assert (await client.delete(f"/api/channels/{ch_id}")).status_code == 200
    assert (await client.delete(f"/api/channels/{clone_id}")).status_code == 200
    # Default channel cannot be deleted
    assert (await client.delete("/api/channels/ch_default")).status_code == 400
