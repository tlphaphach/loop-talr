from __future__ import annotations

import httpx
import pytest


@pytest.mark.asyncio
async def test_csv_intake_series_planner_and_analytics(client: httpx.AsyncClient) -> None:
    csv_text = (
        "title,prompt,target_words,priority\n"
        "Tập A,Ý tưởng truyện A,1200,5\n"
        "Tập B,Ý tưởng truyện B,1500,2\n"
    )
    csv_res = await client.post(
        "/api/intake/csv",
        data={
            "channel_id": "ch_default",
            "batch_name": "Test CSV Batch",
            "csv_text": csv_text,
            "auto_enqueue": "false",
        },
    )
    assert csv_res.status_code == 201
    assert len(csv_res.json()["episodes"]) == 2

    ser_res = await client.post(
        "/api/intake/series-plan",
        json={
            "channel_id": "ch_default",
            "premise": "Hành trình tìm kiếm cổ vật trong rừng sâu Tây Nguyên",
            "num_episodes": 3,
            "target_words": 1500,
            "auto_enqueue": False,
        },
    )
    assert ser_res.status_code == 201
    assert len(ser_res.json()["episodes"]) == 3

    ana_res = await client.get("/api/analytics/summary")
    assert ana_res.status_code == 200
    body = ana_res.json()
    assert body["total_episodes"] >= 5
    assert body["total_channels"] >= 1
    assert "dlq_jobs" in body
