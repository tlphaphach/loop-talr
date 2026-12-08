from __future__ import annotations

import logging
import re
import subprocess
import sys
import wave
from pathlib import Path

logger = logging.getLogger("looptalr.tts.chunker")

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…;])\s+|\n+")
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[,:])\s+")


def _split_long_piece(piece: str, max_chars: int) -> list[str]:
    """Split an oversized sentence by clauses, then by words, without dropping text."""
    if len(piece) <= max_chars:
        return [piece]

    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(piece) if c.strip()]
    if len(clauses) > 1:
        merged: list[str] = []
        buf = ""
        for clause in clauses:
            if not buf:
                if len(clause) > max_chars:
                    merged.extend(_split_by_words(clause, max_chars))
                else:
                    buf = clause
            elif len(buf) + 1 + len(clause) <= max_chars:
                buf = f"{buf} {clause}"
            else:
                merged.append(buf)
                if len(clause) > max_chars:
                    merged.extend(_split_by_words(clause, max_chars))
                    buf = ""
                else:
                    buf = clause
        if buf:
            merged.append(buf)
        return merged

    return _split_by_words(piece, max_chars)


def _split_by_words(text: str, max_chars: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    chunks: list[str] = []
    buf = ""
    for word in words:
        if not buf:
            buf = word
        elif len(buf) + 1 + len(word) <= max_chars:
            buf = f"{buf} {word}"
        else:
            chunks.append(buf)
            buf = word
    if buf:
        chunks.append(buf)
    return chunks


def split_into_chunks(text: str, max_chars: int = 320, min_chars: int = 40) -> list[str]:
    """Split Vietnamese story text into sentence-level synthesis chunks."""
    cleaned = text.strip()
    if not cleaned:
        return []

    raw_sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(cleaned) if s.strip()]
    normalized: list[str] = []
    for sentence in raw_sentences:
        normalized.extend(_split_long_piece(sentence, max_chars))

    if not normalized:
        return [cleaned]

    chunks: list[str] = []
    buf = ""
    for item in normalized:
        if not buf:
            buf = item
        elif len(buf) < min_chars and len(buf) + 1 + len(item) <= max_chars:
            buf = f"{buf} {item}"
        elif len(buf) + 1 + len(item) <= max_chars and len(item) < min_chars:
            buf = f"{buf} {item}"
        else:
            chunks.append(buf)
            buf = item
    if buf:
        chunks.append(buf)

    return chunks


def get_wav_duration(wav_path: Path) -> float:
    """Return WAV duration in seconds using stdlib wave."""
    if not wav_path.exists() or wav_path.stat().st_size == 0:
        return 0.0
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        if rate <= 0:
            return 0.0
        return round(frames / float(rate), 3)


def _concat_wav_stdlib(chunk_paths: list[Path], output_wav: Path) -> float:
    """Stream-concatenate PCM WAV chunks via stdlib wave with flat RAM usage."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(chunk_paths[0]), "rb") as first:
        params = first.getparams()

    with wave.open(str(output_wav), "wb") as out_wf:
        out_wf.setparams(params)
        frames_per_read = 16384
        for chunk_path in chunk_paths:
            with wave.open(str(chunk_path), "rb") as in_wf:
                while True:
                    frames = in_wf.readframes(frames_per_read)
                    if not frames:
                        break
                    out_wf.writeframes(frames)

    return get_wav_duration(output_wav)


def concat_wav_chunks(
    chunk_paths: list[Path],
    output_wav: Path,
    ffmpeg_path: str | None = None,
) -> float:
    """Concatenate WAV chunks using FFmpeg concat demuxer with stdlib wave fallback."""
    if not chunk_paths:
        raise ValueError("No WAV chunks provided for concatenation.")

    output_wav.parent.mkdir(parents=True, exist_ok=True)

    if len(chunk_paths) == 1:
        if chunk_paths[0].resolve() != output_wav.resolve():
            output_wav.write_bytes(chunk_paths[0].read_bytes())
        return get_wav_duration(output_wav)

    if ffmpeg_path:
        list_file = output_wav.parent / f"{output_wav.stem}_concat.txt"
        try:
            lines = [f"file '{p.resolve().as_posix()}'" for p in chunk_paths]
            list_file.write_text("\n".join(lines), encoding="utf-8")
            cmd = [
                ffmpeg_path,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                str(output_wav),
            ]
            run_kwargs: dict[str, object] = {"capture_output": True, "text": True, "check": False}
            if sys.platform == "win32" and hasattr(subprocess, "CREATE_NO_WINDOW"):
                run_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            proc = subprocess.run(cmd, **run_kwargs)  # type: ignore[arg-type]
            if proc.returncode == 0 and output_wav.exists() and output_wav.stat().st_size > 0:
                return get_wav_duration(output_wav)
            logger.warning("FFmpeg WAV concat failed (%s), falling back to stdlib wave", proc.stderr[:240])
        except Exception as exc:
            logger.warning("FFmpeg WAV concat error (%s), falling back to stdlib wave", exc)
        finally:
            list_file.unlink(missing_ok=True)

    return _concat_wav_stdlib(chunk_paths, output_wav)
