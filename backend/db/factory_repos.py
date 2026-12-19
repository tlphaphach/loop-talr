from __future__ import annotations

import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from backend.core.errors import AppError
from backend.db.database import Database


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slugify(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return cleaned or fallback


def _safe_json(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def _row_to_channel(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["story_profile"] = _safe_json(data.pop("story_profile_json", "{}"), {})
    data["voice_profile"] = _safe_json(data.pop("voice_profile_json", "{}"), {})
    data["video_template"] = _safe_json(data.pop("video_template_json", "{}"), {})
    data["is_paused"] = bool(data.get("is_paused", 0))
    return data


def _row_to_asset(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["metadata"] = _safe_json(data.pop("metadata_json", "{}"), {})
    data["file_url"] = f"/api/channels/{data['channel_id']}/assets/{data['id']}/file"
    return data


def _row_to_episode(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["tts_options"] = _safe_json(data.pop("tts_options_json", "{}"), {})
    data["video_template"] = _safe_json(data.pop("video_template_json", "{}"), {})
    data["seo_metadata"] = _safe_json(data.pop("seo_metadata_json", "{}"), {})
    if data.get("intro_text") is None:
        data["intro_text"] = ""
    if not data.get("target_words"):
        data["target_words"] = 2500

    ep_id = data["id"]
    audio_path = data.get("audio_path")
    data["audio_url"] = f"/api/episodes/{ep_id}/audio" if audio_path and Path(audio_path).exists() else None
    out_thumb = data.get("output_thumbnail_path") or data.get("thumbnail_path")
    data["thumbnail_url"] = f"/api/episodes/{ep_id}/thumbnail" if out_thumb and Path(out_thumb).exists() else None
    out_vid = data.get("output_video_path")
    data["output_video_url"] = f"/api/episodes/{ep_id}/output" if out_vid and Path(out_vid).exists() else None
    return data


def _row_to_stage_run(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["metrics"] = _safe_json(data.pop("metrics_json", "{}"), {})
    raw_err = data.pop("error_json", None)
    data["error"] = _safe_json(raw_err, None) if raw_err else None
    return data


def _row_to_job(row: Any) -> dict[str, Any]:
    data = dict(row)
    raw_err = data.pop("error_json", None)
    data["error"] = _safe_json(raw_err, None) if raw_err else None
    return data


class ChannelRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        channel_id = f"ch_{uuid4().hex[:10]}"
        now = _utcnow_iso()
        name = (payload.get("name") or "").strip() or "New Channel"
        slug = _slugify(name, channel_id)
        story_profile = payload.get("story_profile") or {}
        voice_profile = payload.get("voice_profile") or {}
        video_template = payload.get("video_template") or {}

        await self.db.conn.execute(
            """
            INSERT INTO channels (
                id, name, slug, description, status,
                story_profile_json, voice_profile_json, video_template_json,
                export_preset, gate_policy, asset_rotation_mode,
                schedule_cron, delivery_dir, max_retries, is_paused,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                channel_id,
                name,
                slug,
                (payload.get("description") or "").strip(),
                json.dumps(story_profile, ensure_ascii=False),
                json.dumps(voice_profile, ensure_ascii=False),
                json.dumps(video_template, ensure_ascii=False),
                payload.get("export_preset") or "youtube_16_9",
                payload.get("gate_policy") or "review_after_story",
                payload.get("asset_rotation_mode") or "round_robin",
                (payload.get("schedule_cron") or "").strip(),
                (payload.get("delivery_dir") or "").strip(),
                int(payload.get("max_retries", 2)),
                now,
                now,
            ),
        )
        await self.db.conn.commit()
        created = await self.get(channel_id)
        assert created is not None
        return created

    async def get(self, channel_id: str) -> dict[str, Any] | None:
        cur = await self.db.conn.execute("SELECT * FROM channels WHERE id = ?", (channel_id,))
        row = await cur.fetchone()
        if not row:
            return None
        ch = _row_to_channel(row)
        ch["asset_counts"] = await self._get_asset_counts(channel_id)
        ch["episode_counts"] = await self._get_episode_counts(channel_id)
        return ch

    async def list_all(self, include_archived: bool = False) -> list[dict[str, Any]]:
        if include_archived:
            cur = await self.db.conn.execute("SELECT * FROM channels ORDER BY created_at ASC")
        else:
            cur = await self.db.conn.execute("SELECT * FROM channels WHERE status != 'archived' ORDER BY created_at ASC")
        rows = await cur.fetchall()
        results: list[dict[str, Any]] = []
        for r in rows:
            ch = _row_to_channel(r)
            ch["asset_counts"] = await self._get_asset_counts(ch["id"])
            ch["episode_counts"] = await self._get_episode_counts(ch["id"])
            results.append(ch)
        return results

    async def _get_asset_counts(self, channel_id: str) -> dict[str, int]:
        cur = await self.db.conn.execute(
            "SELECT asset_type, COUNT(*) AS cnt FROM channel_assets WHERE channel_id = ? GROUP BY asset_type",
            (channel_id,),
        )
        return {row["asset_type"]: int(row["cnt"]) for row in await cur.fetchall()}

    async def _get_episode_counts(self, channel_id: str) -> dict[str, int]:
        cur = await self.db.conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM episodes WHERE channel_id = ? GROUP BY status",
            (channel_id,),
        )
        return {row["status"]: int(row["cnt"]) for row in await cur.fetchall()}

    async def update(self, channel_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        existing = await self.get(channel_id)
        if not existing:
            return None

        updates: dict[str, Any] = {}
        direct_cols = {
            "name",
            "description",
            "status",
            "export_preset",
            "gate_policy",
            "asset_rotation_mode",
            "schedule_cron",
            "delivery_dir",
            "max_retries",
        }
        for key, value in fields.items():
            if value is None:
                continue
            if key == "story_profile":
                val = value.model_dump() if hasattr(value, "model_dump") else value
                updates["story_profile_json"] = json.dumps(val or {}, ensure_ascii=False)
            elif key == "voice_profile":
                val = value.model_dump() if hasattr(value, "model_dump") else value
                updates["voice_profile_json"] = json.dumps(val or {}, ensure_ascii=False)
            elif key == "video_template":
                val = value.model_dump() if hasattr(value, "model_dump") else value
                updates["video_template_json"] = json.dumps(val or {}, ensure_ascii=False)
            elif key == "is_paused":
                updates["is_paused"] = 1 if value else 0
            elif key in direct_cols:
                updates[key] = value

        if "name" in updates:
            clean_name = str(updates["name"]).strip()
            if clean_name:
                updates["name"] = clean_name
                updates["slug"] = _slugify(clean_name, channel_id)
            else:
                updates.pop("name")

        if not updates:
            return existing

        updates["updated_at"] = _utcnow_iso()
        set_clause = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [channel_id]
        await self.db.conn.execute(f"UPDATE channels SET {set_clause} WHERE id = ?", params)
        await self.db.conn.commit()
        return await self.get(channel_id)

    async def clone(self, channel_id: str, new_name: str | None = None) -> dict[str, Any] | None:
        source = await self.get(channel_id)
        if not source:
            return None
        clone_name = (new_name or "").strip() or f"{source['name']} (Copy)"
        return await self.create(
            {
                "name": clone_name,
                "description": source.get("description", ""),
                "story_profile": source.get("story_profile", {}),
                "voice_profile": source.get("voice_profile", {}),
                "video_template": source.get("video_template", {}),
                "export_preset": source.get("export_preset", "youtube_16_9"),
                "gate_policy": source.get("gate_policy", "review_after_story"),
                "asset_rotation_mode": source.get("asset_rotation_mode", "round_robin"),
                "schedule_cron": source.get("schedule_cron", ""),
                "delivery_dir": source.get("delivery_dir", ""),
                "max_retries": source.get("max_retries", 2),
            }
        )

    async def delete(self, channel_id: str) -> bool:
        if channel_id == "ch_default":
            raise AppError(
                error_code="CANNOT_DELETE_DEFAULT_CHANNEL",
                status_code=400,
                message_en="The default Personal Studio channel cannot be deleted.",
                message_vi="Không thể xóa kênh mặc định Personal Studio.",
                suggestion_en="You can rename or archive other channels instead.",
                suggestion_vi="Bạn có thể đổi tên hoặc lưu trữ các kênh khác.",
            )
        cur = await self.db.conn.execute("DELETE FROM channels WHERE id = ?", (channel_id,))
        await self.db.conn.commit()
        return cur.rowcount > 0

    # --- Channel Assets ---

    async def add_asset(
        self,
        channel_id: str,
        asset_type: str,
        filename: str,
        file_path: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        asset_id = f"ast_{uuid4().hex[:10]}"
        now = _utcnow_iso()
        await self.db.conn.execute(
            """
            INSERT INTO channel_assets (id, channel_id, asset_type, filename, file_path, metadata_json, use_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (asset_id, channel_id, asset_type, filename, file_path, json.dumps(metadata or {}, ensure_ascii=False), now),
        )
        await self.db.conn.commit()
        cur = await self.db.conn.execute("SELECT * FROM channel_assets WHERE id = ?", (asset_id,))
        row = await cur.fetchone()
        assert row is not None
        return _row_to_asset(row)

    async def list_assets(self, channel_id: str, asset_type: str | None = None) -> list[dict[str, Any]]:
        if asset_type:
            cur = await self.db.conn.execute(
                "SELECT * FROM channel_assets WHERE channel_id = ? AND asset_type = ? ORDER BY created_at DESC",
                (channel_id, asset_type),
            )
        else:
            cur = await self.db.conn.execute(
                "SELECT * FROM channel_assets WHERE channel_id = ? ORDER BY created_at DESC",
                (channel_id,),
            )
        return [_row_to_asset(r) for r in await cur.fetchall()]

    async def get_asset(self, channel_id: str, asset_id: str) -> dict[str, Any] | None:
        cur = await self.db.conn.execute(
            "SELECT * FROM channel_assets WHERE id = ? AND channel_id = ?",
            (asset_id, channel_id),
        )
        row = await cur.fetchone()
        return _row_to_asset(row) if row else None

    async def delete_asset(self, channel_id: str, asset_id: str) -> dict[str, Any] | None:
        asset = await self.get_asset(channel_id, asset_id)
        if not asset:
            return None
        await self.db.conn.execute(
            "DELETE FROM channel_assets WHERE id = ? AND channel_id = ?",
            (asset_id, channel_id),
        )
        await self.db.conn.commit()
        return asset

    async def pick_asset(
        self,
        channel_id: str,
        asset_type: str,
        rotation_mode: str = "round_robin",
    ) -> dict[str, Any] | None:
        assets = [a for a in await self.list_assets(channel_id, asset_type) if Path(a["file_path"]).exists()]
        if not assets:
            return None
        if rotation_mode == "random":
            chosen = random.choice(assets)
        elif rotation_mode == "fixed":
            chosen = assets[-1]
        else:
            # round_robin: least-used, tie-broken by oldest
            chosen = min(assets, key=lambda a: (int(a.get("use_count", 0)), a.get("created_at", "")))
        await self.db.conn.execute(
            "UPDATE channel_assets SET use_count = use_count + 1 WHERE id = ?",
            (chosen["id"],),
        )
        await self.db.conn.commit()
        chosen["use_count"] = int(chosen.get("use_count", 0)) + 1
        return chosen


class EpisodeRepository:
    def __init__(self, db: Database, max_story_words: int = 0) -> None:
        self.db = db
        self.max_story_words = max_story_words

    async def create(
        self,
        channel_id: str,
        title: str,
        *,
        prompt_text: str = "",
        story_text: str = "",
        story_source: str = "ai",
        target_words: int | None = None,
        intro_text: str = "",
        priority: int = 0,
        batch_id: str | None = None,
        series_index: int | None = None,
        channel_defaults: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        episode_id = uuid4().hex[:12]
        now = _utcnow_iso()
        clean_title = (title or "").strip() or "Untitled Episode"
        clean_story = story_text or ""
        word_count = len(clean_story.split()) if clean_story.strip() else 0

        ch_story = (channel_defaults or {}).get("story_profile") or {}
        ch_voice = (channel_defaults or {}).get("voice_profile") or {}
        ch_tpl = (channel_defaults or {}).get("video_template") or {}
        ch_preset = (channel_defaults or {}).get("export_preset") or "youtube_16_9"

        resolved_target = int(target_words or ch_story.get("target_words") or 2500)
        resolved_intro = (intro_text or ch_story.get("intro_template") or "").strip()
        resolved_stage = "narrator" if (story_source == "paste" and word_count > 0) else "story"

        await self.db.conn.execute(
            """
            INSERT INTO episodes (
                id, channel_id, batch_id, series_index, title, status, current_stage,
                priority, story_source, prompt_text, story_text, word_count, target_words,
                tts_engine, tts_voice, tts_speed, tts_options_json,
                intro_text, video_template_json, export_preset, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'backlog', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                episode_id,
                channel_id,
                batch_id,
                series_index,
                clean_title,
                resolved_stage,
                priority,
                story_source,
                prompt_text or "",
                clean_story,
                word_count,
                resolved_target,
                ch_voice.get("tts_engine"),
                ch_voice.get("tts_voice"),
                float(ch_voice.get("tts_speed", 1.0)),
                json.dumps(ch_voice.get("tts_options") or {}, ensure_ascii=False),
                resolved_intro,
                json.dumps(ch_tpl, ensure_ascii=False),
                ch_preset,
                now,
                now,
            ),
        )
        await self.db.conn.commit()
        created = await self.get(episode_id)
        assert created is not None
        return created

    async def get(self, episode_id: str) -> dict[str, Any] | None:
        cur = await self.db.conn.execute(
            """
            SELECT e.*, COALESCE(c.name, '') AS channel_name
            FROM episodes e
            LEFT JOIN channels c ON c.id = e.channel_id
            WHERE e.id = ?
            """,
            (episode_id,),
        )
        row = await cur.fetchone()
        return _row_to_episode(row) if row else None

    async def list_all(
        self,
        *,
        channel_id: str | None = None,
        status: str | None = None,
        stage: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            clauses.append("e.channel_id = ?")
            params.append(channel_id)
        if status:
            clauses.append("e.status = ?")
            params.append(status)
        if stage:
            clauses.append("e.current_stage = ?")
            params.append(stage)
        if search:
            clauses.append("(LOWER(e.title) LIKE ? OR LOWER(e.prompt_text) LIKE ?)")
            like = f"%{search.strip().lower()}%"
            params.extend([like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        cur = await self.db.conn.execute(
            f"""
            SELECT e.*, COALESCE(c.name, '') AS channel_name
            FROM episodes e
            LEFT JOIN channels c ON c.id = e.channel_id
            {where_sql}
            ORDER BY e.priority DESC, e.updated_at DESC
            """,
            params,
        )
        return [_row_to_episode(r) for r in await cur.fetchall()]

    async def update(self, episode_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        existing = await self.get(episode_id)
        if not existing:
            return None

        updates: dict[str, Any] = {}
        allowed = {
            "channel_id",
            "title",
            "status",
            "current_stage",
            "approval_gate",
            "priority",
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
            "delivery_path",
            "error_summary",
            "last_trace_id",
        }
        for key, value in fields.items():
            if key == "tts_options":
                updates["tts_options_json"] = json.dumps(value or {}, ensure_ascii=False)
            elif key == "video_template":
                val = value.model_dump() if hasattr(value, "model_dump") else value
                updates["video_template_json"] = json.dumps(val or {}, ensure_ascii=False)
            elif key == "seo_metadata":
                updates["seo_metadata_json"] = json.dumps(value or {}, ensure_ascii=False)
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
                )
            updates["intro_text"] = intro_text

        if "title" in updates and isinstance(updates["title"], str):
            updates["title"] = updates["title"].strip() or existing["title"]

        if "story_text" in updates:
            story_text = updates["story_text"] or ""
            word_count = len(story_text.split()) if story_text.strip() else 0
            if self.max_story_words > 0 and word_count > self.max_story_words:
                raise AppError(
                    error_code="STORY_WORD_LIMIT_EXCEEDED",
                    status_code=422,
                    message_en=f"Story exceeds the {self.max_story_words:,}-word limit ({word_count:,} words).",
                    message_vi=f"Truyện vượt quá giới hạn {self.max_story_words:,} từ ({word_count:,} từ).",
                    suggestion_en=f"Shorten the story to {self.max_story_words:,} words or fewer.",
                    suggestion_vi=f"Hãy rút gọn truyện xuống còn tối đa {self.max_story_words:,} từ.",
                )
            updates["word_count"] = word_count

        if not updates:
            return existing

        updates["updated_at"] = _utcnow_iso()
        set_clause = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [episode_id]
        await self.db.conn.execute(f"UPDATE episodes SET {set_clause} WHERE id = ?", params)
        await self.db.conn.commit()
        return await self.get(episode_id)

    async def delete(self, episode_id: str) -> bool:
        cur = await self.db.conn.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
        await self.db.conn.commit()
        return cur.rowcount > 0

    # --- Stage Runs ---

    async def start_stage_run(self, episode_id: str, stage_name: str, attempt: int, trace_id: str) -> int:
        now = _utcnow_iso()
        cur = await self.db.conn.execute(
            """
            INSERT INTO episode_stage_runs (episode_id, stage_name, attempt, status, trace_id, started_at)
            VALUES (?, ?, ?, 'running', ?, ?)
            """,
            (episode_id, stage_name, attempt, trace_id, now),
        )
        await self.db.conn.commit()
        return int(cur.lastrowid or 0)

    async def finish_stage_run(
        self,
        run_id: int,
        status: str,
        duration_ms: int,
        metrics: dict[str, Any] | None = None,
        error: dict[str, Any] | None = None,
    ) -> None:
        now = _utcnow_iso()
        await self.db.conn.execute(
            """
            UPDATE episode_stage_runs
            SET status = ?, ended_at = ?, duration_ms = ?, metrics_json = ?, error_json = ?
            WHERE id = ?
            """,
            (
                status,
                now,
                int(duration_ms),
                json.dumps(metrics or {}, ensure_ascii=False),
                json.dumps(error, ensure_ascii=False) if error else None,
                run_id,
            ),
        )
        await self.db.conn.commit()

    async def list_stage_runs(self, episode_id: str) -> list[dict[str, Any]]:
        cur = await self.db.conn.execute(
            "SELECT * FROM episode_stage_runs WHERE episode_id = ? ORDER BY id DESC",
            (episode_id,),
        )
        return [_row_to_stage_run(r) for r in await cur.fetchall()]

    # --- Intake Batches ---

    async def create_batch(self, channel_id: str, source_type: str, name: str, total_items: int) -> dict[str, Any]:
        batch_id = f"bat_{uuid4().hex[:10]}"
        now = _utcnow_iso()
        await self.db.conn.execute(
            """
            INSERT INTO intake_batches (id, channel_id, source_type, name, total_items, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (batch_id, channel_id, source_type, name, total_items, now),
        )
        await self.db.conn.commit()
        return {
            "id": batch_id,
            "channel_id": channel_id,
            "source_type": source_type,
            "name": name,
            "total_items": total_items,
            "created_at": now,
        }

    async def list_batches(self, channel_id: str | None = None) -> list[dict[str, Any]]:
        if channel_id:
            cur = await self.db.conn.execute(
                "SELECT * FROM intake_batches WHERE channel_id = ? ORDER BY created_at DESC",
                (channel_id,),
            )
        else:
            cur = await self.db.conn.execute("SELECT * FROM intake_batches ORDER BY created_at DESC")
        return [dict(r) for r in await cur.fetchall()]


STAGE_RESOURCE_MAP = {
    "story": "llm",
    "narrator": "tts",
    "render": "ffmpeg",
    "package": "io",
}


class QueueRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def enqueue(
        self,
        *,
        episode_id: str,
        channel_id: str,
        stage_name: str,
        priority: int = 0,
        max_attempts: int = 2,
        scheduled_for: str | None = None,
        trace_id: str = "-",
    ) -> dict[str, Any]:
        # Avoid duplicate active job for same episode + stage
        cur = await self.db.conn.execute(
            """
            SELECT * FROM pipeline_jobs
            WHERE episode_id = ? AND stage_name = ? AND status IN ('queued', 'running')
            ORDER BY created_at DESC LIMIT 1
            """,
            (episode_id, stage_name),
        )
        existing = await cur.fetchone()
        if existing:
            return _row_to_job(existing)

        job_id = f"job_{uuid4().hex[:10]}"
        now = _utcnow_iso()
        resource_type = STAGE_RESOURCE_MAP.get(stage_name, "io")
        await self.db.conn.execute(
            """
            INSERT INTO pipeline_jobs (
                id, episode_id, channel_id, stage_name, resource_type,
                priority, status, attempts, max_attempts, scheduled_for,
                trace_id, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'queued', 0, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                episode_id,
                channel_id,
                stage_name,
                resource_type,
                priority,
                max_attempts,
                scheduled_for,
                trace_id,
                now,
                now,
            ),
        )
        await self.db.conn.commit()
        created = await self.get(job_id)
        assert created is not None
        return created

    async def get(self, job_id: str) -> dict[str, Any] | None:
        cur = await self.db.conn.execute(
            """
            SELECT j.*, COALESCE(e.title, '') AS episode_title, COALESCE(c.name, '') AS channel_name
            FROM pipeline_jobs j
            LEFT JOIN episodes e ON e.id = j.episode_id
            LEFT JOIN channels c ON c.id = j.channel_id
            WHERE j.id = ?
            """,
            (job_id,),
        )
        row = await cur.fetchone()
        return _row_to_job(row) if row else None

    async def list_jobs(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if status:
            cur = await self.db.conn.execute(
                """
                SELECT j.*, COALESCE(e.title, '') AS episode_title, COALESCE(c.name, '') AS channel_name
                FROM pipeline_jobs j
                LEFT JOIN episodes e ON e.id = j.episode_id
                LEFT JOIN channels c ON c.id = j.channel_id
                WHERE j.status = ?
                ORDER BY j.priority DESC, j.created_at DESC
                LIMIT ?
                """,
                (status, limit),
            )
        else:
            cur = await self.db.conn.execute(
                """
                SELECT j.*, COALESCE(e.title, '') AS episode_title, COALESCE(c.name, '') AS channel_name
                FROM pipeline_jobs j
                LEFT JOIN episodes e ON e.id = j.episode_id
                LEFT JOIN channels c ON c.id = j.channel_id
                ORDER BY
                    CASE j.status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 WHEN 'interrupted' THEN 2 WHEN 'failed' THEN 3 ELSE 4 END,
                    j.priority DESC,
                    j.created_at DESC
                LIMIT ?
                """,
                (limit,),
            )
        return [_row_to_job(r) for r in await cur.fetchall()]

    async def get_counts(self) -> dict[str, int]:
        cur = await self.db.conn.execute("SELECT status, COUNT(*) AS cnt FROM pipeline_jobs GROUP BY status")
        return {row["status"]: int(row["cnt"]) for row in await cur.fetchall()}

    async def pick_next_job(self, current_resource: str | None = None) -> dict[str, Any] | None:
        """Pick next queued job from unpaused channels using Stage-Batched Resource Affinity."""
        now = _utcnow_iso()
        cur = await self.db.conn.execute(
            """
            SELECT j.*, COALESCE(e.title, '') AS episode_title, COALESCE(c.name, '') AS channel_name
            FROM pipeline_jobs j
            JOIN channels c ON c.id = j.channel_id
            LEFT JOIN episodes e ON e.id = j.episode_id
            WHERE j.status = 'queued'
              AND c.is_paused = 0
              AND c.status = 'active'
              AND (j.scheduled_for IS NULL OR j.scheduled_for <= ?)
            ORDER BY j.priority DESC, j.created_at ASC
            """,
            (now,),
        )
        rows = await cur.fetchall()
        if not rows:
            return None
        jobs = [_row_to_job(r) for r in rows]

        # High-priority jobs (>= 10) preempt resource batching
        if int(jobs[0].get("priority", 0)) >= 10:
            return jobs[0]

        if current_resource:
            same_resource = [j for j in jobs if j.get("resource_type") == current_resource]
            if same_resource:
                return same_resource[0]

        return jobs[0]

    async def mark_running(self, job_id: str, trace_id: str) -> dict[str, Any] | None:
        now = _utcnow_iso()
        await self.db.conn.execute(
            """
            UPDATE pipeline_jobs
            SET status = 'running', attempts = attempts + 1, trace_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (trace_id, now, job_id),
        )
        await self.db.conn.commit()
        return await self.get(job_id)

    async def mark_completed(self, job_id: str) -> None:
        now = _utcnow_iso()
        await self.db.conn.execute(
            "UPDATE pipeline_jobs SET status = 'completed', error_json = NULL, updated_at = ? WHERE id = ?",
            (now, job_id),
        )
        await self.db.conn.commit()

    async def mark_failed(self, job_id: str, error: dict[str, Any]) -> None:
        now = _utcnow_iso()
        await self.db.conn.execute(
            "UPDATE pipeline_jobs SET status = 'failed', error_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(error, ensure_ascii=False), now, job_id),
        )
        await self.db.conn.commit()

    async def mark_cancelled(self, job_id: str) -> None:
        now = _utcnow_iso()
        await self.db.conn.execute(
            "UPDATE pipeline_jobs SET status = 'cancelled', updated_at = ? WHERE id = ?",
            (now, job_id),
        )
        await self.db.conn.commit()

    async def requeue_job(self, job_id: str) -> dict[str, Any] | None:
        now = _utcnow_iso()
        await self.db.conn.execute(
            "UPDATE pipeline_jobs SET status = 'queued', error_json = NULL, updated_at = ? WHERE id = ?",
            (now, job_id),
        )
        await self.db.conn.commit()
        return await self.get(job_id)

    async def cancel_episode_jobs(self, episode_id: str) -> list[str]:
        cur = await self.db.conn.execute(
            "SELECT id FROM pipeline_jobs WHERE episode_id = ? AND status IN ('queued', 'running', 'interrupted')",
            (episode_id,),
        )
        ids = [row["id"] for row in await cur.fetchall()]
        if ids:
            now = _utcnow_iso()
            await self.db.conn.execute(
                "UPDATE pipeline_jobs SET status = 'cancelled', updated_at = ? WHERE episode_id = ? AND status IN ('queued', 'running', 'interrupted')",
                (now, episode_id),
            )
            await self.db.conn.commit()
        return ids

    async def recover_interrupted_on_boot(self) -> int:
        now = _utcnow_iso()
        cur = await self.db.conn.execute(
            "UPDATE pipeline_jobs SET status = 'interrupted', updated_at = ? WHERE status = 'running'",
            (now,),
        )
        await self.db.conn.commit()
        return cur.rowcount

    async def requeue_all_interrupted(self) -> int:
        now = _utcnow_iso()
        cur = await self.db.conn.execute(
            "UPDATE pipeline_jobs SET status = 'queued', updated_at = ? WHERE status = 'interrupted'",
            (now,),
        )
        await self.db.conn.commit()
        return cur.rowcount
