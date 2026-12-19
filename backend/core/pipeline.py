from __future__ import annotations

import asyncio
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable

from backend.config import Settings
from backend.core.errors import AppError
from backend.core.packager import DeliveryPackager
from backend.core.storage import LocalStorageService
from backend.db.factory_repos import ChannelRepository, EpisodeRepository
from backend.db.repositories import StoryMemoryRepository
from backend.providers.video.base import ExportPreset
from backend.schemas import VideoTemplateConfig

logger = logging.getLogger("looptalr.pipeline")

STAGE_ORDER = ["story", "narrator", "render", "package"]


def next_stage_after(stage_name: str) -> str | None:
    try:
        idx = STAGE_ORDER.index(stage_name)
    except ValueError:
        return None
    if idx + 1 < len(STAGE_ORDER):
        return STAGE_ORDER[idx + 1]
    return None


def gate_for_completed_stage(stage_name: str, gate_policy: str) -> str | None:
    if gate_policy == "review_after_story" and stage_name == "story":
        return "story"
    if gate_policy == "review_before_render" and stage_name == "narrator":
        return "render"
    if gate_policy == "review_before_publish" and stage_name == "package":
        return "publish"
    return None


class EpisodePipelineEngine:
    """Headless, resumable stage runner for episodes using local offline providers."""

    def __init__(
        self,
        *,
        settings: Settings,
        storage: LocalStorageService,
        channels_repo: ChannelRepository,
        episodes_repo: EpisodeRepository,
        story_memory_repo: StoryMemoryRepository,
        llm_provider: Any,
        tts_manager: Any,
        video_composer: Any,
        packager: DeliveryPackager,
        ffmpeg_path_fn: Callable[[], str | None],
    ) -> None:
        self.settings = settings
        self.storage = storage
        self.channels_repo = channels_repo
        self.episodes_repo = episodes_repo
        self.story_memory_repo = story_memory_repo
        self.llm_provider = llm_provider
        self.tts_manager = tts_manager
        self.video_composer = video_composer
        self.packager = packager
        self.ffmpeg_path_fn = ffmpeg_path_fn

    async def execute_stage(
        self,
        *,
        episode_id: str,
        stage_name: str,
        attempt: int,
        trace_id: str,
        cancel_event: threading.Event,
    ) -> dict[str, Any]:
        episode = await self.episodes_repo.get(episode_id)
        if not episode:
            raise AppError(
                error_code="EPISODE_NOT_FOUND",
                status_code=404,
                message_en=f"Episode '{episode_id}' was not found.",
                message_vi=f"Không tìm thấy tập '{episode_id}'.",
                suggestion_en="Refresh the pipeline board.",
                suggestion_vi="Hãy tải lại bảng quy trình.",
            )
        channel = await self.channels_repo.get(episode["channel_id"])
        if not channel:
            raise AppError(
                error_code="CHANNEL_NOT_FOUND",
                status_code=404,
                message_en=f"Channel '{episode['channel_id']}' was not found.",
                message_vi=f"Không tìm thấy kênh '{episode['channel_id']}'.",
                suggestion_en="Assign the episode to an active channel.",
                suggestion_vi="Hãy gán tập này vào một kênh hợp lệ.",
            )

        run_id = await self.episodes_repo.start_stage_run(episode_id, stage_name, attempt, trace_id)
        await self.episodes_repo.update(
            episode_id,
            {
                "status": "running",
                "current_stage": stage_name,
                "approval_gate": None,
                "error_summary": None,
                "last_trace_id": trace_id,
            },
        )
        t0 = time.perf_counter()
        try:
            if stage_name == "story":
                metrics = await self._run_story(episode, channel, cancel_event)
            elif stage_name == "narrator":
                metrics = await self._run_narrator(episode, channel, cancel_event)
            elif stage_name == "render":
                metrics = await self._run_render(episode, channel, cancel_event)
            elif stage_name == "package":
                metrics = await self._run_package(episode, channel, cancel_event)
            else:
                raise ValueError(f"Unknown pipeline stage: {stage_name}")

            duration_ms = int((time.perf_counter() - t0) * 1000)
            await self.episodes_repo.finish_stage_run(run_id, "completed", duration_ms, metrics=metrics)

            gate_policy = channel.get("gate_policy") or "review_after_story"
            gate = gate_for_completed_stage(stage_name, gate_policy)
            nxt = next_stage_after(stage_name)

            if gate:
                await self.episodes_repo.update(
                    episode_id,
                    {
                        "status": "awaiting_approval",
                        "current_stage": nxt or "done",
                        "approval_gate": gate,
                    },
                )
                return {"next_stage": None, "awaiting_approval": gate, "metrics": metrics}
            if nxt is None:
                await self.episodes_repo.update(
                    episode_id,
                    {"status": "completed", "current_stage": "done", "approval_gate": None},
                )
                return {"next_stage": None, "awaiting_approval": None, "metrics": metrics}

            await self.episodes_repo.update(
                episode_id,
                {"status": "queued", "current_stage": nxt, "approval_gate": None},
            )
            return {"next_stage": nxt, "awaiting_approval": None, "metrics": metrics}

        except asyncio.CancelledError:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            await self.episodes_repo.finish_stage_run(run_id, "cancelled", duration_ms)
            await self.episodes_repo.update(episode_id, {"status": "cancelled"})
            raise
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            err_payload = {
                "error_code": getattr(exc, "error_code", "STAGE_FAILED"),
                "message_en": getattr(exc, "message_en", str(exc)),
                "message_vi": getattr(exc, "message_vi", str(exc)),
                "trace_id": trace_id,
            }
            await self.episodes_repo.finish_stage_run(run_id, "failed", duration_ms, error=err_payload)
            await self.episodes_repo.update(
                episode_id,
                {
                    "status": "failed",
                    "error_summary": err_payload["message_en"],
                    "last_trace_id": trace_id,
                },
            )
            raise

    async def _run_story(
        self,
        episode: dict[str, Any],
        channel: dict[str, Any],
        cancel_event: threading.Event,
    ) -> dict[str, Any]:
        if cancel_event.is_set():
            raise asyncio.CancelledError("Story stage cancelled")

        # Skip generation if pasted script already exists
        if episode.get("story_source") == "paste" and (episode.get("story_text") or "").strip():
            wc = len(episode["story_text"].split())
            await self.episodes_repo.update(episode["id"], {"word_count": wc})
            return {"source": "paste", "word_count": wc}

        prompt = (episode.get("prompt_text") or "").strip()
        if not prompt:
            prompt = (episode.get("title") or "").strip()
        story_profile = channel.get("story_profile") or {}
        prefix = (story_profile.get("prompt_template") or "").strip()
        full_prompt = f"{prefix}\n\n{prompt}".strip() if prefix else prompt

        target_words = int(episode.get("target_words") or story_profile.get("target_words") or 2500)
        length = "short" if target_words <= 1500 else ("medium" if target_words <= 3200 else "long")

        full_text_parts: list[str] = []
        prompt_tokens = 0
        completion_tokens = 0
        model_used = self.settings.llama_model_name

        async for chunk in self.llm_provider.generate_story_stream(
            full_prompt,
            length=length,
            target_words=target_words,
            max_words=self.settings.max_story_words,
            memory_store=self.story_memory_repo,
        ):
            if cancel_event.is_set():
                raise asyncio.CancelledError("Story generation cancelled")
            if chunk.text:
                full_text_parts.append(chunk.text)
            if chunk.done:
                prompt_tokens = chunk.prompt_tokens or prompt_tokens
                completion_tokens = chunk.completion_tokens or completion_tokens
                model_used = chunk.model or model_used

        story_text = "".join(full_text_parts).strip()
        if not story_text:
            raise AppError(
                error_code="STORY_GENERATION_EMPTY",
                status_code=500,
                message_en="Local LLM returned an empty story.",
                message_vi="Mô hình AI nội bộ trả về nội dung trống.",
                suggestion_en="Check prompt or local LLM availability and retry.",
                suggestion_vi="Hãy kiểm tra lại gợi ý hoặc trạng thái AI nội bộ.",
            )

        updated = await self.episodes_repo.update(
            episode["id"],
            {
                "story_text": story_text,
                "llm_model": model_used,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
            },
        )
        return {
            "source": "ai",
            "model": model_used,
            "word_count": (updated or {}).get("word_count", len(story_text.split())),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
        }

    async def _run_narrator(
        self,
        episode: dict[str, Any],
        channel: dict[str, Any],
        cancel_event: threading.Event,
    ) -> dict[str, Any]:
        story_text = (episode.get("story_text") or "").strip()
        if not story_text:
            raise AppError(
                error_code="STORY_EMPTY",
                status_code=400,
                message_en="Story text is empty. Generate or paste a story before narration.",
                message_vi="Nội dung truyện đang trống. Hãy tạo hoặc dán truyện trước khi đọc.",
                suggestion_en="Run the Story stage or paste a script in the Episode Inspector.",
                suggestion_vi="Hãy chạy bước Tạo truyện hoặc dán nội dung trong trình chỉnh sửa tập.",
            )

        voice_profile = channel.get("voice_profile") or {}
        engine = episode.get("tts_engine") or voice_profile.get("tts_engine") or "vieneu"
        voice = episode.get("tts_voice") or voice_profile.get("tts_voice") or "Bình (nam miền Bắc)"
        speed = float(episode.get("tts_speed") or voice_profile.get("tts_speed") or 1.0)
        options = episode.get("tts_options") or voice_profile.get("tts_options") or {}
        ffmpeg_path = self.ffmpeg_path_fn()

        result = await self.tts_manager.synthesize_full(
            project_id=episode["id"],
            text=story_text,
            engine_id=engine,
            voice=voice,
            speed=speed,
            options=options,
            storage=self.storage,
            ffmpeg_path=ffmpeg_path,
            cancel_event=cancel_event,
            output_filename="narration.wav",
            chunks_subdir="tts_chunks",
        )

        updates: dict[str, Any] = {
            "tts_engine": engine,
            "tts_voice": voice,
            "tts_speed": speed,
            "audio_path": result["audio_path"],
            "audio_duration_sec": result["duration_sec"],
        }

        intro_text = (episode.get("intro_text") or "").strip()
        if intro_text:
            intro_res = await self.tts_manager.synthesize_full(
                project_id=episode["id"],
                text=intro_text,
                engine_id=engine,
                voice=voice,
                speed=speed,
                options=options,
                storage=self.storage,
                ffmpeg_path=ffmpeg_path,
                cancel_event=cancel_event,
                output_filename="intro_narration.wav",
                chunks_subdir="tts_intro_chunks",
            )
            updates["intro_audio_path"] = intro_res["audio_path"]
            updates["intro_audio_duration_sec"] = intro_res["duration_sec"]

        await self.episodes_repo.update(episode["id"], updates)
        return {
            "engine": engine,
            "voice": voice,
            "audio_duration_sec": result["duration_sec"],
            "chunks_total": result.get("chunks_total", 1),
        }

    async def _run_render(
        self,
        episode: dict[str, Any],
        channel: dict[str, Any],
        cancel_event: threading.Event,
    ) -> dict[str, Any]:
        audio_raw = episode.get("audio_path")
        if not audio_raw or not Path(audio_raw).exists():
            raise AppError(
                error_code="AUDIO_NOT_FOUND",
                status_code=404,
                message_en="Narration audio file was not found.",
                message_vi="Không tìm thấy tệp âm thanh thuyết minh.",
                suggestion_en="Run the Narrator stage first.",
                suggestion_vi="Hãy chạy bước Giọng đọc trước.",
            )

        ep_dir = self.storage.episode_dir(episode["id"])
        tmp_dir = self.storage.project_tmp_dir(episode["id"])
        rotation_mode = channel.get("asset_rotation_mode") or "round_robin"

        # Resolve background video (episode -> channel pool -> default mascot)
        bg_raw = episode.get("bg_video_path")
        if not bg_raw or not Path(bg_raw).exists():
            picked_bg = await self.channels_repo.pick_asset(channel["id"], "bg_video", rotation_mode)
            if picked_bg:
                bg_raw = picked_bg["file_path"]
            else:
                bg_raw = str(self.settings.assets_dir / "default-bg.mp4")

        # Resolve BGM (episode -> channel pool)
        bgm_raw = episode.get("bgm_audio_path")
        if not bgm_raw or not Path(bgm_raw).exists():
            picked_bgm = await self.channels_repo.pick_asset(channel["id"], "bgm", rotation_mode)
            bgm_raw = picked_bgm["file_path"] if picked_bgm else None

        # Resolve Thumbnail (episode -> channel pool)
        thumb_raw = episode.get("thumbnail_path")
        if not thumb_raw or not Path(thumb_raw).exists():
            picked_thumb = await self.channels_repo.pick_asset(channel["id"], "thumbnail_template", rotation_mode)
            thumb_raw = picked_thumb["file_path"] if picked_thumb else None

        # Resolve VideoTemplateConfig (episode override -> channel default)
        raw_tpl = episode.get("video_template") or channel.get("video_template") or {}
        tpl_cfg = VideoTemplateConfig(**raw_tpl) if raw_tpl else VideoTemplateConfig()
        preset: ExportPreset = episode.get("export_preset") or channel.get("export_preset") or "youtube_16_9"
        if tpl_cfg.enabled:
            preset = "youtube_16_9"

        # Copy channel sticker assets into episode stickers_dir if missing
        stickers_dir = ep_dir / "stickers"
        ch_assets_dir = self.storage.channel_assets_dir(channel["id"])
        if tpl_cfg.stickers and ch_assets_dir.exists():
            stickers_dir.mkdir(parents=True, exist_ok=True)
            for st in tpl_cfg.stickers:
                if st.asset_filename:
                    dst = stickers_dir / Path(st.asset_filename).name
                    if not dst.exists():
                        for cand in ch_assets_dir.iterdir():
                            if cand.is_file() and (cand.name == dst.name or st.asset_filename in cand.name):
                                shutil.copy2(cand, dst)
                                break

        output_path = ep_dir / "output.mp4"
        thumb_out_path = ep_dir / "thumbnail_1280x720.jpg"
        audio_duration_sec = float(episode.get("audio_duration_sec") or 1.0)
        intro_audio_raw = episode.get("intro_audio_path")

        result = await self.video_composer.render(
            bg_path=Path(bg_raw),
            audio_path=Path(audio_raw),
            output_path=output_path,
            tmp_dir=tmp_dir,
            preset=preset,
            audio_duration_sec=audio_duration_sec,
            cancel_event=cancel_event,
            template_config=tpl_cfg,
            assets_dir=self.settings.assets_dir,
            intro_audio_path=Path(intro_audio_raw) if intro_audio_raw and Path(intro_audio_raw).exists() else None,
            intro_audio_duration_sec=episode.get("intro_audio_duration_sec"),
            bgm_audio_path=Path(bgm_raw) if bgm_raw and Path(bgm_raw).exists() else None,
            thumbnail_path=Path(thumb_raw) if thumb_raw and Path(thumb_raw).exists() else None,
            output_thumbnail_path=thumb_out_path,
            stickers_dir=stickers_dir,
        )

        self.storage.cleanup_tmp(episode["id"])
        updates: dict[str, Any] = {
            "bg_video_path": bg_raw,
            "bgm_audio_path": bgm_raw,
            "thumbnail_path": thumb_raw,
            "output_video_path": str(output_path),
            "export_preset": result.preset,
        }
        if result.output_thumbnail_path:
            updates["output_thumbnail_path"] = result.output_thumbnail_path
        await self.episodes_repo.update(episode["id"], updates)

        return {
            "preset": result.preset,
            "width": result.width,
            "height": result.height,
            "duration_sec": result.duration_sec,
            "file_size_bytes": result.file_size_bytes,
            "loop_count": result.loop_count,
        }

    async def _run_package(
        self,
        episode: dict[str, Any],
        channel: dict[str, Any],
        cancel_event: threading.Event,
    ) -> dict[str, Any]:
        if cancel_event.is_set():
            raise asyncio.CancelledError("Package stage cancelled")
        pkg = await self.packager.package_episode(episode=episode, channel=channel)
        await self.episodes_repo.update(
            episode["id"],
            {
                "seo_metadata": pkg["seo_metadata"],
                "delivery_path": pkg["delivery_path"],
            },
        )
        return {
            "delivery_path": pkg["delivery_path"],
            "files_count": len(pkg["files"]),
        }
