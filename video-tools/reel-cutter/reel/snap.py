"""Word-boundary snapping and quote validation.

Hard rule: never cut inside a word. Every in/out point that reaches the
renderer passes through here first — whether the agent proposed it, the user
dragged it, or a duration rule moved it.
"""

from __future__ import annotations

import difflib
import re

PAD_START = 0.06       # seconds of air before the first word
PAD_END = 0.12         # and after the last — absorbs ASR drift
SNAP_WINDOW = 1.5      # how far to look for a better boundary
CLEAN_SILENCE = 0.35   # a gap this big is a clean place to cut
QUOTE_MATCH = 0.72     # fuzzy floor when checking a quoted edge


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9ऀ-ॿ ]", "", text.lower()).strip()


def text_between(words: list[dict], start: float, end: float) -> str:
    return norm(" ".join(w["w"] for w in words if start <= w["start"] < end))


def quote_matches(words: list[dict], target: float, quote: str, tail: bool) -> bool:
    """Is the quoted edge really near `target`? Catches a drifted timestamp before it becomes a bad cut."""
    q = norm(quote)
    if not q:
        return True
    window = text_between(words, target - 8.0, target + 8.0)
    if not window:
        return False
    if q in window:
        return True
    probe = window[-len(q) - 10:] if tail else window[: len(q) + 10]
    return difflib.SequenceMatcher(None, q, probe).ratio() >= QUOTE_MATCH


def snap_start(words: list[dict], target: float, window: float = SNAP_WINDOW) -> float:
    """Nearest word start, preferring one that follows a silence."""
    best, best_key = None, None
    for i, w in enumerate(words):
        s = w["start"]
        if abs(s - target) > window:
            if s > target + window:
                break
            continue
        gap = s - words[i - 1]["end"] if i > 0 else 999.0
        clean = gap >= CLEAN_SILENCE or w.get("evt")
        key = (0 if clean else 1, abs(s - target))
        if best_key is None or key < best_key:
            best, best_key = s, key
    if best is None:
        best = min(words, key=lambda w: abs(w["start"] - target))["start"]
    return round(max(0.0, best - PAD_START), 3)


def snap_end(words: list[dict], target: float, window: float = SNAP_WINDOW) -> float:
    """Nearest word end, preferring one followed by a silence."""
    best, best_key = None, None
    for i, w in enumerate(words):
        e = w["end"]
        if abs(e - target) > window:
            if e > target + window:
                break
            continue
        gap = words[i + 1]["start"] - e if i + 1 < len(words) else 999.0
        clean = gap >= CLEAN_SILENCE or (i + 1 < len(words) and words[i + 1].get("evt"))
        key = (0 if clean else 1, abs(e - target))
        if best_key is None or key < best_key:
            best, best_key = e, key
    if best is None:
        best = min(words, key=lambda w: abs(w["end"] - target))["end"]
    return round(best + PAD_END, 3)


def snap_range(words: list[dict], start: float, end: float) -> tuple[float, float]:
    s = snap_start(words, start)
    e = snap_end(words, end)
    if e <= s + 0.5:
        e = snap_end(words, s + 1.0, window=5.0)
    return s, e


def words_in(words: list[dict], start: float, end: float) -> list[dict]:
    return [w for w in words if w["end"] > start and w["start"] < end]


def edge_text(words: list[dict], start: float, end: float, n: int = 4) -> tuple[str, str]:
    ws = words_in(words, start, end)
    return " ".join(w["w"] for w in ws[:n]), " ".join(w["w"] for w in ws[-n:])
