from __future__ import annotations

from pathlib import Path

import pytest

from backend.db.database import Database
from backend.db.factory_repos import ChannelRepository, EpisodeRepository, QueueRepository


@pytest.mark.asyncio
async def test_queue_stage_batching_and_boot_recovery(tmp_path: Path) -> None:
    db = Database(tmp_path / "queue.db")
    await db.connect()

    ch_repo = ChannelRepository(db)
    ep_repo = EpisodeRepository(db)
    q_repo = QueueRepository(db)

    ch = await ch_repo.create({"name": "Batch Channel"})
    ep1 = await ep_repo.create(ch["id"], "Ep 1", prompt_text="P1")
    ep2 = await ep_repo.create(ch["id"], "Ep 2", prompt_text="P2")
    ep3 = await ep_repo.create(ch["id"], "Ep 3", prompt_text="P3")

    j1 = await q_repo.enqueue(episode_id=ep1["id"], channel_id=ch["id"], stage_name="narrator", priority=0)
    j2 = await q_repo.enqueue(episode_id=ep2["id"], channel_id=ch["id"], stage_name="story", priority=0)
    j3 = await q_repo.enqueue(episode_id=ep3["id"], channel_id=ch["id"], stage_name="narrator", priority=0)

    # When current_resource is 'tts', scheduler prefers j1 & j3 (tts) before j2 (llm)
    picked1 = await q_repo.pick_next_job(current_resource="tts")
    assert picked1 is not None
    assert picked1["id"] == j1["id"]

    await q_repo.mark_running(j1["id"], "tr1")
    picked2 = await q_repo.pick_next_job(current_resource="tts")
    assert picked2 is not None
    assert picked2["id"] == j3["id"]

    # Simulate crash recovery: running -> interrupted -> requeued
    recovered = await q_repo.recover_interrupted_on_boot()
    assert recovered == 1
    requeued = await q_repo.requeue_all_interrupted()
    assert requeued == 1

    await db.close()
