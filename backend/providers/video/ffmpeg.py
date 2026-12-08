from __future__ import annotations

import asyncio
import json
import math
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from backend.core.errors import AppError
from backend.providers.video.base import ExportPreset, ProgressCallback, RenderResult, VideoMetadata

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_STREAM_RE = re.compile(
    r"Stream\s+#\d+:\d+[^:]*:\s*Video:\s*([^,\s]+).*?,\s*(\d+)x(\d+)",
    re.DOTALL,
)
_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*fps")
_AUDIO_STREAM_RE = re.compile(r"Stream\s+#\d+:\d+[^:]*:\s*Audio:")

_PRESET_TARGETS: dict[ExportPreset, tuple[int, int]] = {
    "youtube_16_9": (1920, 1080),
    "tiktok_9_16": (1080, 1920),
}


def _resolve_ffmpeg(explicit: str | None = None) -> str | None:
    if explicit and Path(explicit).exists():
        return explicit
    which_ffmpeg = shutil.which("ffmpeg")
    if which_ffmpeg:
        return which_ffmpeg
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _resolve_ffprobe(ffmpeg_path: str | None) -> str | None:
    which_probe = shutil.which("ffprobe")
    if which_probe:
        return which_probe
    if ffmpeg_path:
        ffmpeg_p = Path(ffmpeg_path)
        for name in ("ffprobe.exe", "ffprobe"):
            candidate = ffmpeg_p.with_name(name)
            if candidate.exists():
                return str(candidate)
    return None


def _parse_rate(rate_str: str | None) -> float:
    if not rate_str:
        return 30.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            return round(num / den, 2) if den > 0 else 30.0
        except ValueError:
            return 30.0
    try:
        return round(float(rate_str), 2)
    except ValueError:
        return 30.0


def _popen_kwargs() -> dict[str, Any]:
    if sys.platform == "win32":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}
    return {}


def _drain_stream(stream: Any, buf: deque[str]) -> None:
    if stream is None:
        return
    try:
        for line in stream:
            buf.append(line.rstrip("\r\n"))
    except Exception:
        pass


def _terminate_process(proc: subprocess.Popen[Any]) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=2.0)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=2.0)
        except Exception:
            pass


def _invalid_video_error(detail: str) -> AppError:
    return AppError(
        error_code="INVALID_VIDEO",
        status_code=422,
        message_en=f"The video file is invalid or unsupported ({detail}).",
        message_vi=f"Tệp video không hợp lệ hoặc không được hỗ trợ ({detail}).",
        suggestion_en="Upload a valid .mp4, .mov, .mkv, or .webm file with a video stream.",
        suggestion_vi="Hãy tải lên tệp .mp4, .mov, .mkv hoặc .webm hợp lệ có luồng hình ảnh.",
    )


class FFmpegVideoComposer:
    """FFmpeg video prober & 2-step pre-frame + stream-copy loop renderer (NFR-3)."""

    def __init__(self, ffmpeg_path: str | None = None) -> None:
        self.ffmpeg_path = _resolve_ffmpeg(ffmpeg_path)
        self.ffprobe_path = _resolve_ffprobe(self.ffmpeg_path)
        self._probe_cache: dict[tuple[str, int, int], VideoMetadata] = {}

    def _require_ffmpeg(self) -> str:
        if not self.ffmpeg_path:
            raise AppError(
                error_code="FFMPEG_MISSING",
                status_code=500,
                message_en="FFmpeg binary was not found on this system.",
                message_vi="Không tìm thấy trình xử lý video FFmpeg trên hệ thống.",
                suggestion_en="Install FFmpeg or ensure imageio-ffmpeg is available.",
                suggestion_vi="Hãy cài đặt FFmpeg hoặc kiểm tra gói imageio-ffmpeg.",
            )
        return self.ffmpeg_path

    def probe(self, video_path: Path, use_cache: bool = False) -> VideoMetadata:
        if not video_path.exists() or not video_path.is_file():
            raise _invalid_video_error("file not found")

        stat = video_path.stat()
        cache_key = (str(video_path.resolve()), stat.st_size, int(stat.st_mtime_ns))
        if use_cache and cache_key in self._probe_cache:
            return self._probe_cache[cache_key]

        if self.ffprobe_path:
            meta = self._probe_with_ffprobe(video_path, stat.st_size)
        else:
            meta = self._probe_with_ffmpeg(video_path, stat.st_size)

        if meta.width <= 0 or meta.height <= 0 or meta.duration_sec <= 0:
            raise _invalid_video_error("missing video dimensions or duration")

        if use_cache:
            self._probe_cache[cache_key] = meta
        return meta

    def _probe_with_ffprobe(self, video_path: Path, file_size: int) -> VideoMetadata:
        assert self.ffprobe_path is not None
        proc = subprocess.run(
            [
                self.ffprobe_path,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_popen_kwargs(),
        )
        if proc.returncode != 0:
            raise _invalid_video_error("ffprobe failed")
        try:
            payload = json.loads(proc.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise _invalid_video_error("invalid ffprobe output") from exc

        streams = payload.get("streams", [])
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        if not video_stream:
            raise _invalid_video_error("no video stream")
        has_audio = any(s.get("codec_type") == "audio" for s in streams)

        width = int(video_stream.get("width") or 0)
        height = int(video_stream.get("height") or 0)
        codec = str(video_stream.get("codec_name") or "unknown")
        fps = _parse_rate(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate"))
        fmt_duration = payload.get("format", {}).get("duration") or video_stream.get("duration") or 0
        try:
            duration_sec = round(float(fmt_duration), 3)
        except (TypeError, ValueError):
            duration_sec = 0.0

        return VideoMetadata(
            width=width,
            height=height,
            duration_sec=duration_sec,
            fps=fps,
            codec=codec,
            has_audio=has_audio,
            file_size_bytes=file_size,
        )

    def _probe_with_ffmpeg(self, video_path: Path, file_size: int) -> VideoMetadata:
        ffmpeg = self._require_ffmpeg()
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(video_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_popen_kwargs(),
        )
        stderr = proc.stderr or ""
        video_match = _VIDEO_STREAM_RE.search(stderr)
        if not video_match:
            raise _invalid_video_error("no video stream")

        codec = video_match.group(1).strip().lower()
        width = int(video_match.group(2))
        height = int(video_match.group(3))

        dur_match = _DURATION_RE.search(stderr)
        if not dur_match:
            raise _invalid_video_error("unknown duration")
        hours = int(dur_match.group(1))
        minutes = int(dur_match.group(2))
        seconds = float(dur_match.group(3))
        duration_sec = round(hours * 3600 + minutes * 60 + seconds, 3)

        fps_match = _FPS_RE.search(stderr[video_match.start() :])
        fps = round(float(fps_match.group(1)), 2) if fps_match else 30.0
        has_audio = bool(_AUDIO_STREAM_RE.search(stderr))

        return VideoMetadata(
            width=width,
            height=height,
            duration_sec=duration_sec,
            fps=fps,
            codec=codec,
            has_audio=has_audio,
            file_size_bytes=file_size,
        )

    def _build_safe_contain_filter(self, target_w: int, target_h: int) -> str:
        return (
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,"
            "setsar=1"
        )

    def _run_ffmpeg_sync(
        self,
        cmd: list[str],
        error_code: str = "VIDEO_RENDER_FAILED",
        cancel_event: threading.Event | None = None,
    ) -> None:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_popen_kwargs(),
        )
        stderr_lines: deque[str] = deque(maxlen=200)
        stderr_thread = threading.Thread(
            target=_drain_stream,
            args=(proc.stderr, stderr_lines),
            daemon=True,
        )
        stderr_thread.start()

        try:
            while True:
                if cancel_event and cancel_event.is_set():
                    _terminate_process(proc)
                    raise asyncio.CancelledError("Video processing cancelled")
                ret = proc.poll()
                if ret is not None:
                    break
                time.sleep(0.1)
        finally:
            stderr_thread.join(timeout=2.0)

        if ret != 0:
            tail = "\n".join(stderr_lines).strip()[-400:]
            raise AppError(
                error_code=error_code,
                status_code=500,
                message_en=f"FFmpeg failed during video processing: {tail}",
                message_vi=f"FFmpeg gặp lỗi khi xử lý video: {tail}",
                suggestion_en="Verify the background video and audio files are valid and retry.",
                suggestion_vi="Hãy kiểm tra tệp video nền và âm thanh rồi thử lại.",
            )

    def _run_loop_with_progress_sync(
        self,
        cmd: list[str],
        audio_duration_sec: float,
        loop_count: int,
        preset: ExportPreset,
        target_resolution: str,
        used_preframe: bool,
        emit_progress: ProgressCallback | None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **_popen_kwargs(),
        )
        assert proc.stdout is not None
        stderr_lines: deque[str] = deque(maxlen=200)
        stderr_thread = threading.Thread(
            target=_drain_stream,
            args=(proc.stderr, stderr_lines),
            daemon=True,
        )
        stderr_thread.start()

        stop_watcher = threading.Event()

        def _watch_cancel() -> None:
            while not stop_watcher.is_set():
                if cancel_event and cancel_event.is_set():
                    _terminate_process(proc)
                    return
                stop_watcher.wait(0.1)

        watcher_thread = threading.Thread(target=_watch_cancel, daemon=True)
        watcher_thread.start()

        state: dict[str, str] = {}
        last_emit = 0.0

        try:
            for raw_line in proc.stdout:
                if cancel_event and cancel_event.is_set():
                    _terminate_process(proc)
                    raise asyncio.CancelledError("Video render cancelled")
                line = raw_line.strip()
                if "=" not in line:
                    continue
                key, val = line.split("=", 1)
                state[key] = val
                if key == "progress":
                    out_time_sec = 0.0
                    if "out_time_us" in state and state["out_time_us"].isdigit():
                        out_time_sec = int(state["out_time_us"]) / 1_000_000.0
                    elif "out_time_ms" in state and state["out_time_ms"].isdigit():
                        out_time_sec = int(state["out_time_ms"]) / 1_000_000.0

                    now = time.monotonic()
                    if emit_progress and (val == "end" or (now - last_emit) >= 0.2):
                        last_emit = now
                        ratio = min(1.0, out_time_sec / max(0.1, audio_duration_sec))
                        pct = 45.0 + ratio * 47.0
                        emit_progress(
                            "rendering_video",
                            round(pct, 1),
                            f"Looping background & merging narration ({int(round(ratio * 100))}%)",
                            f"Đang lặp video nền & ghép thuyết minh ({int(round(ratio * 100))}%)",
                            {
                                "ffmpeg_speed": state.get("speed", "-"),
                                "ffmpeg_fps": state.get("fps", "-"),
                                "out_time_sec": round(out_time_sec, 2),
                                "loop_count": loop_count,
                                "preset": preset,
                                "target_resolution": target_resolution,
                                "used_preframe": used_preframe,
                            },
                        )

            returncode = proc.wait()
        finally:
            stop_watcher.set()
            watcher_thread.join(timeout=2.0)
            stderr_thread.join(timeout=2.0)

        if cancel_event and cancel_event.is_set():
            raise asyncio.CancelledError("Video render cancelled")

        if returncode != 0:
            tail = "\n".join(stderr_lines).strip()[-400:]
            raise AppError(
                error_code="VIDEO_RENDER_FAILED",
                status_code=500,
                message_en=f"FFmpeg failed while rendering final MP4: {tail}",
                message_vi=f"FFmpeg gặp lỗi khi xuất tệp MP4 cuối cùng: {tail}",
                suggestion_en="Check available disk space and background video format.",
                suggestion_vi="Hãy kiểm tra dung lượng ổ đĩa trống và định dạng video nền.",
            )

    async def render(
        self,
        bg_path: Path,
        audio_path: Path,
        output_path: Path,
        tmp_dir: Path,
        preset: ExportPreset,
        audio_duration_sec: float,
        on_progress: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> RenderResult:
        started_perf = time.perf_counter()
        ffmpeg = self._require_ffmpeg()

        if cancel_event and cancel_event.is_set():
            raise asyncio.CancelledError("Video render cancelled")

        if not audio_path.exists() or not audio_path.is_file():
            raise AppError(
                error_code="AUDIO_NOT_FOUND",
                status_code=404,
                message_en="Narration audio file was not found.",
                message_vi="Không tìm thấy tệp âm thanh thuyết minh.",
                suggestion_en="Generate the narration in Step 2 before rendering.",
                suggestion_vi="Hãy tạo giọng đọc ở Bước 2 trước khi xuất video.",
            )

        meta = await asyncio.to_thread(self.probe, bg_path, False)
        loop_count = max(1, math.ceil(max(0.1, audio_duration_sec) / max(0.1, meta.duration_sec)))

        if preset in _PRESET_TARGETS:
            target_w, target_h = _PRESET_TARGETS[preset]
            used_preframe = True
            vf_expr = self._build_safe_contain_filter(target_w, target_h)
        else:
            target_w = meta.width - (meta.width % 2)
            target_h = meta.height - (meta.height % 2)
            target_w = max(2, target_w)
            target_h = max(2, target_h)
            used_preframe = False
            vf_expr = (
                f"scale={target_w}:{target_h},"
                "setsar=1"
            )

        target_resolution = f"{target_w}x{target_h}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        loop = asyncio.get_running_loop()

        def _thread_progress(
            stage: str,
            progress: float,
            msg_en: str,
            msg_vi: str,
            tech: dict[str, Any] | None,
        ) -> None:
            if on_progress:
                loop.call_soon_threadsafe(on_progress, stage, progress, msg_en, msg_vi, tech)

        if on_progress:
            on_progress(
                "preframing",
                20.0,
                f"Preparing seamless zero-B-frame loop clip ({target_resolution})...",
                f"Đang chuẩn bị đoạn lặp mượt ({target_resolution})...",
                {
                    "preset": preset,
                    "source_resolution": f"{meta.width}x{meta.height}",
                    "target_resolution": target_resolution,
                    "loop_count": loop_count,
                    "used_preframe": used_preframe,
                },
            )

        mezzanine_path = tmp_dir / f"mezzanine_{preset}.mp4"
        gop_size = str(max(15, int(round(meta.fps or 30))))
        preframe_cmd = [
            ffmpeg,
            "-y",
            "-loglevel",
            "warning",
            "-i",
            str(bg_path),
            "-vf",
            vf_expr,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-bf",
            "0",
            "-flags",
            "+cgop",
            "-g",
            gop_size,
            "-an",
            "-movflags",
            "+faststart",
            str(mezzanine_path),
        ]
        await asyncio.to_thread(self._run_ffmpeg_sync, preframe_cmd, "VIDEO_RENDER_FAILED", cancel_event)

        if on_progress:
            on_progress(
                "preframing",
                42.0,
                f"Seamless loop clip ready ({target_resolution}). Starting stream-copy loop...",
                f"Đã chuẩn bị xong đoạn lặp mượt ({target_resolution}). Bắt đầu ghép vòng lặp...",
                {
                    "preset": preset,
                    "target_resolution": target_resolution,
                    "loop_count": loop_count,
                    "used_preframe": used_preframe,
                },
            )

        concat_list = tmp_dir / "loop_concat.txt"
        escaped_mezzanine = str(mezzanine_path.resolve()).replace("\\", "/").replace("'", "'\\''")
        concat_lines = "\n".join(f"file '{escaped_mezzanine}'" for _ in range(loop_count + 1)) + "\n"
        concat_list.write_text(concat_lines, encoding="utf-8")

        tmp_output_path = tmp_dir / "output.tmp.mp4"
        loop_cmd = [
            ffmpeg,
            "-y",
            "-loglevel",
            "warning",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-t",
            f"{max(0.1, audio_duration_sec):.3f}",
            "-shortest",
            "-movflags",
            "+faststart",
            "-progress",
            "pipe:1",
            "-nostats",
            str(tmp_output_path),
        ]

        await asyncio.to_thread(
            self._run_loop_with_progress_sync,
            loop_cmd,
            audio_duration_sec,
            loop_count,
            preset,
            target_resolution,
            used_preframe,
            _thread_progress,
            cancel_event,
        )

        if on_progress:
            on_progress(
                "verifying_output",
                95.0,
                "Verifying output MP4 dimensions and playback...",
                "Đang kiểm tra kích thước và chất lượng tệp MP4...",
                {
                    "preset": preset,
                    "target_resolution": target_resolution,
                    "loop_count": loop_count,
                },
            )

        out_meta = await asyncio.to_thread(self.probe, tmp_output_path, False)
        if preset in _PRESET_TARGETS:
            exp_w, exp_h = _PRESET_TARGETS[preset]
            if out_meta.width != exp_w or out_meta.height != exp_h:
                raise AppError(
                    error_code="RENDER_VERIFICATION_FAILED",
                    status_code=500,
                    message_en=(
                        f"Output resolution {out_meta.width}x{out_meta.height} "
                        f"did not match expected {exp_w}x{exp_h}."
                    ),
                    message_vi=(
                        f"Độ phân giải đầu ra {out_meta.width}x{out_meta.height} "
                        f"không khớp với {exp_w}x{exp_h}."
                    ),
                )

        tmp_output_path.replace(output_path)

        duration_ms = int((time.perf_counter() - started_perf) * 1000)
        return RenderResult(
            output_path=str(output_path),
            duration_sec=out_meta.duration_sec,
            width=out_meta.width,
            height=out_meta.height,
            preset=preset,
            file_size_bytes=out_meta.file_size_bytes,
            loop_count=loop_count,
            used_preframe=used_preframe,
            duration_ms=duration_ms,
        )
