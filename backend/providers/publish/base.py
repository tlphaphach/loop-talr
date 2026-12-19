from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass
class PublishResult:
    target: str
    delivery_path: str
    files: list[str]


class PublisherProvider(Protocol):
    async def publish(
        self,
        *,
        episode: dict[str, Any],
        channel: dict[str, Any],
        delivery_dir: Path,
        seo_metadata: dict[str, Any],
    ) -> PublishResult: ...


class LocalFolderDropPublisher:
    """Packages final MP4, 1280x720 thumbnail, and SEO metadata into a structured local folder."""

    async def publish(
        self,
        *,
        episode: dict[str, Any],
        channel: dict[str, Any],
        delivery_dir: Path,
        seo_metadata: dict[str, Any],
    ) -> PublishResult:
        delivery_dir.mkdir(parents=True, exist_ok=True)
        written: list[str] = []

        out_video = episode.get("output_video_path")
        if out_video and Path(out_video).exists():
            dst_video = delivery_dir / "video.mp4"
            if Path(out_video).resolve() != dst_video.resolve():
                shutil.copy2(out_video, dst_video)
            written.append(str(dst_video))

        out_thumb = episode.get("output_thumbnail_path") or episode.get("thumbnail_path")
        if out_thumb and Path(out_thumb).exists():
            dst_thumb = delivery_dir / "thumbnail_1280x720.jpg"
            if Path(out_thumb).resolve() != dst_thumb.resolve():
                shutil.copy2(out_thumb, dst_thumb)
            written.append(str(dst_thumb))

        meta_json_path = delivery_dir / "metadata.json"
        meta_json_path.write_text(
            json.dumps(seo_metadata, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        written.append(str(meta_json_path))

        titles = seo_metadata.get("title_suggestions") or [episode.get("title", "Untitled")]
        tags = ", ".join(seo_metadata.get("tags") or [])
        chapters = seo_metadata.get("chapters") or []
        chapter_lines = "\n".join(f"- {c.get('time', '00:00')} {c.get('title', '')}" for c in chapters)
        md_content = (
            f"# {episode.get('title', 'Untitled')}\n\n"
            f"**Channel:** {channel.get('name', '')}\n\n"
            f"## Title Suggestions\n"
            + "\n".join(f"- {t}" for t in titles)
            + f"\n\n## Description\n{seo_metadata.get('description', '')}\n\n"
            f"## Tags\n{tags}\n"
            + (f"\n## Chapters\n{chapter_lines}\n" if chapter_lines else "")
        )
        meta_md_path = delivery_dir / "metadata.md"
        meta_md_path.write_text(md_content, encoding="utf-8")
        written.append(str(meta_md_path))

        return PublishResult(
            target="local_folder",
            delivery_path=str(delivery_dir),
            files=written,
        )
