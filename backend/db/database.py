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

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
