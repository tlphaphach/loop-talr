from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

_HEADING_LINE_RE = re.compile(r"^\s*#{1,6}\s+.*$")
_SCENE_PREFIX_RE = re.compile(
    r"^\s*(?:Cảnh|Phần|Đoạn|Chương|Scene|Chapter)\s*\d*\s*[:.\-–—]\s*",
    re.IGNORECASE,
)
_BOLD_MARKER_RE = re.compile(r"\*\*|__")
_NON_WORD_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|\n+")
_CJK_SCRIPT_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f]")


def has_cjk_leakage(text: str) -> bool:
    """Return True when text contains CJK/Chinese characters or punctuation."""
    return bool(text and _CJK_SCRIPT_RE.search(text))


def strip_markdown_artifacts(text: str) -> str:
    """Remove accidental markdown headings, scene labels, and bold markers."""
    if not text:
        return ""
    cleaned_lines: list[str] = []
    for raw_line in text.splitlines():
        line = _BOLD_MARKER_RE.sub("", raw_line)
        if _HEADING_LINE_RE.match(line):
            continue
        line = _SCENE_PREFIX_RE.sub("", line)
        stripped = line.strip()
        if stripped:
            cleaned_lines.append(stripped)
    return " ".join(cleaned_lines).strip()


def normalize_text(text: str) -> str:
    """Lowercase, strip punctuation, and collapse whitespace for similarity checks."""
    cleaned = _NON_WORD_RE.sub(" ", text.lower())
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def has_consecutive_word_loop(sentence: str, max_repeat: int = 3) -> bool:
    """Detect immediate word or short-phrase echoing within a single sentence."""
    words = normalize_text(sentence).split()
    if len(words) < max_repeat + 1:
        return False

    run = 1
    for idx in range(1, len(words)):
        if words[idx] == words[idx - 1]:
            run += 1
            if run >= max_repeat + 1:
                return True
        else:
            run = 1

    for span in (2, 3):
        if len(words) < span * 3:
            continue
        for start in range(len(words) - span * 3 + 1):
            unit = words[start : start + span]
            if (
                words[start + span : start + span * 2] == unit
                and words[start + span * 2 : start + span * 3] == unit
            ):
                return True

    return False


@dataclass(slots=True)
class SentenceStreamGuard:
    """Sentence-buffered streaming guard for intra-scene loops and cross-scene duplication."""

    committed_sentences: set[str] = field(default_factory=set)
    committed_6grams: set[tuple[str, ...]] = field(default_factory=set)
    _pending_buf: str = ""
    _scene_5grams: Counter[tuple[str, ...]] = field(default_factory=Counter)
    _scene_sentences: list[str] = field(default_factory=list)
    _scene_norm_sentences: set[str] = field(default_factory=set)
    loop_detected: bool = False
    cjk_detected: bool = False
    trimmed_count: int = 0
    cjk_trimmed_count: int = 0

    def reset_scene(self) -> None:
        """Reset per-scene state while preserving committed history from earlier scenes."""
        self._pending_buf = ""
        self._scene_5grams.clear()
        self._scene_sentences.clear()
        self._scene_norm_sentences.clear()
        self.loop_detected = False
        self.cjk_detected = False

    def _evaluate_sentence(self, raw_sentence: str) -> str | None:
        cleaned = strip_markdown_artifacts(raw_sentence)
        if not cleaned:
            return None

        if has_cjk_leakage(cleaned):
            self.cjk_detected = True
            self.cjk_trimmed_count += 1
            self.trimmed_count += 1
            return None

        if has_consecutive_word_loop(cleaned):
            self.loop_detected = True
            self.trimmed_count += 1
            return None

        words = normalize_text(cleaned).split()
        if len(words) >= 5:
            norm_sentence = " ".join(words)
            if norm_sentence in self.committed_sentences or norm_sentence in self._scene_norm_sentences:
                self.trimmed_count += 1
                return None

            for idx in range(len(words) - 4):
                gram5 = tuple(words[idx : idx + 5])
                self._scene_5grams[gram5] += 1
                if self._scene_5grams[gram5] >= 5:
                    self.loop_detected = True
                    self.trimmed_count += 1
                    return None

            self._scene_norm_sentences.add(norm_sentence)

        self._scene_sentences.append(cleaned)
        return cleaned

    def feed(self, chunk_text: str) -> list[str]:
        """Buffer incoming chunks and return clean, non-duplicate completed sentences."""
        if not chunk_text:
            return []
        self._pending_buf += chunk_text

        parts = _SENTENCE_SPLIT_RE.split(self._pending_buf)
        if len(parts) <= 1:
            return []

        completed = parts[:-1]
        self._pending_buf = parts[-1]

        accepted: list[str] = []
        for raw in completed:
            sentence = self._evaluate_sentence(raw)
            if sentence is not None:
                accepted.append(sentence)
        return accepted

    def flush(self) -> list[str]:
        """Evaluate any remaining buffered text at the end of a scene stream."""
        if not self._pending_buf.strip():
            self._pending_buf = ""
            return []
        remaining = self._pending_buf
        self._pending_buf = ""
        accepted: list[str] = []
        for raw in _SENTENCE_SPLIT_RE.split(remaining):
            sentence = self._evaluate_sentence(raw)
            if sentence is not None:
                accepted.append(sentence)
        return accepted

    def current_scene_overlap_ratio(self) -> float:
        """Compute 6-gram overlap ratio of the current scene against earlier committed scenes."""
        if not self.committed_6grams or not self._scene_sentences:
            return 0.0
        words = normalize_text(" ".join(self._scene_sentences)).split()
        if len(words) < 6:
            return 0.0
        total_grams = len(words) - 5
        hits = 0
        for idx in range(total_grams):
            if tuple(words[idx : idx + 6]) in self.committed_6grams:
                hits += 1
        return hits / total_grams

    def commit_scene(self) -> None:
        """Commit accepted sentences and 6-grams from the current scene into history."""
        for sentence in self._scene_sentences:
            words = normalize_text(sentence).split()
            if len(words) >= 5:
                self.committed_sentences.add(" ".join(words))
            if len(words) >= 6:
                for idx in range(len(words) - 5):
                    self.committed_6grams.add(tuple(words[idx : idx + 6]))
        self.reset_scene()
