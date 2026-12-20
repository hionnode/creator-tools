"""Analysts: pack the inputs the agent reads, validate and store what it writes.

An analyst is a markdown file in `.claude/skills/channel-analyst/analysts/<name>.md`
with a header block:

    ---
    name: hook
    title: Hook
    version: 1
    pack: transcript | packaging | comments
    aspects: time_to_promise, cold_open, promise_matches_title, ...
    action_types: trim_intro, rewrite_open, ...
    ---

followed by the rubric. `prompt_hash` is the file's sha256[:10]; a rubric edit
makes every existing result stale (it is re-queued, old rows are kept).

Every result is the same envelope:

    {"scores": {"<aspect>": {"score": 0-10, "note": "…"}},
     "summary": "markdown, ≤ 200 words",
     "evidence": [{"t": 12.4, "quote": "verbatim words", "note": "why it matters"}],
     "actions": [{"type": "<action_type>", "text": "one concrete thing to do"}],   # ≤ 3
     "details": {…analyst-specific…}}

`save` refuses a result whose scores are off-rubric, whose evidence quotes are
not in the transcript near `t`, or whose actions have unknown types.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from . import channel as CH
from . import db
from . import jobs as J
from . import metrics as M
from .snap import norm
from .workspace import REPO_ROOT, now_iso, timecode

ANALYSTS_DIR = REPO_ROOT / ".claude" / "skills" / "channel-analyst" / "analysts"
PACKS = ("transcript", "packaging", "comments")
MAX_ACTIONS = 3
QUOTE_WINDOW = 25.0
QUOTE_MATCH = 0.6


# -------- registry -----------------------------------------------------------


def _parse_header(text: str) -> dict[str, Any]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    out: dict[str, Any] = {}
    if not m:
        return out
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if k in ("aspects", "action_types", "needs"):
            out[k] = [x.strip() for x in v.split(",") if x.strip()]
        elif k == "version":
            out[k] = int(v)
        else:
            out[k] = v
    return out


def analysts() -> list[dict]:
    out = []
    if not ANALYSTS_DIR.exists():
        return out
    for p in sorted(ANALYSTS_DIR.glob("*.md")):
        text = p.read_text()
        h = _parse_header(text)
        if not h.get("name"):
            continue
        out.append({"name": h["name"], "title": h.get("title", h["name"]), "version": h.get("version", 1),
                    "pack": h.get("pack", "transcript"), "aspects": h.get("aspects", []), "action_types": h.get("action_types", []),
                    "description": h.get("description", ""), "prompt_hash": hashlib.sha256(text.encode()).hexdigest()[:10],
                    "file": str(p)})
    return out


def analyst(name: str) -> dict:
    for a in analysts():
        if a["name"] == name:
            return a
    raise RuntimeError(f"unknown analyst '{name}' — see `reel.py analyse list`")


def inputs_hash(con: sqlite3.Connection, vid: str) -> str:
    t = db.q(con, "SELECT words_hash FROM transcripts WHERE video_id=? AND is_current=1", (vid,), one=True) or {}
    v = db.q(con, "SELECT title, description FROM videos WHERE id=?", (vid,), one=True) or {}
    n = db.q(con, "SELECT count(*) n FROM comments WHERE video_id=?", (vid,), one=True)["n"]
    return hashlib.sha256(f"{t.get('words_hash')}|{v.get('title')}|{len(v.get('description') or '')}|{n}".encode()).hexdigest()[:12]


# -------- queue --------------------------------------------------------------


def queue(con: sqlite3.Connection, video_ids: list[str], which: str | list[str] = "all", new_only: bool = False,
          top: int | None = None, force: bool = False) -> dict:
    """One agent job per video carrying the analysts it still needs. Fetches T1 first when missing."""
    names = [a["name"] for a in analysts()] if which in ("all", ["all"]) else (which.split(",") if isinstance(which, str) else list(which))
    reg = {a["name"]: a for a in analysts()}
    for n in names:
        if n not in reg:
            raise RuntimeError(f"unknown analyst '{n}'")
    ch = CH.active_channel(con)
    if not video_ids:
        if not ch:
            raise RuntimeError("no channel yet")
        rows = CH.list_videos(con, ch["id"], sort="date", kind="video", needs="analysis" if new_only else None, limit=top or 500)
        video_ids = [r["id"] for r in rows]
    queued, skipped, fetch = [], [], []
    for vid in video_ids:
        v = db.q(con, "SELECT id, detail_level FROM videos WHERE id=?", (vid,), one=True)
        if not v:
            skipped.append({"video": vid, "why": "unknown"})
            continue
        if v["detail_level"] < 2:
            J.enqueue(con, "fetch", "video", vid, {"tier": 1}, priority=6)
            fetch.append(vid)
        ih = inputs_hash(con, vid)
        todo = []
        for n in names:
            latest = db.q(con, "SELECT prompt_hash, inputs_hash FROM v_analyses_latest WHERE video_id=? AND analyst=?", (vid, n), one=True)
            if latest and latest["prompt_hash"] == reg[n]["prompt_hash"] and latest["inputs_hash"] == ih and not force:
                continue
            todo.append(n)
        if not todo:
            skipped.append({"video": vid, "why": "up to date"})
            continue
        job = J.enqueue(con, "analyse", "video", vid, {"analysts": todo}, priority=1)
        queued.append({"video": vid, "job": job["id"], "analysts": todo})
    return {"queued": queued, "skipped": skipped, "fetch_first": fetch,
            "hint": "tell your agent: run the analysts" if queued else "nothing to do"}


# -------- pack ---------------------------------------------------------------


def _tokens(text: str) -> int:
    return len(text) // 4


def _trim_transcript(packed: str, budget_chars: int) -> str:
    """Keep the head (hook lives there), chapter/peak headers, and the tail; mark the gap."""
    if len(packed) <= budget_chars:
        return packed
    head_n = int(budget_chars * 0.62)
    tail_n = int(budget_chars * 0.18)
    head = packed[:head_n]
    head = head[:head.rfind("\n")]
    tail = packed[-tail_n:]
    tail = tail[tail.find("\n") + 1:]
    return head + f"\n\n[… {len(packed) - head_n - tail_n:,} characters of the middle omitted for budget …]\n\n" + tail


def pack(con: sqlite3.Connection, vid: str, name: str, max_tokens: int = 9000) -> str:
    a = analyst(name)
    v = CH.video_detail(con, vid)
    if not v:
        raise RuntimeError(f"unknown video {vid}")
    ch = db.q(con, "SELECT * FROM channels WHERE id=?", (v["channel_id"],), one=True) or {}
    vdir = CH.video_dir(con, vid)
    lines = [f"# Analyst pack · {a['title']} (v{a['version']}, prompt {a['prompt_hash']})", "",
             f"video: {vid} · {v['title']}", f"channel: {ch.get('title')} ({ch.get('handle') or ch.get('id')}) · {ch.get('subscriber_count') or '?'} subscribers",
             f"published: {v.get('upload_date')} · duration: {timecode(v.get('duration_s') or 0)} · views: {v.get('view_count')} · likes: {v.get('like_count')} · comments: {v.get('comment_count')}"]
    if v.get("relperf") is not None:
        import math
        lines.append(f"rel-perf: {math.exp(v['relperf']):.2f}× the channel median (quartile {v.get('relperf_quartile')} of 4)")
    if ch.get("profile_md"):
        lines += ["", "## Channel brief (written by the owner)", "", ch["profile_md"].strip()]
    m = v.get("metrics") or {}
    if m.get("wpm"):
        med = M.channel_medians(con, v["channel_id"])
        lines += ["", "## Deterministic metrics", "",
                  f"- words {m.get('words')} · {m.get('wpm')} wpm (channel median {med.get('wpm')}) · pauses {m.get('pause_pct')}% of runtime (median {med.get('pause_pct')}%)"]
        if m.get("slowest_3min"):
            s = m["slowest_3min"]; f = m.get("fastest_3min") or {}
            lines.append(f"- slowest 3 min: {s['start_min']}–{s['end_min']} min at {s['wpm']} wpm · fastest: {f.get('start_min')}–{f.get('end_min')} min at {f.get('wpm')} wpm")
        if m.get("longest_pause"):
            lines.append(f"- longest pause {m['longest_pause']['len']}s at {timecode(m['longest_pause']['t'])}")
        lines.append(f"- chapters: {m.get('chapter_count')} · description {m.get('desc_len')} chars · tags {m.get('tag_count')}")
    used = sum(len(x) for x in lines)
    budget = max_tokens * 4 - used - 400

    if a["pack"] == "packaging":
        thumb = vdir / "thumb.jpg"
        lines += ["", "## Title", "", v["title"], "", "## Thumbnail", "",
                  f"Image file: {thumb}  (read it with the Read tool; also judge legibility as if it were 168×94 px)" if thumb.exists() else "(no thumbnail downloaded)",
                  "", "## Description (first 800 chars)", "", (v.get("description") or "")[:800].strip() or "(empty)",
                  "", "## Tags", "", ", ".join(v.get("tags") or []) or "(none)"]
        if v.get("chapters"):
            lines += ["", "## Chapters", ""] + [f"- {timecode(c.get('start_time', 0))} {c.get('title')}" for c in v["chapters"]]
        lines += ["", "## Transcript, first 60 seconds", ""]
        lines.append(_transcript_slice(vdir, 0, 60) or "(no transcript)")
        lines += ["", "## Top comments (for promise/delivery mismatch signals)", ""]
        lines += [f"- ({c['like_count']}) {c['text'][:200]}" for c in v.get("comments", [])[:15]] or ["(none)"]
    elif a["pack"] == "comments":
        rows = db.q(con, "SELECT author, text, like_count, author_is_uploader, video_timestamps_json FROM comments WHERE video_id=? ORDER BY like_count DESC LIMIT 200", (vid,))
        lines += ["", f"## Comments ({len(rows)} of {v.get('comment_count') or '?'}, by likes)", ""]
        acc = 0
        for c in rows:
            t = c["text"].replace("\n", " ").strip()[:280]
            who = "OWNER " if c["author_is_uploader"] else ""
            line = f"- ({c['like_count']}) {who}{t}"
            if acc + len(line) > budget:
                lines.append(f"[… remaining comments omitted for budget …]")
                break
            lines.append(line)
            acc += len(line)
        lines += ["", "## Transcript, first 45 seconds (what the video promised)", "", _transcript_slice(vdir, 0, 45) or "(no transcript)"]
    else:  # transcript
        packed = (vdir / "packed.md").read_text() if (vdir / "packed.md").exists() else ""
        if not packed:
            ws = CH.reel_workspace(con, vid)
            packed = ws.packed.read_text() if ws.packed.exists() else ""
        if not packed:
            lines += ["", "## Transcript", "", "(no transcript — run `reel.py fetch --video ID --tier 1` or `--tier 2`)"]
        else:
            body = packed.split("\n", 1)[1] if packed.startswith("#") else packed
            lines += ["", _trim_transcript(body.strip(), budget)]
    return "\n".join(lines) + "\n"


def _transcript_slice(vdir: Path, start: float, end: float) -> str:
    p = vdir / "words.json"
    if not p.exists():
        return ""
    words = json.loads(p.read_text()).get("words", [])
    sel = [w["w"] for w in words if start <= w["start"] < end]
    return " ".join(sel)


# -------- validate + save ----------------------------------------------------


class Invalid(RuntimeError):
    pass


def _words_text(con: sqlite3.Connection, vid: str) -> list[dict]:
    try:
        vdir = CH.video_dir(con, vid)
    except RuntimeError:
        return []
    p = vdir / "words.json"
    if not p.exists():
        ws = CH.reel_workspace(con, vid)
        p = ws.words
    if not p.exists():
        return []
    return json.loads(p.read_text()).get("words", [])


def _quote_near(words: list[dict], t: float, quote: str) -> bool:
    q = norm(quote)
    if not q or len(q) < 4:
        return True
    window = " ".join(w["w"] for w in words if t - QUOTE_WINDOW <= w["start"] <= t + QUOTE_WINDOW)
    window = norm(window)
    if q in window:
        return True
    # sliding fuzzy match
    n = len(q)
    best = 0.0
    step = max(1, n // 4)
    for i in range(0, max(1, len(window) - n + 1), step):
        r = difflib.SequenceMatcher(None, q, window[i:i + n + 8]).ratio()
        if r > best:
            best = r
            if best >= QUOTE_MATCH:
                return True
    return best >= QUOTE_MATCH


def validate(con: sqlite3.Connection | None, vid: str, a: dict, result: dict, words: list[dict] | None = None) -> dict:
    if not isinstance(result, dict):
        raise Invalid("result must be a JSON object")
    scores = result.get("scores")
    if not isinstance(scores, dict) or not scores:
        raise Invalid("scores missing")
    aspects = a["aspects"]
    missing = [x for x in aspects if x not in scores]
    extra = [x for x in scores if x not in aspects]
    if missing:
        raise Invalid(f"scores missing aspects: {', '.join(missing)}")
    if extra:
        raise Invalid(f"scores has unknown aspects: {', '.join(extra)} (rubric: {', '.join(aspects)})")
    clean_scores = {}
    for k, v in scores.items():
        if isinstance(v, (int, float)):
            v = {"score": v, "note": ""}
        if not isinstance(v, dict) or not isinstance(v.get("score"), (int, float)):
            raise Invalid(f"scores.{k} needs a numeric score")
        s = float(v["score"])
        if not 0 <= s <= 10:
            raise Invalid(f"scores.{k} = {s} is outside 0–10")
        clean_scores[k] = {"score": round(s, 1), "note": str(v.get("note") or "")[:400]}
    summary = result.get("summary")
    if not isinstance(summary, str) or len(summary.strip()) < 20:
        raise Invalid("summary missing or too short")
    evidence = result.get("evidence") or []
    if not isinstance(evidence, list):
        raise Invalid("evidence must be a list")
    words = words if words is not None else _words_text(con, vid)
    clean_ev = []
    bad = []
    for e in evidence:
        if not isinstance(e, dict) or not str(e.get("quote") or "").strip():
            raise Invalid("each evidence item needs a quote")
        t = e.get("t")
        src = e.get("source") or ("transcript" if t is not None else "other")
        if t is not None:
            try:
                t = float(t)
            except (TypeError, ValueError):
                raise Invalid(f"evidence t must be seconds, got {t!r}")
            if words and not _quote_near(words, t, e["quote"]):
                bad.append(f"{timecode(t)} “{e['quote'][:50]}”")
        clean_ev.append({"t": t, "source": src, "quote": str(e["quote"])[:300], "note": str(e.get("note") or "")[:300]})
    if bad:
        raise Invalid("evidence quotes not found in the transcript near their timestamps: " + "; ".join(bad[:4]) +
                      " — quote the words verbatim from the pack and use the line's timestamp")
    if a["pack"] == "transcript" and words and not any(e["t"] is not None for e in clean_ev):
        raise Invalid("at least one evidence item must cite a transcript timestamp")
    if not clean_ev:
        raise Invalid("at least one evidence item is required")
    actions = result.get("actions") or []
    if not isinstance(actions, list):
        raise Invalid("actions must be a list")
    if len(actions) > MAX_ACTIONS:
        raise Invalid(f"at most {MAX_ACTIONS} actions")
    clean_actions = []
    for x in actions:
        if not isinstance(x, dict) or not x.get("type") or not str(x.get("text") or "").strip():
            raise Invalid("each action needs type and text")
        if a["action_types"] and x["type"] not in a["action_types"]:
            raise Invalid(f"action type '{x['type']}' not in rubric ({', '.join(a['action_types'])})")
        clean_actions.append({"type": x["type"], "text": str(x["text"]).strip()[:500]})
    details = result.get("details") or {}
    if not isinstance(details, dict):
        raise Invalid("details must be an object")
    overall = result.get("overall")
    if overall is None:
        overall = sum(v["score"] for v in clean_scores.values()) / len(clean_scores)
    return {"scores": clean_scores, "summary": summary.strip()[:4000], "evidence": clean_ev, "actions": clean_actions,
            "details": details, "overall": round(float(overall), 2)}


def save(con: sqlite3.Connection, vid: str, name: str, result: dict, model: str | None = None, job_id: int | None = None) -> dict:
    a = analyst(name)
    if not db.q(con, "SELECT 1 FROM videos WHERE id=?", (vid,), one=True):
        raise RuntimeError(f"unknown video {vid}")
    clean = validate(con, vid, a, result)
    ih = inputs_hash(con, vid)
    now = now_iso()
    with db.tx(con):
        ver = con.execute("SELECT coalesce(max(version),0)+1 FROM analyses WHERE video_id=? AND analyst=?", (vid, name)).fetchone()[0]
        cur = con.execute("""INSERT INTO analyses (video_id, analyst, version, model, prompt_hash, inputs_hash, overall_score, scores_json, evidence_json, actions_json, details_json, summary_md, job_id, created_at)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (vid, name, ver, model, a["prompt_hash"], ih, clean["overall"], json.dumps(clean["scores"], ensure_ascii=False),
                           json.dumps(clean["evidence"], ensure_ascii=False), json.dumps(clean["actions"], ensure_ascii=False),
                           json.dumps(clean["details"], ensure_ascii=False), clean["summary"], job_id, now))
        aid = cur.lastrowid
        con.executemany("INSERT INTO analysis_scores (analysis_id, aspect, score) VALUES (?,?,?)",
                        [(aid, k, v["score"]) for k, v in clean["scores"].items()])
        # supersede open actions from the previous version of this analyst
        con.execute("""UPDATE actions SET status='dismissed', updated_at=? WHERE video_id=? AND analyst=? AND status='open'""", (now, vid, name))
        cid = con.execute("SELECT channel_id FROM videos WHERE id=?", (vid,)).fetchone()[0]
        con.executemany("INSERT INTO actions (video_id, channel_id, analysis_id, analyst, type, text, status, created_at, updated_at) VALUES (?,?,?,?,?,?,'open',?,?)",
                        [(vid, cid, aid, name, x["type"], x["text"], now, now) for x in clean["actions"]])
    return {"ok": True, "analysis_id": aid, "version": ver, "overall": clean["overall"], "actions": len(clean["actions"])}


def show(con: sqlite3.Connection, vid: str, analyst: str | None = None) -> list[dict]:
    rows = CH.analyses_for(con, vid)
    return [r for r in rows if not analyst or r["analyst"] == analyst]


# -------- channel roll-ups ---------------------------------------------------

ROLLUPS = {
    "patterns": {"title": "What works on this channel", "version": 1,
                 "needs": "≥ 6 analysed videos", "description": "Cross-video synthesis: what the top-quartile videos share, what the bottom quartile shares, by analyst evidence."},
    "brief": {"title": "Next video brief", "version": 1,
              "needs": "≥ 6 analysed videos", "description": "One concrete brief: topic, title options, cold open, outline, length, upload day — grounded in the data."},
    "brand": {"title": "Brand consistency", "version": 1,
              "needs": "≥ 6 analysed videos", "description": "Is the voice consistent across videos? Where does it drift, and does the drift correlate with performance?"},
}


def rollup_pack(con: sqlite3.Connection, name: str, max_tokens: int = 14000) -> str:
    if name not in ROLLUPS:
        raise RuntimeError(f"unknown roll-up '{name}' — one of {', '.join(ROLLUPS)}")
    ch = CH.active_channel(con)
    if not ch:
        raise RuntimeError("no channel yet")
    facts = M.channel_facts(con, ch["id"])
    lines = [f"# Roll-up pack · {ROLLUPS[name]['title']} (v{ROLLUPS[name]['version']})", "",
             f"channel: {ch['title']} ({ch.get('handle') or ch['id']}) · {ch.get('subscriber_count') or '?'} subscribers · {facts['n']} long-form videos with rel-perf"]
    if ch.get("profile_md"):
        lines += ["", "## Channel brief (owner)", "", ch["profile_md"].strip()]
    lines += ["", "## Deterministic facts (rel-perf = views vs the ±5 neighbouring uploads; multiplier = e^median)", ""]
    lines += [f"- {f['text']} [{f['confidence']} confidence]" for f in facts["facts"]] or ["- (no group differs enough yet)"]
    for key, g in facts["groups"].items():
        lines.append(f"- {g['label']}: " + " · ".join(f"{r['key']} {r['multiplier']}× (n={r['n']})" for r in g["rows"]))
    lines += ["", "## Top quartile", ""] + [f"- {r['id']} · {r['multiplier']}× · {r['title']}" for r in facts["top_quartile"]]
    lines += ["", "## Bottom quartile", ""] + [f"- {r['id']} · {r['multiplier']}× · {r['title']}" for r in facts["bottom_quartile"]]
    rows = db.q(con, """SELECT a.video_id, v.title, m.relperf, m.relperf_quartile, a.analyst, a.overall_score, a.scores_json, a.summary_md, a.actions_json
                        FROM v_analyses_latest a JOIN videos v ON v.id=a.video_id LEFT JOIN metrics m ON m.video_id=v.id
                        WHERE v.channel_id=? ORDER BY coalesce(m.relperf,-9) DESC, a.video_id, a.analyst""", (ch["id"],))
    lines += ["", f"## Analyst results ({len(rows)} rows, best rel-perf first)", ""]
    used = sum(len(x) for x in lines)
    budget = max_tokens * 4 - used
    acc = 0
    cur_vid = None
    for r in rows:
        if r["video_id"] != cur_vid:
            cur_vid = r["video_id"]
            import math
            mult = f"{math.exp(r['relperf']):.2f}×" if r["relperf"] is not None else "?"
            head = f"\n### {r['video_id']} · {mult} · Q{r['relperf_quartile']} · {r['title']}"
            lines.append(head); acc += len(head)
        scores = db.jload(r["scores_json"], {})
        sc = ", ".join(f"{k} {v['score']}" for k, v in scores.items())
        summ = r["summary_md"].replace("\n", " ")[:420]
        line = f"- **{r['analyst']}** ({r['overall_score']}): {sc}\n  {summ}"
        if acc + len(line) > budget:
            lines.append("[… remaining results omitted for budget …]")
            break
        lines.append(line); acc += len(line)
    if name == "brief":
        reqs = db.q(con, """SELECT a.text, v.title FROM actions a JOIN videos v ON v.id=a.video_id
                            WHERE a.type IN ('next_video_topic','idea') AND v.channel_id=? ORDER BY a.id DESC LIMIT 40""", (ch["id"],))
        lines += ["", "## Ideas viewers asked for (from the audience analyst)", ""] + [f"- {r['text']}  ← {r['title'][:60]}" for r in reqs] or ["- (none yet)"]
    return "\n".join(lines) + "\n"


def save_rollup(con: sqlite3.Connection, name: str, result: dict, model: str | None = None, job_id: int | None = None) -> dict:
    if name not in ROLLUPS:
        raise RuntimeError(f"unknown roll-up '{name}'")
    ch = CH.active_channel(con)
    if not ch:
        raise RuntimeError("no channel yet")
    if not isinstance(result, dict) or not isinstance(result.get("summary"), str) or len(result["summary"]) < 40:
        raise Invalid("result needs a markdown `summary` (≥ 40 chars)")
    data = result.get("data") or {}
    if not isinstance(data, dict):
        raise Invalid("data must be an object")
    actions = result.get("actions") or []
    covered = db.q(con, "SELECT count(DISTINCT video_id) n FROM v_analyses_latest a JOIN videos v ON v.id=a.video_id WHERE v.channel_id=?", (ch["id"],), one=True)["n"]
    now = now_iso()
    with db.tx(con):
        ver = con.execute("SELECT coalesce(max(version),0)+1 FROM channel_analyses WHERE channel_id=? AND analyst=?", (ch["id"], name)).fetchone()[0]
        con.execute("INSERT INTO channel_analyses (channel_id, analyst, version, model, prompt_hash, videos_covered, data_json, summary_md, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (ch["id"], name, ver, model, f"{name}@{ROLLUPS[name]['version']}", covered, json.dumps(data, ensure_ascii=False), result["summary"].strip(), now))
        con.execute("UPDATE actions SET status='dismissed', updated_at=? WHERE channel_id=? AND video_id IS NULL AND analyst=? AND status='open'", (now, ch["id"], name))
        for x in actions[:5]:
            if isinstance(x, dict) and x.get("text"):
                con.execute("INSERT INTO actions (video_id, channel_id, analysis_id, analyst, type, text, status, created_at, updated_at) VALUES (NULL,?,NULL,?,?,?,'open',?,?)",
                            (ch["id"], name, x.get("type") or "channel", str(x["text"])[:500], now, now))
    return {"ok": True, "rollup": name, "version": ver, "videos_covered": covered}
