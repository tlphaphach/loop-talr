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
from backend.providers.video.template_overlay import (
    render_channel_overlay_png,
    render_static_stickers_png,
    render_subscribe_animation,
    render_thumbnail_images,
)
from backend.schemas import VideoTemplateConfig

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

    def probe_audio_duration(self, audio_path: Path) -> float:
        if not audio_path.exists() or not audio_path.is_file():
            raise AppError(
                error_code="AUDIO_NOT_FOUND",
                status_code=404,
                message_en="Audio file was not found.",
                message_vi="Không tìm thấy tệp âm thanh.",
            )
        if self.ffprobe_path:
            proc = subprocess.run(
                [
                    self.ffprobe_path,
                    "-v",
                    "error",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(audio_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                **_popen_kwargs(),
            )
            if proc.returncode == 0:
                try:
                    payload = json.loads(proc.stdout or "{}")
                    streams = payload.get("streams", [])
                    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
                    if not audio_stream:
                        raise _invalid_video_error("no audio stream")
                    dur = payload.get("format", {}).get("duration") or audio_stream.get("duration") or 0
                    val = round(float(dur), 3)
                    if val > 0:
                        return val
                except (json.JSONDecodeError, TypeError, ValueError):
                    pass

        ffmpeg = self._require_ffmpeg()
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(audio_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_popen_kwargs(),
        )
        stderr = proc.stderr or ""
        if not _AUDIO_STREAM_RE.search(stderr):
            raise AppError(
                error_code="INVALID_AUDIO",
                status_code=422,
                message_en="The uploaded file does not contain a valid audio stream.",
                message_vi="Tệp tải lên không chứa luồng âm thanh hợp lệ.",
                suggestion_en="Upload a valid .mp3, .wav, .m4a, .aac, .ogg, or .flac file.",
                suggestion_vi="Hãy tải lên tệp .mp3, .wav, .m4a, .aac, .ogg hoặc .flac hợp lệ.",
            )
        dur_match = _DURATION_RE.search(stderr)
        if dur_match:
            hours = int(dur_match.group(1))
            minutes = int(dur_match.group(2))
            seconds = float(dur_match.group(3))
            val = round(hours * 3600 + minutes * 60 + seconds, 3)
            if val > 0:
                return val
        return 1.0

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

    def _build_audio_mix_sync(
        self,
        *,
        ffmpeg: str,
        main_audio_path: Path,
        main_duration_sec: float,
        intro_audio_path: Path | None,
        effective_intro_sec: float,
        bgm_audio_path: Path | None,
        bgm_volume: int,
        bgm_start_mode: str,
        total_duration_sec: float,
        out_audio_path: Path,
        cancel_event: threading.Event | None,
    ) -> None:
        cmd: list[str] = [ffmpeg, "-y", "-loglevel", "warning"]
        filter_parts: list[str] = []

        # Input 0: main narration (always 100% volume)
        cmd.extend(["-i", str(main_audio_path)])
        next_idx = 1

        # Build [voice] at 100% loudness
        if effective_intro_sec > 0 and intro_audio_path and intro_audio_path.exists():
            intro_idx = next_idx
            next_idx += 1
            cmd.extend(["-i", str(intro_audio_path)])
            filter_parts.append(
                f"[{intro_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"apad,atrim=0:{effective_intro_sec:.3f}[intro_a]"
            )
            filter_parts.append(
                "[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[main_a]"
            )
            filter_parts.append("[intro_a][main_a]concat=n=2:v=0:a=1[voice]")
        elif effective_intro_sec > 0:
            delay_ms = max(0, int(round(effective_intro_sec * 1000)))
            filter_parts.append(
                f"[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"adelay={delay_ms}|{delay_ms}[voice]"
            )
        else:
            filter_parts.append(
                "[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[voice]"
            )

        # Optional BGM (1-50% volume, voice stays 100% via normalize=0)
        if bgm_audio_path and bgm_audio_path.exists():
            bgm_idx = next_idx
            cmd.extend(["-stream_loop", "-1", "-i", str(bgm_audio_path)])
            vol_linear = max(0.01, min(0.50, float(bgm_volume) / 100.0))
            bgm_chain = (
                f"[{bgm_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume={vol_linear:.3f}"
            )
            if bgm_start_mode == "after_intro" and effective_intro_sec > 0:
                delay_ms = max(0, int(round(effective_intro_sec * 1000)))
                bgm_chain += f",adelay={delay_ms}|{delay_ms}"
            fade_start = max(0.0, total_duration_sec - 1.0)
            bgm_chain += (
                f",atrim=0:{total_duration_sec:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=out:st={fade_start:.3f}:d=1.0[bgm]"
            )
            filter_parts.append(bgm_chain)
            filter_parts.append(
                "[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                "alimiter=limit=0.98[aout]"
            )
        else:
            filter_parts.append("[voice]anull[aout]")

        cmd.extend(
            [
                "-filter_complex",
                ";".join(filter_parts),
                "-map",
                "[aout]",
                "-t",
                f"{total_duration_sec:.3f}",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out_audio_path),
            ]
        )
        self._run_ffmpeg_sync(cmd, "AUDIO_MIX_FAILED", cancel_event)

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
        template_config: VideoTemplateConfig | None = None,
        assets_dir: Path | None = None,
        intro_audio_path: Path | None = None,
        intro_audio_duration_sec: float | None = None,
        bgm_audio_path: Path | None = None,
        thumbnail_path: Path | None = None,
        output_thumbnail_path: Path | None = None,
        stickers_dir: Path | None = None,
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

        tpl = template_config or VideoTemplateConfig()
        has_thumbnail = bool(thumbnail_path and thumbnail_path.exists() and thumbnail_path.is_file())
        has_intro_audio = bool(intro_audio_path and intro_audio_path.exists() and intro_audio_path.is_file())
        has_bgm = bool(bgm_audio_path and bgm_audio_path.exists() and bgm_audio_path.is_file())

        effective_intro_sec = 0.0
        if has_thumbnail and tpl.thumbnail_intro_enabled:
            req_intro = max(1.0, min(10.0, float(tpl.thumbnail_intro_sec)))
            if has_intro_audio and (intro_audio_duration_sec or 0.0) > req_intro:
                effective_intro_sec = round(math.ceil(float(intro_audio_duration_sec or 0.0) * 10.0) / 10.0, 2)
            else:
                effective_intro_sec = req_intro
        elif has_intro_audio:
            effective_intro_sec = round(max(0.5, float(intro_audio_duration_sec or 1.0)), 2)

        main_duration_sec = max(0.1, float(audio_duration_sec))
        total_duration_sec = round(effective_intro_sec + main_duration_sec, 3)

        meta = await asyncio.to_thread(self.probe, bg_path, False)
        clip_dur = min(meta.duration_sec, main_duration_sec) if meta.duration_sec > main_duration_sec else meta.duration_sec
        loop_count = max(1, math.ceil(main_duration_sec / max(0.1, clip_dur)))

        effective_preset: ExportPreset = "youtube_16_9" if (tpl.enabled or effective_intro_sec > 0) else preset
        if effective_preset in _PRESET_TARGETS:
            target_w, target_h = _PRESET_TARGETS[effective_preset]
            used_preframe = True
        else:
            target_w = meta.width - (meta.width % 2)
            target_h = meta.height - (meta.height % 2)
            target_w = max(2, target_w)
            target_h = max(2, target_h)
            used_preframe = False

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

        # Stage 1: Overlays & 1280x720 thumbnail export
        channel_png: Path | None = None
        sub_info: tuple[Path, int, int] | None = None
        intro_png: Path | None = None
        exported_thumb_path: str | None = None
        norm_fps = 30 if (tpl.enabled or effective_intro_sec > 0) else max(15, int(round(meta.fps or 30)))

        if tpl.enabled or has_thumbnail:
            if on_progress:
                on_progress(
                    "generating_overlays",
                    12.0,
                    "Preparing YouTube template overlays & thumbnail...",
                    "Đang tạo lớp phủ kênh YouTube & ảnh thumbnail...",
                    {"template_enabled": tpl.enabled, "has_thumbnail": has_thumbnail},
                )
            if has_thumbnail and thumbnail_path is not None:
                thumb_out = output_thumbnail_path or (output_path.parent / "thumbnail_1280x720.jpg")
                intro_png_candidate = (tmp_dir / "thumb_intro_1920x1080.png") if effective_intro_sec > 0 else None
                await asyncio.to_thread(
                    render_thumbnail_images,
                    thumbnail_path,
                    thumb_out,
                    intro_png_candidate,
                    tpl.thumbnail_fit_mode,
                    tpl.blur_strength,
                )
                exported_thumb_path = str(thumb_out)
                if intro_png_candidate and intro_png_candidate.exists():
                    intro_png = intro_png_candidate

            if tpl.enabled:
                if tpl.stickers:
                    channel_png = await asyncio.to_thread(
                        render_static_stickers_png,
                        tpl.stickers,
                        stickers_dir,
                        tmp_dir / "static_stickers.png",
                        assets_dir,
                        target_w,
                        target_h,
                    )
                elif tpl.channel_name.strip():
                    channel_png = await asyncio.to_thread(
                        render_channel_overlay_png,
                        tpl,
                        tmp_dir / "channel_overlay.png",
                        assets_dir,
                        target_w,
                        target_h,
                    )
                cycle_dur = clip_dur / max(1, round(clip_dur / 3.0))
                sub_info = await asyncio.to_thread(
                    render_subscribe_animation,
                    tpl,
                    tmp_dir,
                    assets_dir,
                    cycle_dur,
                    norm_fps,
                )

        # Stage 2: Audio timeline mixing (Voice always 100%, BGM 1-50%)
        final_audio_path = audio_path
        audio_needs_mix = effective_intro_sec > 0 or has_bgm
        if audio_needs_mix:
            if on_progress:
                on_progress(
                    "mixing_audio",
                    18.0,
                    "Mixing voice-over & background music...",
                    "Đang hòa âm giọng đọc và nhạc nền...",
                    {
                        "effective_intro_sec": effective_intro_sec,
                        "has_bgm": has_bgm,
                        "bgm_volume": tpl.bgm_volume if has_bgm else 0,
                    },
                )
            mixed_audio_path = tmp_dir / "mixed_audio.m4a"
            await asyncio.to_thread(
                self._build_audio_mix_sync,
                ffmpeg=ffmpeg,
                main_audio_path=audio_path,
                main_duration_sec=main_duration_sec,
                intro_audio_path=intro_audio_path if has_intro_audio else None,
                effective_intro_sec=effective_intro_sec,
                bgm_audio_path=bgm_audio_path if has_bgm else None,
                bgm_volume=tpl.bgm_volume,
                bgm_start_mode=tpl.bgm_start_mode,
                total_duration_sec=total_duration_sec,
                out_audio_path=mixed_audio_path,
                cancel_event=cancel_event,
            )
            final_audio_path = mixed_audio_path

        if on_progress:
            on_progress(
                "preframing",
                26.0,
                f"Preparing seamless zero-B-frame loop clip ({target_resolution})...",
                f"Đang chuẩn bị đoạn lặp mượt ({target_resolution})...",
                {
                    "preset": effective_preset,
                    "source_resolution": f"{meta.width}x{meta.height}",
                    "target_resolution": target_resolution,
                    "loop_count": loop_count,
                    "used_preframe": used_preframe,
                },
            )

        # Optional Stage 3A: Thumbnail Intro MP4 (matching stream params for seamless concat)
        thumb_intro_mp4: Path | None = None
        if effective_intro_sec > 0:
            thumb_intro_mp4 = tmp_dir / "thumb_intro.mp4"
            if intro_png and intro_png.exists():
                intro_cmd = [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "warning",
                    "-loop",
                    "1",
                    "-framerate",
                    str(norm_fps),
                    "-t",
                    f"{effective_intro_sec:.3f}",
                    "-i",
                    str(intro_png),
                    "-vf",
                    f"scale={target_w}:{target_h},setsar=1",
                ]
            else:
                intro_cmd = [
                    ffmpeg,
                    "-y",
                    "-loglevel",
                    "warning",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=c=black:s={target_w}x{target_h}:r={norm_fps}:d={effective_intro_sec:.3f}",
                ]
            intro_cmd.extend(
                [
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
                    str(norm_fps),
                    "-video_track_timescale",
                    "90000",
                    "-an",
                    str(thumb_intro_mp4),
                ]
            )
            await asyncio.to_thread(self._run_ffmpeg_sync, intro_cmd, "VIDEO_RENDER_FAILED", cancel_event)

        # Stage 3B: Mezzanine clip (with template fill + channel + subscribe overlays)
        mezzanine_path = tmp_dir / f"mezzanine_{effective_preset}.mp4"
        preframe_cmd: list[str] = [ffmpeg, "-y", "-loglevel", "warning"]
        if meta.duration_sec > main_duration_sec:
            preframe_cmd.extend(["-t", f"{main_duration_sec:.3f}"])
        preframe_cmd.extend(["-i", str(bg_path)])

        if tpl.enabled:
            next_in = 1
            channel_in: int | None = None
            sub_in: int | None = None
            gif_inputs: list[tuple[int, Any]] = []

            if channel_png and channel_png.exists():
                preframe_cmd.extend(["-i", str(channel_png)])
                channel_in = next_in
                next_in += 1

            if stickers_dir:
                for st in tpl.stickers:
                    if st.kind == "gif" and st.asset_filename:
                        gpath = stickers_dir / Path(st.asset_filename).name
                        if gpath.exists() and gpath.is_file():
                            if gpath.suffix.lower() == ".gif":
                                preframe_cmd.extend(["-ignore_loop", "0", "-i", str(gpath)])
                            else:
                                preframe_cmd.extend(["-stream_loop", "-1", "-i", str(gpath)])
                            gif_inputs.append((next_in, st))
                            next_in += 1

            if sub_info is not None:
                frames_dir, _, _ = sub_info
                preframe_cmd.extend(
                    [
                        "-stream_loop",
                        "-1",
                        "-framerate",
                        str(norm_fps),
                        "-i",
                        str(frames_dir / "frame_%04d.png"),
                    ]
                )
                sub_in = next_in
                next_in += 1

            fc: list[str] = []
            if tpl.bg_fill_mode == "blur":
                fc.append(f"[0:v]fps={norm_fps},split=2[bg_src][fg_src]")
                fc.append(
                    f"[bg_src]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                    f"crop={target_w}:{target_h},gblur=sigma={tpl.blur_strength},"
                    "eq=brightness=-0.08,setsar=1[bg]"
                )
                fc.append(
                    f"[fg_src]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,setsar=1[fg]"
                )
                fc.append("[bg][fg]overlay=(W-w)/2:(H-h)/2[v0]")
            elif tpl.bg_fill_mode == "solid":
                raw_hex = (tpl.bg_solid_color or "#FDE4EA").strip().lstrip("#")
                if len(raw_hex) != 6:
                    raw_hex = "FDE4EA"
                fc.append(
                    f"[0:v]fps={norm_fps},scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                    f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=0x{raw_hex},setsar=1[v0]"
                )
            else:
                fc.append(
                    f"[0:v]fps={norm_fps},scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                    f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[v0]"
                )

            cur_stream = "[v0]"
            step_idx = 1
            if channel_in is not None:
                next_stream = f"[v{step_idx}]"
                step_idx += 1
                fc.append(f"{cur_stream}[{channel_in}:v]overlay=0:0{next_stream}")
                cur_stream = next_stream

            for g_in, st in gif_inputs:
                g_w = max(32, int(round(target_w * (st.width_pct / 100.0))))
                g_w += g_w % 2
                g_chain = f"[{g_in}:v]fps={norm_fps},format=rgba,scale={g_w}:-2:flags=lanczos"
                if st.mirror:
                    g_chain += ",hflip"
                if abs(st.rotation) > 0.1:
                    rad = math.radians(st.rotation)
                    g_chain += f",rotate={rad:.5f}:c=none:ow=rotw({rad:.5f}):oh=roth({rad:.5f})"
                if st.opacity < 0.999:
                    g_chain += f",colorchannelmixer=aa={max(0.05, min(1.0, st.opacity)):.2f}"
                g_label = f"[gif_{step_idx}]"
                fc.append(f"{g_chain}{g_label}")

                cx = int(round(target_w * (st.x_pct / 100.0)))
                cy = int(round(target_h * (st.y_pct / 100.0)))
                next_stream = f"[v{step_idx}]"
                step_idx += 1
                fc.append(
                    f"{cur_stream}{g_label}overlay=x={cx}-overlay_w/2:y={cy}-overlay_h/2:shortest=1{next_stream}"
                )
                cur_stream = next_stream

            if sub_in is not None:
                fc.append(
                    f"{cur_stream}[{sub_in}:v]overlay=W-w-{tpl.subscribe_margin_x}:H-h-{tpl.subscribe_margin_y}:shortest=1[vout]"
                )
                cur_stream = "[vout]"

            preframe_cmd.extend(["-filter_complex", ";".join(fc), "-map", cur_stream])
        else:
            if effective_preset in _PRESET_TARGETS:
                vf_expr = self._build_safe_contain_filter(target_w, target_h)
            else:
                vf_expr = f"scale={target_w}:{target_h},setsar=1"
            if effective_intro_sec > 0:
                vf_expr = f"fps={norm_fps},{vf_expr}"
            preframe_cmd.extend(["-vf", vf_expr])

        gop_size = str(norm_fps)
        preframe_cmd.extend(
            [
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
                "-video_track_timescale",
                "90000",
                "-an",
                "-movflags",
                "+faststart",
                str(mezzanine_path),
            ]
        )
        await asyncio.to_thread(self._run_ffmpeg_sync, preframe_cmd, "VIDEO_RENDER_FAILED", cancel_event)

        if on_progress:
            on_progress(
                "preframing",
                42.0,
                f"Seamless loop clip ready ({target_resolution}). Starting stream-copy loop...",
                f"Đã chuẩn bị xong đoạn lặp mượt ({target_resolution}). Bắt đầu ghép vòng lặp...",
                {
                    "preset": effective_preset,
                    "target_resolution": target_resolution,
                    "loop_count": loop_count,
                    "used_preframe": used_preframe,
                },
            )

        concat_list = tmp_dir / "loop_concat.txt"
        concat_entries: list[str] = []
        if thumb_intro_mp4 and thumb_intro_mp4.exists():
            escaped_intro = str(thumb_intro_mp4.resolve()).replace("\\", "/").replace("'", "'\\''")
            concat_entries.append(f"file '{escaped_intro}'")
        escaped_mezzanine = str(mezzanine_path.resolve()).replace("\\", "/").replace("'", "'\\''")
        concat_entries.extend(f"file '{escaped_mezzanine}'" for _ in range(loop_count + 1))
        concat_list.write_text("\n".join(concat_entries) + "\n", encoding="utf-8")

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
            str(final_audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac" if final_audio_path == audio_path else "copy",
            "-b:a",
            "192k",
            "-t",
            f"{total_duration_sec:.3f}",
            "-shortest",
            "-movflags",
            "+faststart",
            "-progress",
            "pipe:1",
            "-nostats",
            str(tmp_output_path),
        ]
        if final_audio_path != audio_path:
            # Remove -b:a when copying AAC stream
            ba_idx = loop_cmd.index("-b:a")
            del loop_cmd[ba_idx : ba_idx + 2]

        await asyncio.to_thread(
            self._run_loop_with_progress_sync,
            loop_cmd,
            total_duration_sec,
            loop_count,
            effective_preset,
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
                    "preset": effective_preset,
                    "target_resolution": target_resolution,
                    "loop_count": loop_count,
                },
            )

        out_meta = await asyncio.to_thread(self.probe, tmp_output_path, False)
        if effective_preset in _PRESET_TARGETS:
            exp_w, exp_h = _PRESET_TARGETS[effective_preset]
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
            preset=effective_preset,
            file_size_bytes=out_meta.file_size_bytes,
            loop_count=loop_count,
            used_preframe=used_preframe,
            duration_ms=duration_ms,
            output_thumbnail_path=exported_thumb_path,
            effective_intro_sec=effective_intro_sec,
        )
