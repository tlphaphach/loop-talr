from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from backend.core.errors import AppError
from backend.db.database import Database


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_project(row: Any) -> dict[str, Any]:
    data = dict(row)
    raw_opts = data.pop("tts_options_json", "{}")
    try:
        data["tts_options"] = json.loads(raw_opts) if raw_opts else {}
    except json.JSONDecodeError:
        data["tts_options"] = {}
    return data


class ProjectRepository:
    def __init__(self, db: Database, max_story_words: int = 5000) -> None:
        self.db = db
        self.max_story_words = max_story_words

    async def create(self, title: str | None = None, story_source: str = "ai") -> dict[str, Any]:
        project_id = uuid4().hex[:12]
        now = _utcnow_iso()
        clean_title = (title or "").strip() or "Untitled Story"
        await self.db.conn.execute(
            """
            INSERT INTO projects (id, title, status, current_step, story_source, created_at, updated_at)
            VALUES (?, ?, 'draft', 1, ?, ?, ?)
            """,
            (project_id, clean_title, story_source, now, now),
        )
        await self.db.conn.commit()
        created = await self.get(project_id)
        assert created is not None
        return created

    async def get(self, project_id: str) -> dict[str, Any] | None:
        cursor = await self.db.conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,))
        row = await cursor.fetchone()
        return _row_to_project(row) if row else None

    async def list_all(self) -> list[dict[str, Any]]:
        cursor = await self.db.conn.execute("SELECT * FROM projects ORDER BY updated_at DESC")
        rows = await cursor.fetchall()
        return [_row_to_project(r) for r in rows]

    async def update(self, project_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        existing = await self.get(project_id)
        if not existing:
            return None

        updates: dict[str, Any] = {}
        allowed = {
            "title",
            "status",
            "current_step",
            "story_source",
            "prompt_text",
            "story_text",
            "llm_model",
            "prompt_tokens",
            "completion_tokens",
            "tts_engine",
            "tts_voice",
            "tts_speed",
            "audio_path",
            "audio_duration_sec",
            "bg_video_path",
            "export_preset",
            "output_video_path",
        }
        for key, value in fields.items():
            if key == "tts_options":
                updates["tts_options_json"] = json.dumps(value or {}, ensure_ascii=False)
            elif key in allowed:
                updates[key] = value

        if "title" in updates and isinstance(updates["title"], str):
            updates["title"] = updates["title"].strip() or existing["title"]

        if "story_text" in updates:
            story_text = updates["story_text"] or ""
            word_count = len(story_text.split())
            if word_count > self.max_story_words:
                raise AppError(
                    error_code="STORY_WORD_LIMIT_EXCEEDED",
                    status_code=422,
                    message_en=f"Story exceeds the {self.max_story_words:,}-word limit ({word_count:,} words).",
                    message_vi=f"Truyện vượt quá giới hạn {self.max_story_words:,} từ ({word_count:,} từ).",
                    suggestion_en=f"Shorten the story to {self.max_story_words:,} words or fewer.",
                    suggestion_vi=f"Hãy rút gọn truyện xuống còn tối đa {self.max_story_words:,} từ.",
                    details={"word_count": word_count, "max_words": self.max_story_words},
                )
            updates["word_count"] = word_count

        if not updates:
            return existing

        updates["updated_at"] = _utcnow_iso()
        set_clause = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [project_id]
        await self.db.conn.execute(f"UPDATE projects SET {set_clause} WHERE id = ?", params)
        await self.db.conn.commit()
        return await self.get(project_id)

    async def delete(self, project_id: str) -> bool:
        cursor = await self.db.conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        await self.db.conn.commit()
        return cursor.rowcount > 0

    async def record_step_metric(
        self,
        project_id: str,
        step_name: str,
        started_at: str,
        ended_at: str,
        duration_ms: int,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self.db.conn.execute(
            """
            INSERT INTO step_metrics (project_id, step_name, started_at, ended_at, duration_ms, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (project_id, step_name, started_at, ended_at, duration_ms, json.dumps(metadata or {}, ensure_ascii=False)),
        )
        await self.db.conn.commit()

    async def get_step_metrics(self, project_id: str) -> list[dict[str, Any]]:
        cursor = await self.db.conn.execute(
            "SELECT * FROM step_metrics WHERE project_id = ? ORDER BY id ASC",
            (project_id,),
        )
        rows = await cursor.fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            raw_meta = item.pop("metadata_json", "{}")
            try:
                item["metadata"] = json.loads(raw_meta) if raw_meta else {}
            except json.JSONDecodeError:
                item["metadata"] = {}
            result.append(item)
        return result


class PreferencesRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def get(self, key: str) -> dict[str, Any] | None:
        cursor = await self.db.conn.execute("SELECT key, value_json, updated_at FROM user_preferences WHERE key = ?", (key,))
        row = await cursor.fetchone()
        if not row:
            return None
        return {
            "key": row["key"],
            "value": json.loads(row["value_json"]),
            "updated_at": row["updated_at"],
        }

    async def get_all(self) -> dict[str, Any]:
        cursor = await self.db.conn.execute("SELECT key, value_json FROM user_preferences")
        rows = await cursor.fetchall()
        return {row["key"]: json.loads(row["value_json"]) for row in rows}

    async def set(self, key: str, value: Any) -> dict[str, Any]:
        now = _utcnow_iso()
        value_json = json.dumps(value, ensure_ascii=False)
        await self.db.conn.execute(
            """
            INSERT INTO user_preferences (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
            """,
            (key, value_json, now),
        )
        await self.db.conn.commit()
        return {"key": key, "value": value, "updated_at": now}
