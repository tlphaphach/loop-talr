from __future__ import annotations

import shutil
from pathlib import Path
from typing import Protocol


class StorageService(Protocol):
    outputs_dir: Path

    def ensure_project_dir(self, project_id: str) -> Path: ...
    def project_tmp_dir(self, project_id: str) -> Path: ...
    def save_bytes(self, project_id: str, filename: str, data: bytes) -> Path: ...
    def delete_project_dir(self, project_id: str) -> None: ...
    def cleanup_tmp(self, project_id: str) -> None: ...


class LocalStorageService:
    """Manages local per-project output directories under data_dir/outputs."""

    def __init__(self, outputs_dir: Path) -> None:
        self.outputs_dir = outputs_dir
        self.outputs_dir.mkdir(parents=True, exist_ok=True)

    def project_dir(self, project_id: str) -> Path:
        safe_id = Path(project_id).name
        return self.outputs_dir / safe_id

    def ensure_project_dir(self, project_id: str) -> Path:
        path = self.project_dir(project_id)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def project_tmp_dir(self, project_id: str) -> Path:
        tmp = self.ensure_project_dir(project_id) / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        return tmp

    def save_bytes(self, project_id: str, filename: str, data: bytes) -> Path:
        target = self.ensure_project_dir(project_id) / Path(filename).name
        target.write_bytes(data)
        return target

    def delete_project_dir(self, project_id: str) -> None:
        target = self.project_dir(project_id)
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)

    def cleanup_tmp(self, project_id: str) -> None:
        tmp = self.project_dir(project_id) / "tmp"
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)

    # --- v2.0 Factory storage helpers ---

    def channel_dir(self, channel_id: str) -> Path:
        safe_id = Path(channel_id).name
        path = self.outputs_dir / "_channels" / safe_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def channel_assets_dir(self, channel_id: str) -> Path:
        path = self.channel_dir(channel_id) / "assets"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def episode_dir(self, episode_id: str) -> Path:
        """Alias of project_dir so migrated projects reuse existing artifacts without copying."""
        return self.ensure_project_dir(episode_id)

    def episode_delivery_dir(
        self,
        channel_slug: str,
        episode_id: str,
        custom_dir: str | Path | None = None,
    ) -> Path:
        safe_slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in (channel_slug or "channel")).strip("-") or "channel"
        safe_ep = Path(episode_id).name
        base = Path(custom_dir) if custom_dir else (self.outputs_dir / "_deliveries")
        path = base / safe_slug / safe_ep
        path.mkdir(parents=True, exist_ok=True)
        return path
