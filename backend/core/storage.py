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
