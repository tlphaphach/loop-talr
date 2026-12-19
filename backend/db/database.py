from __future__ import annotations

from pathlib import Path

import aiosqlite

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    current_step INTEGER NOT NULL DEFAULT 1,
    story_source TEXT NOT NULL DEFAULT 'ai',
    prompt_text TEXT NOT NULL DEFAULT '',
    story_text TEXT NOT NULL DEFAULT '',
    word_count INTEGER NOT NULL DEFAULT 0,
    target_words INTEGER NOT NULL DEFAULT 2500,
    llm_model TEXT,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    tts_engine TEXT,
    tts_voice TEXT,
    tts_speed REAL NOT NULL DEFAULT 1.0,
    tts_options_json TEXT NOT NULL DEFAULT '{}',
    audio_path TEXT,
    audio_duration_sec REAL,
    intro_text TEXT NOT NULL DEFAULT '',
    intro_audio_path TEXT,
    intro_audio_duration_sec REAL,
    bgm_audio_path TEXT,
    bgm_audio_duration_sec REAL,
    thumbnail_path TEXT,
    output_thumbnail_path TEXT,
    video_template_json TEXT NOT NULL DEFAULT '{}',
    bg_video_path TEXT,
    export_preset TEXT NOT NULL DEFAULT 'keep_original',
    output_video_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS step_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    step_name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_preferences (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS story_bibles (
    project_id TEXT PRIMARY KEY,
    genre_mode TEXT NOT NULL DEFAULT 'general',
    world_rules_json TEXT NOT NULL DEFAULT '{}',
    bible_json TEXT NOT NULL DEFAULT '{}',
    narrative_bridge TEXT NOT NULL DEFAULT '',
    outline_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS story_scene_checkpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    scene_index INTEGER NOT NULL,
    beat_summary TEXT NOT NULL DEFAULT '',
    scene_text TEXT NOT NULL DEFAULT '',
    scene_summary TEXT NOT NULL DEFAULT '',
    entities_json TEXT NOT NULL DEFAULT '[]',
    world_state_json TEXT NOT NULL DEFAULT '{}',
    word_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, scene_index),
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS channels (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    story_profile_json TEXT NOT NULL DEFAULT '{}',
    voice_profile_json TEXT NOT NULL DEFAULT '{}',
    video_template_json TEXT NOT NULL DEFAULT '{}',
    export_preset TEXT NOT NULL DEFAULT 'youtube_16_9',
    gate_policy TEXT NOT NULL DEFAULT 'review_after_story',
    asset_rotation_mode TEXT NOT NULL DEFAULT 'round_robin',
    schedule_cron TEXT NOT NULL DEFAULT '',
    delivery_dir TEXT NOT NULL DEFAULT '',
    max_retries INTEGER NOT NULL DEFAULT 2,
    is_paused INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS channel_assets (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_path TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    use_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS intake_batches (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL,
    source_type TEXT NOT NULL,
    name TEXT NOT NULL,
    total_items INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS episodes (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL,
    batch_id TEXT,
    series_index INTEGER,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'backlog',
    current_stage TEXT NOT NULL DEFAULT 'intake',
    approval_gate TEXT,
    priority INTEGER NOT NULL DEFAULT 0,
    story_source TEXT NOT NULL DEFAULT 'ai',
    prompt_text TEXT NOT NULL DEFAULT '',
    story_text TEXT NOT NULL DEFAULT '',
    word_count INTEGER NOT NULL DEFAULT 0,
    target_words INTEGER NOT NULL DEFAULT 2500,
    llm_model TEXT,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    tts_engine TEXT,
    tts_voice TEXT,
    tts_speed REAL NOT NULL DEFAULT 1.0,
    tts_options_json TEXT NOT NULL DEFAULT '{}',
    audio_path TEXT,
    audio_duration_sec REAL,
    intro_text TEXT NOT NULL DEFAULT '',
    intro_audio_path TEXT,
    intro_audio_duration_sec REAL,
    bgm_audio_path TEXT,
    bgm_audio_duration_sec REAL,
    thumbnail_path TEXT,
    output_thumbnail_path TEXT,
    video_template_json TEXT NOT NULL DEFAULT '{}',
    bg_video_path TEXT,
    export_preset TEXT NOT NULL DEFAULT 'youtube_16_9',
    output_video_path TEXT,
    seo_metadata_json TEXT NOT NULL DEFAULT '{}',
    delivery_path TEXT,
    error_summary TEXT,
    last_trace_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS episode_stage_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL,
    trace_id TEXT NOT NULL DEFAULT '-',
    started_at TEXT NOT NULL,
    ended_at TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    metrics_json TEXT NOT NULL DEFAULT '{}',
    error_json TEXT,
    FOREIGN KEY (episode_id) REFERENCES episodes(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS pipeline_jobs (
    id TEXT PRIMARY KEY,
    episode_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    stage_name TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 2,
    scheduled_for TEXT,
    trace_id TEXT NOT NULL DEFAULT '-',
    error_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (episode_id) REFERENCES episodes(id) ON DELETE CASCADE,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_episodes_channel_status ON episodes(channel_id, status);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_sched ON pipeline_jobs(status, resource_type, priority, created_at);
CREATE INDEX IF NOT EXISTS idx_episode_stage_runs_ep ON episode_stage_runs(episode_id);
"""


class Database:
    """Async SQLite wrapper using WAL mode and foreign keys."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None
        self.fts5_available: bool = False

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn

    async def connect(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(str(self.db_path))
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._conn.executescript(SCHEMA_SQL)
        # Idempotent migrations for existing databases
        cursor = await self._conn.execute("PRAGMA table_info(projects)")
        cols = {row["name"] for row in await cursor.fetchall()}
        migrations = [
            ("target_words", "INTEGER NOT NULL DEFAULT 2500"),
            ("intro_text", "TEXT NOT NULL DEFAULT ''"),
            ("intro_audio_path", "TEXT"),
            ("intro_audio_duration_sec", "REAL"),
            ("bgm_audio_path", "TEXT"),
            ("bgm_audio_duration_sec", "REAL"),
            ("thumbnail_path", "TEXT"),
            ("output_thumbnail_path", "TEXT"),
            ("video_template_json", "TEXT NOT NULL DEFAULT '{}'"),
        ]
        for col_name, col_def in migrations:
            if col_name not in cols:
                await self._conn.execute(
                    f"ALTER TABLE projects ADD COLUMN {col_name} {col_def}"
                )
        try:
            await self._conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS story_scene_fts "
                "USING fts5(project_id UNINDEXED, scene_index UNINDEXED, scene_summary, entities_text)"
            )
            self.fts5_available = True
        except aiosqlite.OperationalError:
            self.fts5_available = False
        await self._conn.commit()
        await self.run_v2_migration()

    async def run_v2_migration(self, data_dir: Path | None = None) -> dict[str, int]:
        """Idempotently migrate v1.3.1 projects & brand presets into v2.0 channels & episodes."""
        import json
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        migrated_channels = 0
        migrated_assets = 0
        migrated_episodes = 0

        # 1. Ensure default channel exists
        cur = await self.conn.execute("SELECT id FROM channels WHERE id = 'ch_default'")
        if not await cur.fetchone():
            await self.conn.execute(
                """
                INSERT INTO channels (
                    id, name, slug, description, status,
                    story_profile_json, voice_profile_json, video_template_json,
                    export_preset, gate_policy, asset_rotation_mode,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, 'active', ?, ?, ?, 'youtube_16_9', 'review_after_story', 'round_robin', ?, ?)
                """,
                (
                    "ch_default",
                    "Personal Studio",
                    "personal-studio",
                    "Default studio channel migrated from LoopTalr v1.3.1",
                    json.dumps(
                        {
                            "genre_mode": "general",
                            "narrative_pov": "third_person",
                            "tone": "warm_storytelling",
                            "target_words": 2500,
                            "prompt_template": "",
                            "intro_template": "",
                        }
                    ),
                    json.dumps(
                        {
                            "tts_engine": "vieneu",
                            "tts_voice": "Bình (nam miền Bắc)",
                            "tts_speed": 1.0,
                            "tts_options": {},
                        },
                        ensure_ascii=False,
                    ),
                    json.dumps({"enabled": False}),
                    now,
                    now,
                ),
            )
            migrated_channels += 1

        # 2. Migrate saved Brand Presets from user_preferences ('channel_presets')
        cur = await self.conn.execute("SELECT value_json FROM user_preferences WHERE key = 'channel_presets'")
        pref_row = await cur.fetchone()
        if pref_row and pref_row["value_json"]:
            try:
                presets = json.loads(pref_row["value_json"])
            except json.JSONDecodeError:
                presets = []
            if isinstance(presets, list):
                for preset in presets:
                    pid = str(preset.get("id") or "").strip()
                    pname = str(preset.get("name") or "").strip()
                    if not pid or not pname:
                        continue
                    exists = await (await self.conn.execute("SELECT id FROM channels WHERE id = ?", (pid,))).fetchone()
                    if not exists:
                        slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in pname.lower()).strip("-") or pid
                        tpl = preset.get("template") or {}
                        await self.conn.execute(
                            """
                            INSERT INTO channels (
                                id, name, slug, description, status,
                                story_profile_json, voice_profile_json, video_template_json,
                                export_preset, gate_policy, asset_rotation_mode,
                                created_at, updated_at
                            )
                            VALUES (?, ?, ?, ?, 'active', '{}', '{}', ?, 'youtube_16_9', 'review_after_story', 'round_robin', ?, ?)
                            """,
                            (
                                pid,
                                pname,
                                slug,
                                "Migrated from Brand Preset",
                                json.dumps(tpl, ensure_ascii=False),
                                now,
                                now,
                            ),
                        )
                        migrated_channels += 1

                    if data_dir is not None:
                        preset_dir = data_dir / "channel_presets" / Path(pid).name
                        if preset_dir.exists() and preset_dir.is_dir():
                            for item in preset_dir.iterdir():
                                if not item.is_file():
                                    continue
                                asset_id = f"ca_{pid}_{item.name}"
                                a_exists = await (
                                    await self.conn.execute("SELECT id FROM channel_assets WHERE id = ?", (asset_id,))
                                ).fetchone()
                                if not a_exists:
                                    ext = item.suffix.lower()
                                    atype = "sticker_gif" if ext in {".gif", ".mp4", ".webm", ".mov"} else "sticker_image"
                                    await self.conn.execute(
                                        """
                                        INSERT INTO channel_assets (id, channel_id, asset_type, filename, file_path, metadata_json, created_at)
                                        VALUES (?, ?, ?, ?, ?, '{}', ?)
                                        """,
                                        (asset_id, pid, atype, item.name, str(item), now),
                                    )
                                    migrated_assets += 1

        # 3. Migrate legacy projects -> episodes (preserving exact id for story_bibles/checkpoints)
        cur = await self.conn.execute("SELECT * FROM projects")
        legacy_projects = await cur.fetchall()
        step_to_stage = {1: "story", 2: "narrator", 3: "render", 4: "render", 5: "done"}
        for proj in legacy_projects:
            pid = proj["id"]
            exists = await (await self.conn.execute("SELECT id FROM episodes WHERE id = ?", (pid,))).fetchone()
            if exists:
                continue
            p_status = proj["status"]
            if p_status == "completed":
                ep_status = "completed"
                ep_stage = "done"
            else:
                ep_status = "backlog"
                ep_stage = step_to_stage.get(int(proj["current_step"] or 1), "story")
            await self.conn.execute(
                """
                INSERT INTO episodes (
                    id, channel_id, title, status, current_stage,
                    story_source, prompt_text, story_text, word_count, target_words,
                    llm_model, prompt_tokens, completion_tokens,
                    tts_engine, tts_voice, tts_speed, tts_options_json,
                    audio_path, audio_duration_sec, intro_text, intro_audio_path, intro_audio_duration_sec,
                    bgm_audio_path, bgm_audio_duration_sec, thumbnail_path, output_thumbnail_path,
                    video_template_json, bg_video_path, export_preset, output_video_path,
                    created_at, updated_at
                )
                VALUES (?, 'ch_default', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    proj["title"],
                    ep_status,
                    ep_stage,
                    proj["story_source"],
                    proj["prompt_text"],
                    proj["story_text"],
                    proj["word_count"],
                    proj["target_words"] or 2500,
                    proj["llm_model"],
                    proj["prompt_tokens"],
                    proj["completion_tokens"],
                    proj["tts_engine"],
                    proj["tts_voice"],
                    proj["tts_speed"],
                    proj["tts_options_json"] or "{}",
                    proj["audio_path"],
                    proj["audio_duration_sec"],
                    proj["intro_text"] or "",
                    proj["intro_audio_path"],
                    proj["intro_audio_duration_sec"],
                    proj["bgm_audio_path"],
                    proj["bgm_audio_duration_sec"],
                    proj["thumbnail_path"],
                    proj["output_thumbnail_path"],
                    proj["video_template_json"] or "{}",
                    proj["bg_video_path"],
                    proj["export_preset"] or "keep_original",
                    proj["output_video_path"],
                    proj["created_at"],
                    proj["updated_at"],
                ),
            )
            migrated_episodes += 1

        await self.conn.commit()
        return {
            "channels": migrated_channels,
            "assets": migrated_assets,
            "episodes": migrated_episodes,
        }

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
