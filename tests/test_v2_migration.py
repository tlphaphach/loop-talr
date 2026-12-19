from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.db.database import Database


@pytest.mark.asyncio
async def test_v2_migration_preserves_projects_and_brand_presets(tmp_path: Path) -> None:
    db_path = tmp_path / "test_migrate.db"
    db = Database(db_path)
    await db.connect()

    # Seed a legacy project + brand preset
    await db.conn.execute(
        """
        INSERT INTO projects (
            id, title, status, current_step, story_source, prompt_text, story_text,
            word_count, target_words, created_at, updated_at
        )
        VALUES ('leg001', 'Legacy Story', 'completed', 5, 'ai', 'Prompt', 'Hello world story', 3, 2500, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')
        """
    )
    preset_dir = tmp_path / "channel_presets" / "bp_test1"
    preset_dir.mkdir(parents=True, exist_ok=True)
    (preset_dir / "logo.png").write_bytes(b"pngdata")
    await db.conn.execute(
        """
        INSERT INTO user_preferences (key, value_json, updated_at)
        VALUES ('channel_presets', ?, '2026-12-01T00:00:00Z')
        """,
        (json.dumps([{"id": "bp_test1", "name": "Midnight Tales", "template": {"enabled": True}}]),),
    )
    await db.conn.commit()

    # Run migration
    res1 = await db.run_v2_migration(tmp_path)
    assert res1["episodes"] == 1
    assert res1["channels"] == 1
    assert res1["assets"] == 1

    # Verify idempotency
    res2 = await db.run_v2_migration(tmp_path)
    assert res2 == {"channels": 0, "assets": 0, "episodes": 0}

    cur = await db.conn.execute("SELECT * FROM episodes WHERE id = 'leg001'")
    ep = await cur.fetchone()
    assert ep is not None
    assert ep["title"] == "Legacy Story"
    assert ep["status"] == "completed"
    assert ep["current_stage"] == "done"

    cur = await db.conn.execute("SELECT * FROM channels WHERE id = 'bp_test1'")
    ch = await cur.fetchone()
    assert ch is not None
    assert ch["name"] == "Midnight Tales"

    await db.close()
