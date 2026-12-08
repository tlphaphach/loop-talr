from __future__ import annotations

import hashlib
import inspect
import json
import logging
import os
import platform
import shutil
import sys
import tarfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from backend.core.errors import AppError

logger = logging.getLogger("looptalr.llm.downloads")

GITHUB_RELEASES_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases"
CHUNK_SIZE_BYTES = 256 * 1024
PROGRESS_INTERVAL_SEC = 0.25


def _download_failed(message_en: str, message_vi: str, *, details: Any = None) -> AppError:
    return AppError(
        error_code="LLM_DOWNLOAD_FAILED",
        status_code=503,
        message_en=message_en,
        message_vi=message_vi,
        suggestion_en=(
            "Connect to the internet once to download the built-in AI engine, "
            "or switch to Paste Pre-written Story mode."
        ),
        suggestion_vi=(
            "Hãy kết nối internet một lần để tải bộ chạy AI tích hợp, "
            "hoặc chuyển sang chế độ Dán Truyện Có Sẵn."
        ),
        details=details,
    )


def get_runtime_asset_candidates(
    system: str | None = None,
    machine: str | None = None,
) -> list[str]:
    """Return ordered llama.cpp release asset variant tokens for the current OS/arch."""
    sys_name = (system or sys.platform).lower()
    arch = (machine or platform.machine()).lower()

    if sys_name.startswith("win"):
        if arch in ("arm64", "aarch64"):
            return ["bin-win-cpu-arm64", "bin-win-cpu-x64"]
        return ["bin-win-vulkan-x64", "bin-win-cpu-x64"]

    if sys_name == "darwin":
        if arch in ("arm64", "aarch64"):
            return ["bin-macos-arm64"]
        return ["bin-macos-x64"]

    return ["bin-ubuntu-x64"]


async def resolve_llama_release_asset(
    release_tag: str,
    variant_token: str,
    client: httpx.AsyncClient,
) -> dict[str, Any]:
    """Resolve the matching llama.cpp release archive URL and metadata from GitHub Releases."""
    url = (
        f"{GITHUB_RELEASES_API}?per_page=15"
        if release_tag == "latest"
        else f"{GITHUB_RELEASES_API}/tags/{release_tag}"
    )
    try:
        resp = await client.get(
            url,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "LoopTalr"},
        )
        resp.raise_for_status()
        payload = resp.json()
    except httpx.HTTPError as exc:
        logger.warning("Failed to query llama.cpp release %s: %s", release_tag, exc)
        raise _download_failed(
            "Unable to reach GitHub to download the built-in AI engine.",
            "Không thể kết nối GitHub để tải bộ chạy AI tích hợp.",
            details={"url": url, "error": str(exc)},
        ) from exc

    releases = payload if isinstance(payload, list) else [payload]
    excluded = ("cudart", "xcframework", "sycl")

    for release_data in releases:
        if not isinstance(release_data, dict) or release_data.get("draft"):
            continue
        tag_name = str(release_data.get("tag_name") or release_tag)
        assets = release_data.get("assets") or []

        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "")
            lower_name = name.lower()
            if variant_token not in lower_name:
                continue
            if not (lower_name.endswith(".zip") or lower_name.endswith(".tar.gz") or lower_name.endswith(".tgz")):
                continue
            if any(bad in lower_name for bad in excluded):
                continue

            digest = str(asset.get("digest") or "")
            sha256 = digest.split("sha256:", 1)[1].strip() if digest.startswith("sha256:") else None
            return {
                "tag": tag_name,
                "name": name,
                "url": str(asset.get("browser_download_url") or ""),
                "size": int(asset.get("size") or 0),
                "sha256": sha256,
            }

    raise _download_failed(
        f"No compatible AI engine package ({variant_token}) found in llama.cpp releases.",
        f"Không tìm thấy gói bộ chạy AI phù hợp ({variant_token}) trong các bản phát hành llama.cpp.",
        details={"release_tag": release_tag, "variant": variant_token},
    )


async def _emit_progress(
    callback: Callable[[int, int], Any] | None,
    downloaded: int,
    total: int,
) -> None:
    if callback is None:
        return
    result = callback(downloaded, total)
    if inspect.isawaitable(result):
        await result


def _compute_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def download_file_resumable(
    url: str,
    dest_path: Path,
    *,
    client: httpx.AsyncClient,
    on_progress: Callable[[int, int], Any] | None = None,
    expected_sha256: str | None = None,
) -> Path:
    """Download a file to `<dest_path>.part` with HTTP Range resume and atomic rename."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_path.with_name(f"{dest_path.name}.part")

    for attempt in range(2):
        existing_size = part_path.stat().st_size if part_path.exists() else 0
        headers = {"User-Agent": "LoopTalr"}
        if existing_size > 0:
            headers["Range"] = f"bytes={existing_size}-"

        try:
            async with client.stream("GET", url, headers=headers, follow_redirects=True) as resp:
                if resp.status_code == 416 and existing_size > 0 and attempt == 0:
                    part_path.unlink(missing_ok=True)
                    continue
                resp.raise_for_status()

                is_resumed = resp.status_code == 206 and existing_size > 0
                mode = "ab" if is_resumed else "wb"
                downloaded = existing_size if is_resumed else 0

                content_length = int(resp.headers.get("content-length") or 0)
                total = (existing_size + content_length) if is_resumed and content_length > 0 else content_length
                if total == 0 and "content-range" in resp.headers:
                    try:
                        total = int(resp.headers["content-range"].split("/")[-1])
                    except (ValueError, IndexError):
                        total = 0

                last_emit = time.monotonic()
                await _emit_progress(on_progress, downloaded, total)

                with part_path.open(mode) as fh:
                    async for chunk in resp.aiter_bytes(CHUNK_SIZE_BYTES):
                        if not chunk:
                            continue
                        fh.write(chunk)
                        downloaded += len(chunk)
                        now = time.monotonic()
                        if now - last_emit >= PROGRESS_INTERVAL_SEC:
                            last_emit = now
                            await _emit_progress(on_progress, downloaded, total)

                await _emit_progress(on_progress, downloaded, total or downloaded)
                break
        except httpx.HTTPError as exc:
            logger.warning("Download failed for %s: %s", url, exc)
            raise _download_failed(
                f"Failed to download {dest_path.name}. Check your internet connection and try again.",
                f"Không thể tải {dest_path.name}. Hãy kiểm tra kết nối mạng và thử lại.",
                details={"url": url, "error": str(exc)},
            ) from exc

    if expected_sha256:
        actual = _compute_sha256(part_path)
        if actual.lower() != expected_sha256.lower():
            part_path.unlink(missing_ok=True)
            raise _download_failed(
                f"Downloaded file {dest_path.name} failed integrity verification.",
                f"Tệp {dest_path.name} tải về bị lỗi kiểm tra toàn vẹn.",
                details={"expected": expected_sha256, "actual": actual},
            )

    os.replace(part_path, dest_path)
    return dest_path


def _is_within_directory(base_dir: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(base_dir.resolve())
        return True
    except ValueError:
        return False


def extract_llama_archive(
    archive_path: Path,
    target_dir: Path,
    *,
    release_tag: str,
    variant: str,
) -> Path:
    """Extract a llama.cpp archive into target_dir atomically and write manifest.json."""
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = target_dir.with_name(f"{target_dir.name}.staging")
    if staging_dir.exists():
        shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)

    lower_name = archive_path.name.lower()
    try:
        if lower_name.endswith(".zip"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                for member in zf.infolist():
                    dest = staging_dir / member.filename
                    if not _is_within_directory(staging_dir, dest):
                        raise ValueError(f"Unsafe zip path: {member.filename}")
                zf.extractall(staging_dir)
        elif lower_name.endswith(".tar.gz") or lower_name.endswith(".tgz"):
            with tarfile.open(archive_path, "r:gz") as tf:
                for member in tf.getmembers():
                    dest = staging_dir / member.name
                    if not _is_within_directory(staging_dir, dest):
                        raise ValueError(f"Unsafe tar path: {member.name}")
                tf.extractall(staging_dir, filter="data")
        else:
            raise ValueError(f"Unsupported archive format: {archive_path.name}")
    except Exception as exc:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise _download_failed(
            f"Failed to extract AI engine archive {archive_path.name}.",
            f"Không thể giải nén bộ chạy AI {archive_path.name}.",
            details={"archive": str(archive_path), "error": str(exc)},
        ) from exc

    binary_names = ("llama-server.exe", "llama-server")
    found_binary: Path | None = None
    for candidate_name in binary_names:
        matches = list(staging_dir.rglob(candidate_name))
        if matches:
            found_binary = matches[0]
            break

    if found_binary is None or not found_binary.is_file():
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise _download_failed(
            "Downloaded AI engine archive does not contain llama-server.",
            "Gói bộ chạy AI tải về không chứa tệp llama-server.",
            details={"archive": str(archive_path)},
        )

    if sys.platform != "win32":
        for exe in staging_dir.rglob("*"):
            if exe.is_file() and (exe.name == "llama-server" or exe.suffix in (".dylib", ".so")):
                try:
                    os.chmod(exe, 0o755)
                except OSError:
                    pass

    binary_relpath = found_binary.relative_to(staging_dir).as_posix()
    manifest = {
        "release_tag": release_tag,
        "variant": variant,
        "binary_relpath": binary_relpath,
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    (staging_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    backup_dir = target_dir.with_name(f"{target_dir.name}.old")
    if backup_dir.exists():
        shutil.rmtree(backup_dir, ignore_errors=True)
    if target_dir.exists():
        os.replace(target_dir, backup_dir)
    os.replace(staging_dir, target_dir)
    if backup_dir.exists():
        shutil.rmtree(backup_dir, ignore_errors=True)

    return target_dir / binary_relpath
