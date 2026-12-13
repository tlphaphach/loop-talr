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
    raw_tpl = data.pop("video_template_json", "{}")
    try:
        data["video_template"] = json.loads(raw_tpl) if raw_tpl else {}
    except json.JSONDecodeError:
        data["video_template"] = {}
    if data.get("intro_text") is None:
        data["intro_text"] = ""
    if not data.get("target_words"):
        data["target_words"] = 2500
    return data


class ProjectRepository:
    def __init__(self, db: Database, max_story_words: int = 0) -> None:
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
            "target_words",
            "llm_model",
            "prompt_tokens",
            "completion_tokens",
            "tts_engine",
            "tts_voice",
            "tts_speed",
            "audio_path",
            "audio_duration_sec",
            "intro_text",
            "intro_audio_path",
            "intro_audio_duration_sec",
            "bgm_audio_path",
            "bgm_audio_duration_sec",
            "thumbnail_path",
            "output_thumbnail_path",
            "bg_video_path",
            "export_preset",
            "output_video_path",
        }
        for key, value in fields.items():
            if key == "tts_options":
                updates["tts_options_json"] = json.dumps(value or {}, ensure_ascii=False)
            elif key == "video_template":
                if hasattr(value, "model_dump"):
                    updates["video_template_json"] = json.dumps(value.model_dump(), ensure_ascii=False)
                else:
                    updates["video_template_json"] = json.dumps(value or {}, ensure_ascii=False)
            elif key in allowed:
                updates[key] = value

        if "intro_text" in updates:
            intro_text = (updates["intro_text"] or "").strip()
            intro_words = len(intro_text.split()) if intro_text else 0
            if intro_words > 100:
                raise AppError(
                    error_code="INTRO_TEXT_TOO_LONG",
                    status_code=422,
                    message_en=f"Intro text exceeds the 100-word limit ({intro_words} words).",
                    message_vi=f"Lời mở đầu vượt quá giới hạn 100 từ ({intro_words} từ).",
                    suggestion_en="Shorten the intro text to 100 words or fewer.",
                    suggestion_vi="Hãy rút gọn lời mở đầu xuống còn tối đa 100 từ.",
                    details={"word_count": intro_words, "max_words": 100},
                )
            updates["intro_text"] = intro_text

        if "title" in updates and isinstance(updates["title"], str):
            updates["title"] = updates["title"].strip() or existing["title"]

        if "story_text" in updates:
            story_text = updates["story_text"] or ""
            word_count = len(story_text.split())
            if self.max_story_words > 0 and word_count > self.max_story_words:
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
        if getattr(self.db, "fts5_available", False):
            await self.db.conn.execute("DELETE FROM story_scene_fts WHERE project_id = ?", (project_id,))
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


def _safe_json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


class StoryMemoryRepository:
    """Versioned SQLite persistence for Story Bibles, WorldState checkpoints, and entity recall."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def save_bible(
        self,
        project_id: str,
        *,
        genre_mode: str,
        world_rules: dict[str, Any],
        bible: dict[str, Any],
        narrative_bridge: str,
        outline: list[dict[str, Any]],
    ) -> None:
        now = _utcnow_iso()
        await self.db.conn.execute(
            """
            INSERT INTO story_bibles (
                project_id, genre_mode, world_rules_json, bible_json, narrative_bridge, outline_json, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id) DO UPDATE SET
                genre_mode = excluded.genre_mode,
                world_rules_json = excluded.world_rules_json,
                bible_json = excluded.bible_json,
                narrative_bridge = excluded.narrative_bridge,
                outline_json = excluded.outline_json,
                updated_at = excluded.updated_at
            """,
            (
                project_id,
                genre_mode,
                json.dumps(world_rules, ensure_ascii=False),
                json.dumps(bible, ensure_ascii=False),
                narrative_bridge,
                json.dumps(outline, ensure_ascii=False),
                now,
            ),
        )
        await self.db.conn.commit()

    async def get_bible(self, project_id: str) -> dict[str, Any] | None:
        cursor = await self.db.conn.execute(
            "SELECT * FROM story_bibles WHERE project_id = ?",
            (project_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return {
            "project_id": row["project_id"],
            "genre_mode": row["genre_mode"],
            "world_rules": _safe_json_loads(row["world_rules_json"], {}),
            "bible": _safe_json_loads(row["bible_json"], {}),
            "narrative_bridge": row["narrative_bridge"] or "",
            "outline": _safe_json_loads(row["outline_json"], []),
            "updated_at": row["updated_at"],
        }

    async def save_checkpoint(
        self,
        project_id: str,
        *,
        scene_index: int,
        beat_summary: str,
        scene_text: str,
        scene_summary: str,
        entities: list[str],
        world_state: dict[str, Any],
        word_count: int,
    ) -> None:
        now = _utcnow_iso()
        entities_json = json.dumps(entities, ensure_ascii=False)
        world_state_json = json.dumps(world_state, ensure_ascii=False)
        await self.db.conn.execute(
            """
            INSERT INTO story_scene_checkpoints (
                project_id, scene_index, beat_summary, scene_text, scene_summary,
                entities_json, world_state_json, word_count, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id, scene_index) DO UPDATE SET
                beat_summary = excluded.beat_summary,
                scene_text = excluded.scene_text,
                scene_summary = excluded.scene_summary,
                entities_json = excluded.entities_json,
                world_state_json = excluded.world_state_json,
                word_count = excluded.word_count,
                created_at = excluded.created_at
            """,
            (
                project_id,
                scene_index,
                beat_summary,
                scene_text,
                scene_summary,
                entities_json,
                world_state_json,
                word_count,
                now,
            ),
        )
        if getattr(self.db, "fts5_available", False):
            await self.db.conn.execute(
                "DELETE FROM story_scene_fts WHERE project_id = ? AND scene_index = ?",
                (project_id, scene_index),
            )
            await self.db.conn.execute(
                "INSERT INTO story_scene_fts (project_id, scene_index, scene_summary, entities_text) VALUES (?, ?, ?, ?)",
                (project_id, scene_index, scene_summary, " ".join(entities)),
            )
        await self.db.conn.commit()

    async def list_checkpoints(self, project_id: str) -> list[dict[str, Any]]:
        cursor = await self.db.conn.execute(
            "SELECT * FROM story_scene_checkpoints WHERE project_id = ? ORDER BY scene_index ASC",
            (project_id,),
        )
        rows = await cursor.fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            result.append(
                {
                    "scene_index": int(row["scene_index"]),
                    "beat_summary": row["beat_summary"],
                    "scene_text": row["scene_text"],
                    "scene_summary": row["scene_summary"],
                    "entities": _safe_json_loads(row["entities_json"], []),
                    "world_state": _safe_json_loads(row["world_state_json"], {}),
                    "word_count": int(row["word_count"]),
                    "created_at": row["created_at"],
                }
            )
        return result

    async def delete_checkpoints_from(self, project_id: str, from_scene: int) -> None:
        await self.db.conn.execute(
            "DELETE FROM story_scene_checkpoints WHERE project_id = ? AND scene_index >= ?",
            (project_id, from_scene),
        )
        if getattr(self.db, "fts5_available", False):
            await self.db.conn.execute(
                "DELETE FROM story_scene_fts WHERE project_id = ? AND scene_index >= ?",
                (project_id, from_scene),
            )
        await self.db.conn.commit()

    async def recall_relevant_checkpoints(
        self,
        project_id: str,
        query_terms: list[str],
        *,
        before_scene: int,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        cleaned_terms = [t.strip() for t in query_terms if t and len(t.strip()) >= 2]
        if not cleaned_terms or before_scene <= 1:
            return []

        if getattr(self.db, "fts5_available", False):
            safe_tokens = [
                '"' + term.replace('"', "") + '"'
                for term in cleaned_terms[:8]
                if term.replace('"', "").strip()
            ]
            if safe_tokens:
                match_expr = " OR ".join(safe_tokens)
                try:
                    cursor = await self.db.conn.execute(
                        """
                        SELECT c.scene_index, c.scene_summary, c.entities_json
                        FROM story_scene_fts f
                        JOIN story_scene_checkpoints c
                          ON c.project_id = f.project_id AND c.scene_index = f.scene_index
                        WHERE f.project_id = ? AND c.scene_index < ? AND story_scene_fts MATCH ?
                        ORDER BY bm25(story_scene_fts), c.scene_index DESC
                        LIMIT ?
                        """,
                        (project_id, before_scene, match_expr, limit),
                    )
                    rows = await cursor.fetchall()
                    return [
                        {
                            "scene_index": int(r["scene_index"]),
                            "scene_summary": r["scene_summary"],
                            "entities": _safe_json_loads(r["entities_json"], []),
                        }
                        for r in rows
                    ]
                except Exception:
                    pass

        all_rows = await self.list_checkpoints(project_id)
        lowered_terms = [t.lower() for t in cleaned_terms]
        matched: list[dict[str, Any]] = []
        for cp in reversed(all_rows):
            if cp["scene_index"] >= before_scene:
                continue
            haystack = (cp["scene_summary"] + " " + " ".join(cp["entities"])).lower()
            if any(term in haystack for term in lowered_terms):
                matched.append(
                    {
                        "scene_index": cp["scene_index"],
                        "scene_summary": cp["scene_summary"],
                        "entities": cp["entities"],
                    }
                )
                if len(matched) >= limit:
                    break
        return matched
