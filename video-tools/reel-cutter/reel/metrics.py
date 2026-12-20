"""Deterministic per-video and per-channel numbers. No LLM anywhere in here.

Per video (from words.json + info):     wpm, wpm by minute, pause %, longest pause,
                                         slowest 3-minute window, title shape, chapters
Per channel (from stats + order):        rel-perf = log(views) − median log(views) of the
                                         ±5 neighbouring uploads. Quartiles use rel-perf,
                                         never raw views, so a 2-year-old hit and last
                                         week's upload are comparable.
Channel facts (the `channel_stats` analyst): rel-perf by duration bucket, weekday,
                                         title shape, cadence gaps — each with n.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import statistics
from collections import defaultdict
from datetime import date
from typing import Any

from . import db
from .workspace import now_iso

PAUSE_GAP = 0.5
NEIGHBOURS = 5


# -------- per video ----------------------------------------------------------


def speech_metrics(words: list[dict], duration: float) -> dict[str, Any]:
    if not words:
        return {"words": 0}
    n = len(words)
    spoken_span = words[-1]["end"] - words[0]["start"]
    wpm = n / (spoken_span / 60.0) if spoken_span > 0 else 0.0
    per_min: dict[int, int] = defaultdict(int)
    for w in words:
        per_min[int(w["start"] // 60)] += 1
    minutes = int(math.ceil(max(duration, words[-1]["end"]) / 60.0)) or 1
    wpm_by_minute = [per_min.get(i, 0) for i in range(minutes)]
    pauses = []
    for a, b in zip(words, words[1:]):
        gap = b["start"] - a["end"]
        if gap >= PAUSE_GAP:
            pauses.append({"t": round(a["end"], 2), "len": round(gap, 2)})
    pause_total = sum(p["len"] for p in pauses)
    pause_pct = 100.0 * pause_total / duration if duration > 0 else 0.0
    longest = max(pauses, key=lambda p: p["len"]) if pauses else None
    slowest = None
    if minutes >= 3:
        win = [(i, sum(wpm_by_minute[i:i + 3]) / 3.0) for i in range(0, minutes - 2)]
        i, v = min(win, key=lambda x: x[1])
        slowest = {"start_min": i, "end_min": i + 3, "wpm": round(v, 1)}
    fastest = None
    if minutes >= 3:
        win = [(i, sum(wpm_by_minute[i:i + 3]) / 3.0) for i in range(0, minutes - 2)]
        i, v = max(win, key=lambda x: x[1])
        fastest = {"start_min": i, "end_min": i + 3, "wpm": round(v, 1)}
    return {"words": n, "wpm": round(wpm, 1), "wpm_by_minute": wpm_by_minute,
            "pause_pct": round(pause_pct, 1), "pause_count": len(pauses), "longest_pause": longest,
            "slowest_3min": slowest, "fastest_3min": fastest,
            "first_word_at": round(words[0]["start"], 2), "last_word_at": round(words[-1]["end"], 2)}


def title_shape(title: str) -> dict[str, Any]:
    t = title.strip()
    return {"title_len": len(t), "title_words": len(t.split()),
            "has_number": bool(re.search(r"\d", t)), "is_question": t.endswith("?") or bool(re.match(r"(?i)^(why|how|what|is|are|can|should|do|does)\b", t)),
            "is_howto": bool(re.search(r"(?i)\bhow to\b", t)), "has_you": bool(re.search(r"(?i)\byou\b|\byour\b", t)),
            "all_caps_words": sum(1 for w in t.split() if len(w) > 2 and w.isupper()),
            "has_colon_or_pipe": ":" in t or "|" in t}


def video_metrics(info: dict, words: list[dict]) -> dict[str, Any]:
    duration = float(info.get("duration") or 0)
    out = {"duration_s": duration, **speech_metrics(words, duration), **title_shape(info.get("title") or "")}
    chapters = info.get("chapters") or []
    out["chapter_count"] = len(chapters)
    out["has_heatmap"] = bool(info.get("heatmap"))
    out["desc_len"] = len(info.get("description") or "")
    out["tag_count"] = len(info.get("tags") or [])
    return out


def save_video_metrics(con: sqlite3.Connection, video_id: str, m: dict[str, Any]) -> None:
    prev = db.q(con, "SELECT relperf, relperf_quartile FROM metrics WHERE video_id=?", (video_id,), one=True) or {}
    with db.tx(con):
        db.upsert(con, "metrics", {
            "video_id": video_id, "wpm": m.get("wpm"), "pause_pct": m.get("pause_pct"), "words": m.get("words"),
            "time_to_first_claim_s": m.get("time_to_first_claim_s"), "chapter_count": m.get("chapter_count"),
            "relperf": m.get("relperf", prev.get("relperf")), "relperf_quartile": m.get("relperf_quartile", prev.get("relperf_quartile")),
            "data_json": json.dumps(m, ensure_ascii=False), "computed_at": now_iso()}, ("video_id",))


# -------- per channel: rel-perf ---------------------------------------------


def compute_relperf(con: sqlite3.Connection, channel_id: str) -> int:
    """Rel-perf for every public long-form video with a view count. Returns rows updated."""
    rows = db.q(con, """
        SELECT v.id, v.playlist_index, v.upload_date, s.view_count
        FROM videos v LEFT JOIN v_video_latest_stats s ON s.video_id=v.id
        WHERE v.channel_id=? AND v.availability='public' AND v.kind='video' AND s.view_count IS NOT NULL AND s.view_count > 0
        ORDER BY coalesce(v.upload_date,'') DESC, coalesce(v.playlist_index, 999999) ASC""", (channel_id,))
    if len(rows) < 3:
        return 0
    logs = [math.log(r["view_count"] + 1) for r in rows]
    rel: list[tuple[str, float]] = []
    for i, r in enumerate(rows):
        lo, hi = max(0, i - NEIGHBOURS), min(len(rows), i + NEIGHBOURS + 1)
        neigh = [logs[j] for j in range(lo, hi) if j != i]
        rel.append((r["id"], logs[i] - statistics.median(neigh)))
    ranked = sorted(rel, key=lambda x: -x[1])
    n = len(ranked)
    quart = {vid: min(4, 1 + (k * 4) // n) for k, (vid, _) in enumerate(ranked)}
    now = now_iso()
    with db.tx(con):
        for vid, rp in rel:
            con.execute("""INSERT INTO metrics (video_id, relperf, relperf_quartile, data_json, computed_at)
                           VALUES (?,?,?,'{}',?) ON CONFLICT(video_id) DO UPDATE SET relperf=excluded.relperf,
                           relperf_quartile=excluded.relperf_quartile, computed_at=excluded.computed_at""",
                        (vid, round(rp, 4), quart[vid], now))
    return len(rel)


# -------- channel facts ------------------------------------------------------


def _bucket_duration(d: float | None) -> str:
    if d is None:
        return "?"
    m = d / 60.0
    for lo, hi in ((0, 4), (4, 8), (8, 12), (12, 20), (20, 35), (35, 60)):
        if lo <= m < hi:
            return f"{lo}–{hi} min"
    return "60+ min"


def _weekday(s: str | None) -> str | None:
    if not s or len(s) < 10:
        return None
    try:
        return date.fromisoformat(s[:10]).strftime("%a")
    except ValueError:
        return None


def channel_facts(con: sqlite3.Connection, channel_id: str) -> dict[str, Any]:
    """Deterministic 'what performs' facts. Each group carries n; the UI labels n<5 as low confidence."""
    rows = db.q(con, """
        SELECT v.id, v.title, v.duration_s, v.upload_date, v.published_at, v.detail_level, v.chapters_json, m.relperf, m.relperf_quartile,
               s.view_count, s.like_count, s.comment_count, m.data_json
        FROM videos v JOIN metrics m ON m.video_id=v.id LEFT JOIN v_video_latest_stats s ON s.video_id=v.id
        WHERE v.channel_id=? AND v.kind='video' AND v.availability='public' AND m.relperf IS NOT NULL""", (channel_id,))
    if not rows:
        return {"n": 0, "facts": [], "groups": {}}

    def group(key_fn, label):
        g: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            k = key_fn(r)
            if k is not None:
                g[k].append(r["relperf"])
        out = []
        for k, vals in g.items():
            out.append({"key": k, "n": len(vals), "relperf_median": round(statistics.median(vals), 3),
                        "multiplier": round(math.exp(statistics.median(vals)), 2)})
        out.sort(key=lambda x: -x["relperf_median"])
        return {"label": label, "rows": out}

    groups = {
        "duration": group(lambda r: _bucket_duration(r["duration_s"]), "Length"),
        # exact dates only: listing dates are approximate (month-granular) until T1 fetches the video
        "weekday": group(lambda r: _weekday(r["published_at"] or r["upload_date"]) if r["detail_level"] >= 1 else None, "Upload day"),
        "title_number": group(lambda r: "has a number" if re.search(r"\d", r["title"]) else "no number", "Title: numbers"),
        "title_question": group(lambda r: "question" if r["title"].rstrip().endswith("?") else "statement", "Title: question"),
        "chapters": group(lambda r: "with chapters" if db.jload(r["chapters_json"], []) else "no chapters", "Chapters"),
        "title_len": group(lambda r: "short (≤40 chars)" if len(r["title"]) <= 40 else "medium (41–60)" if len(r["title"]) <= 60 else "long (60+)", "Title length"),
    }
    # cadence: gap before each upload vs its rel-perf
    dated = sorted((r for r in rows if r["upload_date"]), key=lambda r: r["upload_date"])
    gaps = []
    for a, b in zip(dated, dated[1:]):
        try:
            g = (date.fromisoformat(b["upload_date"][:10]) - date.fromisoformat(a["upload_date"][:10])).days
        except ValueError:
            continue
        gaps.append((g, b["relperf"]))
    cadence = None
    # Listing dates are month-granular until T1 fetches the exact date; a median gap under a day means
    # the dates are not real yet, and a cadence fact would be noise.
    if len(gaps) >= 6 and statistics.median(g for g, _ in gaps) >= 1:
        med_gap = statistics.median(g for g, _ in gaps)
        long_ = [rp for g, rp in gaps if g > med_gap * 2]
        normal = [rp for g, rp in gaps if g <= med_gap * 2]
        if long_ and normal:
            cadence = {"median_gap_days": med_gap, "after_long_gap_multiplier": round(math.exp(statistics.median(long_)), 2),
                       "after_normal_gap_multiplier": round(math.exp(statistics.median(normal)), 2),
                       "n_long": len(long_), "n_normal": len(normal)}

    facts: list[dict] = []
    for name, g in groups.items():
        top = [r for r in g["rows"] if r["n"] >= 3]
        if len(top) >= 2:
            best, worst = top[0], top[-1]
            if best["multiplier"] >= 1.25 and best["multiplier"] / max(worst["multiplier"], 0.01) >= 1.3:
                facts.append({"group": name, "text": f"{g['label']}: {best['key']} videos do {best['multiplier']}× the median "
                                                     f"(n={best['n']}) vs {worst['key']} at {worst['multiplier']}× (n={worst['n']})",
                              "confidence": "low" if best["n"] < 8 else "medium" if best["n"] < 20 else "high"})
    if cadence and cadence["after_long_gap_multiplier"] < cadence["after_normal_gap_multiplier"] * 0.8:
        facts.append({"group": "cadence", "text": f"Uploads after a gap of more than {int(cadence['median_gap_days'] * 2)} days do "
                                                  f"{cadence['after_long_gap_multiplier']}× vs {cadence['after_normal_gap_multiplier']}× "
                                                  f"after a normal gap (n={cadence['n_long']}/{cadence['n_normal']})",
                      "confidence": "low" if cadence["n_long"] < 5 else "medium"})
    top_q = [r for r in rows if r["relperf_quartile"] == 1]
    bottom_q = [r for r in rows if r["relperf_quartile"] == 4]
    return {"n": len(rows), "facts": facts, "groups": groups, "cadence": cadence,
            "top_quartile": [{"id": r["id"], "title": r["title"], "multiplier": round(math.exp(r["relperf"]), 2)} for r in sorted(top_q, key=lambda r: -r["relperf"])[:10]],
            "bottom_quartile": [{"id": r["id"], "title": r["title"], "multiplier": round(math.exp(r["relperf"]), 2)} for r in sorted(bottom_q, key=lambda r: r["relperf"])[:10]]}


def channel_medians(con: sqlite3.Connection, channel_id: str) -> dict[str, float | None]:
    """Channel-typical speech numbers, for the tone analyst to compare against."""
    rows = db.q(con, "SELECT m.wpm, m.pause_pct FROM metrics m JOIN videos v ON v.id=m.video_id WHERE v.channel_id=? AND m.wpm IS NOT NULL", (channel_id,))
    if not rows:
        return {"wpm": None, "pause_pct": None, "n": 0}
    return {"wpm": round(statistics.median(r["wpm"] for r in rows), 1),
            "pause_pct": round(statistics.median(r["pause_pct"] for r in rows), 1), "n": len(rows)}
