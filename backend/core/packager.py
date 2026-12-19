from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.core.storage import LocalStorageService
from backend.providers.publish.base import LocalFolderDropPublisher


class DeliveryPackager:
    """Generates local SEO metadata and writes structured episode delivery bundles."""

    def __init__(self, storage: LocalStorageService) -> None:
        self.storage = storage
        self.publisher = LocalFolderDropPublisher()

    def build_seo_metadata(
        self,
        episode: dict[str, Any],
        channel: dict[str, Any],
    ) -> dict[str, Any]:
        title = (episode.get("title") or "Untitled Episode").strip()
        channel_name = (channel.get("name") or "LoopTalr").strip()
        story_text = (episode.get("story_text") or "").strip()
        prompt_text = (episode.get("prompt_text") or "").strip()
        duration_sec = float(episode.get("audio_duration_sec") or 0.0)
        word_count = int(episode.get("word_count") or 0)

        snippet = ""
        if story_text:
            paras = [p.strip() for p in story_text.splitlines() if p.strip()]
            snippet = paras[0][:280] if paras else story_text[:280]
        elif prompt_text:
            snippet = prompt_text[:280]

        description_parts = [
            f"📖 {title} — {channel_name}",
            "",
            snippet + ("..." if len(snippet) >= 280 else "") if snippet else "",
            "",
            f"🎧 Thời lượng nghe: {int(duration_sec // 60)} phút {int(duration_sec % 60)} giây | {word_count:,} từ",
            f"#{channel.get('slug', 'looptalr').replace('-', '')} #truyen #kechuyen #audio",
        ]
        description = "\n".join(part for part in description_parts if part is not None).strip()

        tags = [
            channel_name,
            "truyện đêm khuya",
            "kể chuyện",
            "audio story",
            "truyện ngắn",
        ]
        if episode.get("export_preset") == "tiktok_9_16":
            tags.append("shorts")

        chapters = [{"time": "00:00", "title": "Mở đầu"}]
        if duration_sec > 60:
            mid_sec = int(duration_sec // 2)
            chapters.append({"time": f"{mid_sec // 60:02d}:{mid_sec % 60:02d}", "title": "Diễn biến chính"})

        return {
            "episode_id": episode["id"],
            "channel_id": channel["id"],
            "channel_name": channel_name,
            "title_suggestions": [
                title,
                f"{title} | {channel_name}",
                f"[Audio] {title}",
            ],
            "description": description,
            "tags": tags,
            "chapters": chapters,
            "export_preset": episode.get("export_preset", "youtube_16_9"),
            "word_count": word_count,
            "audio_duration_sec": round(duration_sec, 2),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    async def package_episode(
        self,
        *,
        episode: dict[str, Any],
        channel: dict[str, Any],
    ) -> dict[str, Any]:
        custom_dir = (channel.get("delivery_dir") or "").strip() or None
        delivery_dir = self.storage.episode_delivery_dir(
            channel.get("slug") or channel["id"],
            episode["id"],
            custom_dir=custom_dir,
        )
        seo_metadata = self.build_seo_metadata(episode, channel)
        pub_result = await self.publisher.publish(
            episode=episode,
            channel=channel,
            delivery_dir=delivery_dir,
            seo_metadata=seo_metadata,
        )
        return {
            "seo_metadata": seo_metadata,
            "delivery_path": pub_result.delivery_path,
            "files": pub_result.files,
        }
