from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

import httpx
import psutil

from backend.core.errors import AppError

RAM_WARN_MB = 1536.0
RAM_CRIT_MB = 512.0
DISK_WARN_MB = 4096.0
DISK_CRIT_MB = 2048.0
OLLAMA_CACHE_TTL_SEC = 15.0


class HealthService:
    """Fast (<200 ms) system health & pre-flight resource guardrails."""

    def __init__(
        self,
        outputs_dir: Path,
        ollama_base_url: str,
        ollama_model: str,
        managed_llm: Any = None,
    ) -> None:
        self.outputs_dir = outputs_dir
        self.ollama_base_url = ollama_base_url.rstrip("/")
        self.ollama_model = ollama_model
        self.managed_llm = managed_llm
        self._ffmpeg_path: str | None = None
        self._ffmpeg_checked = False
        self._ollama_cache: dict[str, Any] | None = None
        self._ollama_checked_at = 0.0

    def _get_ffmpeg_path(self) -> str | None:
        if self._ffmpeg_checked:
            return self._ffmpeg_path
        path = shutil.which("ffmpeg")
        if not path:
            try:
                import imageio_ffmpeg

                path = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception:
                path = None
        self._ffmpeg_path = path
        self._ffmpeg_checked = True
        return path

    async def _check_ollama(self) -> dict[str, Any]:
        now = time.monotonic()
        if self._ollama_cache is not None and (now - self._ollama_checked_at) < OLLAMA_CACHE_TTL_SEC:
            return self._ollama_cache

        result: dict[str, Any] = {
            "running": False,
            "model_ready": False,
            "model": self.ollama_model,
        }
        try:
            async with httpx.AsyncClient(timeout=0.1) as client:
                resp = await client.get(f"{self.ollama_base_url}/api/tags")
                if resp.status_code == 200:
                    result["running"] = True
                    models = resp.json().get("models", [])
                    names = {m.get("name", "") for m in models if isinstance(m, dict)}
                    base_target = self.ollama_model.split(":")[0]
                    result["model_ready"] = (
                        self.ollama_model in names
                        or any(n == self.ollama_model or n.startswith(f"{base_target}:") for n in names)
                    )
        except Exception:
            pass

        self._ollama_cache = result
        self._ollama_checked_at = now
        return result

    def get_resource_snapshot(self) -> dict[str, float]:
        vm = psutil.virtual_memory()
        ram_available_mb = round(vm.available / (1024 * 1024), 1)
        ram_total_mb = round(vm.total / (1024 * 1024), 1)

        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        du = psutil.disk_usage(str(self.outputs_dir))
        disk_free_mb = round(du.free / (1024 * 1024), 1)
        disk_total_mb = round(du.total / (1024 * 1024), 1)

        return {
            "ram_available_mb": ram_available_mb,
            "ram_total_mb": ram_total_mb,
            "disk_free_mb": disk_free_mb,
            "disk_total_mb": disk_total_mb,
        }

    def check_preflight_resources(self, estimated_output_mb: float = 0.0) -> None:
        snap = self.get_resource_snapshot()
        min_disk_mb = max(DISK_CRIT_MB, estimated_output_mb * 1.5)
        if snap["ram_available_mb"] < 500.0:
            raise AppError(
                error_code="RESOURCE_LOW",
                status_code=507,
                message_en=f"Available RAM is critically low ({snap['ram_available_mb']:.0f} MB < 500 MB).",
                message_vi=f"RAM khả dụng quá thấp ({snap['ram_available_mb']:.0f} MB < 500 MB).",
                suggestion_en="Close unused applications and try again.",
                suggestion_vi="Hãy đóng các ứng dụng không cần thiết và thử lại.",
                details=snap,
            )
        if snap["disk_free_mb"] < min_disk_mb:
            raise AppError(
                error_code="RESOURCE_LOW",
                status_code=507,
                message_en=f"Free disk space is too low ({snap['disk_free_mb']:.0f} MB < {min_disk_mb:.0f} MB).",
                message_vi=f"Dung lượng ổ đĩa trống quá thấp ({snap['disk_free_mb']:.0f} MB < {min_disk_mb:.0f} MB).",
                suggestion_en="Free up disk space before running this heavy task.",
                suggestion_vi="Hãy giải phóng dung lượng ổ đĩa trước khi chạy tác vụ này.",
                details=snap,
            )

    def get_llm_status(self, ollama: dict[str, Any]) -> dict[str, Any]:
        managed_status = (
            self.managed_llm.get_status()
            if self.managed_llm is not None and hasattr(self.managed_llm, "get_status")
            else {"runtime_ready": False, "model_ready": False}
        )
        if ollama["running"]:
            return {
                "llm_backend": "ollama",
                "llm_runtime_ready": True,
                "llm_model_ready": bool(ollama["model_ready"]),
                "llm_on_demand_supported": True,
            }
        return {
            "llm_backend": "managed",
            "llm_runtime_ready": bool(managed_status.get("runtime_ready", False)),
            "llm_model_ready": bool(managed_status.get("model_ready", False)),
            "llm_on_demand_supported": True,
        }

    async def get_health(self) -> dict[str, Any]:
        snap = self.get_resource_snapshot()
        ffmpeg_path = self._get_ffmpeg_path()
        ollama = await self._check_ollama()
        llm_status = self.get_llm_status(ollama)

        warnings: list[str] = []
        status = "ok"

        if snap["ram_available_mb"] < RAM_CRIT_MB:
            status = "error"
            warnings.append("ram_critical")
        elif snap["ram_available_mb"] < RAM_WARN_MB:
            status = "warning"
            warnings.append("ram_low")

        if snap["disk_free_mb"] < DISK_CRIT_MB:
            status = "error"
            warnings.append("disk_critical")
        elif snap["disk_free_mb"] < DISK_WARN_MB:
            if status == "ok":
                status = "warning"
            warnings.append("disk_low")

        if not ffmpeg_path:
            if status == "ok":
                status = "warning"
            warnings.append("ffmpeg_missing")

        return {
            "status": status,
            "ram_available_mb": snap["ram_available_mb"],
            "ram_total_mb": snap["ram_total_mb"],
            "disk_free_mb": snap["disk_free_mb"],
            "disk_total_mb": snap["disk_total_mb"],
            "ffmpeg_ready": ffmpeg_path is not None,
            "ffmpeg_path": ffmpeg_path,
            "ollama_running": ollama["running"],
            "ollama_model_ready": ollama["model_ready"],
            "ollama_model": ollama["model"],
            **llm_status,
            "warnings": warnings,
        }
