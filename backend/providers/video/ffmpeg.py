from __future__ import annotations

import asyncio
import json
import math
import re
import shutil
import subprocess
import time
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

    def _run_ffmpeg_sync(self, cmd: list[str], error_code: str = "VIDEO_RENDER_FAILED") -> None:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            tail = (proc.stderr or "").strip()[-400:]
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
    ) -> None:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert proc.stdout is not None
        state: dict[str, str] = {}
        last_emit = 0.0

        for raw_line in proc.stdout:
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

        stderr_output = proc.stderr.read() if proc.stderr else ""
        returncode = proc.wait()
        if returncode != 0:
            tail = stderr_output.strip()[-400:]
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
    ) -> RenderResult:
        started_perf = time.perf_counter()
        ffmpeg = self._require_ffmpeg()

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
        else:
            target_w, target_h = meta.width, meta.height
            used_preframe = (
                meta.codec.lower() not in {"h264", "avc1"}
                or bg_path.suffix.lower() not in {".mp4", ".mov", ".m4v"}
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

        loop_source = bg_path
        if used_preframe:
            if on_progress:
                on_progress(
                    "preframing",
                    20.0,
                    f"Pre-framing clip safely to {target_resolution} (no cropping)...",
                    f"Đang căn chỉnh khung hình an toàn {target_resolution} (không cắt xén)...",
                    {
                        "preset": preset,
                        "source_resolution": f"{meta.width}x{meta.height}",
                        "target_resolution": target_resolution,
                        "loop_count": loop_count,
                        "used_preframe": True,
                    },
                )

            preframed_path = tmp_dir / f"preframed_{preset}.mp4"
            preframe_cmd = [
                ffmpeg,
                "-y",
                "-i",
                str(bg_path),
                "-vf",
                self._build_safe_contain_filter(target_w, target_h),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-an",
                "-movflags",
                "+faststart",
                str(preframed_path),
            ]
            await asyncio.to_thread(self._run_ffmpeg_sync, preframe_cmd)
            loop_source = preframed_path

            if on_progress:
                on_progress(
                    "preframing",
                    42.0,
                    f"Safe frame prepared ({target_resolution}). Starting stream-copy loop...",
                    f"Đã chuẩn bị xong khung hình an toàn ({target_resolution}). Bắt đầu ghép vòng lặp...",
                    {
                        "preset": preset,
                        "target_resolution": target_resolution,
                        "loop_count": loop_count,
                        "used_preframe": True,
                    },
                )
        else:
            if on_progress:
                on_progress(
                    "preframing",
                    42.0,
                    f"Keep Original selected ({target_resolution}) — skipping re-encode...",
                    f"Đã chọn Giữ Nguyên Gốc ({target_resolution}) — bỏ qua mã hóa lại...",
                    {
                        "preset": preset,
                        "target_resolution": target_resolution,
                        "loop_count": loop_count,
                        "used_preframe": False,
                    },
                )

        loop_cmd = [
            ffmpeg,
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(loop_source),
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
            str(output_path),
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

        out_meta = await asyncio.to_thread(self.probe, output_path, False)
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
