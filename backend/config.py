from __future__ import annotations

import os
import sys
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def get_bundle_root() -> Path:
    """Return bundle root (PyInstaller _MEIPASS when frozen, else repo root)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


REPO_ROOT = get_bundle_root()


def get_default_data_dir() -> Path:
    """Return OS-standard application data directory for LoopTalr."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "LoopTalr"
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "LoopTalr"
        return Path.home() / "AppData" / "Local" / "LoopTalr"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        return Path(xdg_data) / "LoopTalr"
    return Path.home() / ".local" / "share" / "LoopTalr"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOOPTALR_", extra="ignore")

    data_dir: Path = Field(default_factory=get_default_data_dir)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    llm_backend: str = "auto"
    llama_cpp_release: str = "latest"
    llama_model_name: str = "gemma-4-e4b"
    llama_model_filename: str = "gemma-4-E4B-it-Q4_K_M.gguf"
    llama_model_url: str = (
        "https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF/resolve/main/"
        "gemma-4-E4B-it-Q4_K_M.gguf"
    )
    llama_idle_timeout_sec: int = 300
    whisper_model: str = "base"
    max_story_words: int = 0
    host: str = "127.0.0.1"
    port: int = 8000

    @property
    def db_path(self) -> Path:
        return self.data_dir / "looptalr.db"

    @property
    def outputs_dir(self) -> Path:
        return self.data_dir / "outputs"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def bin_dir(self) -> Path:
        return self.data_dir / "bin"

    @property
    def assets_dir(self) -> Path:
        return REPO_ROOT / "assets"

    @property
    def frontend_dist_dir(self) -> Path:
        return REPO_ROOT / "frontend" / "dist"
