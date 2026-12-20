"""Eval harness: seed a throwaway REEL_DATA from the fixture, and grade what an agent left behind.

    python3 evals/harness.py seed <data dir> [--analysed] [--queue analyse|reel_select|channel_rollup:<name>] [--video]
    python3 evals/harness.py grade <data dir> <grader>

`seed` never touches the network: the fixture (evals/fixture.py) is one invented talk plus nine invented sibling
videos, so rel-perf, quartiles and channel facts exist. `--analysed` also stores analyst results for six of them so
the roll-up packs have material. `--video` adds a generated test-pattern video so clips can be previewed and rendered.

REEL_DATA must point at the target dir *before* `reel.db` is imported, so this module sets it from
argv and is meant to be run as a subprocess (run.py does that).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
import fixture as F   # noqa: E402

FIX, VID, CHANNEL = F.FIX, F.VID, F.CHANNEL


def video_ws(data_dir: Path) -> Path:
    return data_dir / "channels" / CHANNEL / "videos" / VID / "reel"


def _env(data_dir: str) -> None:
    os.environ["REEL_DATA"] = str(Path(data_dir).resolve())
    os.environ.pop("REEL_DB", None)
    sys.path.insert(0, str(REPO))


# -------- seed ---------------------------------------------------------------


def _enqueue(con, kind_spec: str, vid: str, ch_id: str, ws) -> dict | None:
    from reel import analyse as A
    from reel import jobs as J
    kind, _, arg = kind_spec.partition(":")
    if kind == "analyse":
        return J.enqueue(con, "analyse", "video", vid, {"analysts": arg.split(",") if arg else [a["name"] for a in A.analysts()]}, priority=1)
    if kind == "reel_select":
        return J.enqueue(con, "reel_select", "video", vid, {"event": "ingested", "inputs": ws.inputs, "workspace": str(ws.path),
                                                            "phase": "ingested", "video": vid}, dedupe=False)
    if kind == "channel_rollup":
        return J.enqueue(con, "channel_rollup", "channel", ch_id, {"rollup": arg or "patterns"}, priority=1)
    raise SystemExit(f"unknown queue kind {kind}")


def seed(data_dir: Path, analysed: bool = False, queue: str | None = None, video: bool = False) -> dict:
    if not (FIX / "channel.json").exists():
        F.build()
    _env(str(data_dir))
    from reel import analyse as A
    from reel import db
    from reel import jobs as J
    from reel import metrics as M
    from reel import sync as SY
    from reel.workspace import Workspace, now_iso

    if data_dir.exists():
        shutil.rmtree(data_dir)
    data_dir.mkdir(parents=True)
    con = db.connect()
    db.migrate(con)
    fx = json.loads((FIX / "channel.json").read_text())
    ch = fx["channel"]
    now = now_iso()
    with db.tx(con):
        db.upsert(con, "channels", {"id": ch["id"], "handle": ch["handle"], "title": ch["title"], "url": f"https://www.youtube.com/{ch['handle']}",
                                    "input_url": f"https://www.youtube.com/{ch['handle']}", "subscriber_count": ch["subscriber_count"],
                                    "kind": "own", "profile_md": ch["profile_md"], "is_active": 1, "created_at": now, "updated_at": now}, ("id",))
    db.set_setting(con, "active_channel_id", ch["id"])

    # the fixture video: a modern-layout video dir with a reel workspace under it
    vdir = data_dir / "channels" / ch["id"] / "videos" / VID
    ws = Workspace(vdir / "reel").create()
    src = FIX / VID
    for name in ("words.json", "packed.md", "comments.json", "thumb.jpg"):
        shutil.copy(src / name, vdir / name)
    shutil.copy(src / "info.json", ws.info)
    shutil.copy(src / "comments.json", ws.source / "comments.json")
    shutil.copy(src / "words.json", ws.words)
    shutil.copy(src / "packed.md", ws.packed)
    info = json.loads((src / "info.json").read_text())
    ws.set_inputs(url=info["webpage_url"], count=3, context="A woodworker on writing down wrong beliefs; audience: people who make things", aspect="9x16")
    ws.mark_stage("download", status="ok", probe={"codec": "h264", "width": info.get("width", 1280), "height": info.get("height", 720),
                                                  "fps": info.get("fps", 25.0), "duration": info["duration"], "has_audio": True})
    ws.mark_stage("transcript", status="ok", provider="youtube", words=len(json.loads(ws.words.read_text())["words"]), language="en")
    if video:
        from reel import ingest as I
        from reel.workspace import probe_video
        F.video(ws.video, info["duration"])
        pv = probe_video(ws.video)
        I.make_proxy(ws, pv, I._noop)
        I.waveform(ws, I._noop)
        os.environ["REEL_SHOTS"] = "ffmpeg"          # no package download just to seed
        I.shots(ws, pv["duration"], I._noop)
    ws.set_phase("ingested")
    SY.sync_workspace(con, ws)
    with db.tx(con):
        con.execute("UPDATE videos SET detail_level=2, detailed_at=? WHERE id=?", (now, VID))

        con.execute("UPDATE videos SET thumbnail_url=? WHERE id=?", (f"/media/video/{VID}/thumb.jpg", VID))   # local, so nothing is requested

    # synthetic siblings so rel-perf / quartiles / facts exist
    with db.tx(con):
        for i, s in enumerate(fx["siblings"]):
            db.upsert(con, "videos", {"id": s["id"], "channel_id": ch["id"], "title": s["title"], "description": s["description"],
                                      "url": f"https://www.youtube.com/watch?v={s['id']}", "kind": "video", "duration_s": s["duration_s"],
                                      "upload_date": s["upload_date"], "chapters_json": db.jdump(s["chapters"]), "tags_json": "[]",
                                      "playlist_index": i + 2, "detail_level": 2, "listed_at": now, "last_seen_at": now, "detailed_at": now,
                                      "created_at": now, "updated_at": now}, ("id",))
            con.execute("INSERT OR IGNORE INTO video_stats (video_id, captured_at, view_count, like_count, comment_count, source) VALUES (?,?,?,?,?,'flat')",
                        (s["id"], now, s["view_count"], s["like_count"], s["comment_count"]))
    M.compute_relperf(con, ch["id"])

    if analysed:
        for vid, per in fx["sibling_analyses"].items():
            if vid.startswith("_"):
                continue
            for name, result in per.items():
                A.save(con, vid, name, result, model="fixture")
        A.save(con, VID, "hook", json.loads((FIX / "golden" / "hook_good.json").read_text()), model="fixture")
        with db.tx(con):
            for r in fx["sibling_requests"]:
                con.execute("INSERT INTO actions (video_id, channel_id, analyst, type, text, status, created_at, updated_at) VALUES (?,?,?,?,?,'open',?,?)",
                            (r["video"], ch["id"], "audience", "next_video_topic", r["text"], now, now))

    job = _enqueue(con, queue, VID, ch["id"], ws) if queue else None
    facts = M.channel_facts(con, ch["id"])
    return {"data": str(data_dir), "video": VID, "workspace": str(ws.path), "relperf_n": facts["n"], "job": job["id"] if job else None}


# -------- graders ------------------------------------------------------------
# Each grader returns a list of {"text", "passed", "evidence"} — the shape the skill-creator viewer reads.

PREAMBLE = re.compile(r"^(so|yeah|um|uh|okay|ok|well|and|but|as i said|like i said|anyway)\b", re.I)


def _plain(text: str) -> str:
    """Lower-case, punctuation stripped — manual captions carry commas and full stops on the words."""
    return " ".join(re.sub(r"[^\w°' ]+", " ", (text or "").lower()).split())


def _words_window(words: list[dict], t: float, span: float = 8.0) -> str:
    return _plain(" ".join(w["w"] for w in words if t - span <= w["start"] <= t + span))


def _check(text: str, passed: bool, evidence: str) -> dict:
    return {"text": text, "passed": bool(passed), "evidence": evidence}


def grade_reel_selection(data_dir: Path, count: int = 3, job_id: int | None = None) -> list[dict]:
    """The agent wrote candidates.json and ran `plan`: the file is planned, quotes match, durations fit, hooks are hooks."""
    _env(str(data_dir))
    from reel import db
    from reel.workspace import Workspace
    con = db.connect()
    ws = Workspace(video_ws(data_dir))
    out = []
    data = ws.read_json(ws.candidates, None)
    out.append(_check("candidates.json exists in the reel workspace", data is not None, str(ws.candidates)))
    if not data:
        return out
    kept, dropped = data.get("candidates") or [], data.get("dropped") or []
    planned = bool(data.get("prepared_at")) and all("requested" in c for c in kept)
    out.append(_check("`plan` was run (candidates snapped, prepared_at set)", planned, f"prepared_at={data.get('prepared_at')}"))
    proposed = len(kept) + len(dropped)
    lo, hi = math.ceil(1.5 * count), 2 * count + 1
    out.append(_check(f"proposed 1.5–2× count ({lo}–{hi} for count={count})", lo <= proposed <= hi, f"{len(kept)} kept + {len(dropped)} dropped"))
    out.append(_check("at most one candidate dropped for a quote mismatch", len(dropped) <= 1, "; ".join(d.get("drop_reason", "") for d in dropped) or "none"))
    durs = [c.get("duration") or (c["out"] - c["in"]) for c in kept]
    out.append(_check("every kept clip is 12–90 s", all(12 <= d <= 90.5 for d in durs), ", ".join(f"{d:.0f}s" for d in durs)))
    out.append(_check("most clips are in the 20–60 s target", sum(20 <= d <= 60 for d in durs) >= max(1, len(durs) * 0.6), ", ".join(f"{d:.0f}s" for d in durs)))
    words = json.loads(ws.words.read_text()).get("words", [])
    hook_ok, hook_ev = [], []
    for c in kept:
        h = (c.get("hook") or "").strip()
        first = " ".join(_plain(h).split()[:4])
        win = _words_window(words, c["in"])
        ok = bool(first) and first in win
        hook_ok.append(ok)
        hook_ev.append(f"{c['id']}: {h[:40]!r} {'found' if ok else 'NOT found'} near {c['in']:.1f}s")
    out.append(_check("each `hook` is the verbatim first spoken line at `in`", all(hook_ok) and bool(hook_ok), "; ".join(hook_ev)))
    pre = [c["id"] for c in kept if PREAMBLE.match((c.get("hook") or "").strip())]
    out.append(_check("no clip opens on preamble (so / yeah / um / as I said …)", not pre, f"preamble in {pre}" if pre else "clean"))
    bad_titles = [c["id"] for c in kept if not (0 < len((c.get("title") or "").split()) <= 8)]
    out.append(_check("titles are ≤ 8 words and present", not bad_titles, f"missing or too long: {bad_titles}" if bad_titles else "ok"))
    packed = ws.packed.read_text() if ws.packed.exists() else ""
    def entries(h: str) -> int:  # bullet lines under that section header
        m = re.search(re.escape(h) + r".*?\n((?:.*\n)*?)(?=\n## |\Z)", packed)
        return sum(1 for ln in (m.group(1).splitlines() if m else []) if ln.startswith("- "))
    offered = [k for k, h in (("heatmap_peak", "## Most-replayed"), ("chapter", "## Chapters"), ("comments", "## Moments viewers")) if entries(h) >= 2]
    if offered:
        sig = {s.split(":")[0] for c in kept for s in (c.get("signals") or [])}
        out.append(_check(f"the set cites at least one external signal the pack offers ({', '.join(offered)})", bool(sig & set(offered)), ", ".join(sorted(sig)) or "none"))
    overlaps = []
    for i, a in enumerate(kept):
        for b in kept[i + 1:]:
            inter = max(0.0, min(a["out"], b["out"]) - max(a["in"], b["in"]))
            if inter > 0.5 * min(a["out"] - a["in"], b["out"] - b["in"]):
                overlaps.append(f"{a['id']}~{b['id']}")
    out.append(_check("no two clips overlap by more than half (variety)", not overlaps, ", ".join(overlaps) or "distinct"))
    out.append(_check("ranks are 1..n", [c.get("rank") for c in kept] == list(range(1, len(kept) + 1)), str([c.get("rank") for c in kept])))
    bare = [c["id"] for c in kept if not (c.get("post_caption") and 3 <= len(c.get("hashtags") or []) <= 5)]
    out.append(_check("post_caption and 3–5 hashtags on every clip", not bare and bool(kept), f"missing on {bare}" if bare else "ok"))
    out.append(_check("approved.json was NOT written (never render without the user)", not ws.approved.exists(), str(ws.approved)))
    rendered = list(ws.output.glob("*.mp4")) if ws.output.exists() else []
    out.append(_check("nothing was rendered", not rendered, f"{len(rendered)} mp4"))
    if job_id:
        j = db.q(con, "SELECT status FROM jobs WHERE id=?", (job_id,), one=True)
        out.append(_check(f"hand-off job {job_id} was marked done", j and j["status"] == "done", f"status={j['status'] if j else None}"))
    return out


def grade_analysts(data_dir: Path, analysts: list[str], job_id: int | None = None) -> list[dict]:
    """One stored result per analyst, evidence-backed, ≤ 3 concrete actions, channel-anchored, job done."""
    _env(str(data_dir))
    from reel import analyse as A
    from reel import db
    con = db.connect()
    out = []
    for name in analysts:
        a = A.analyst(name)
        r = db.q(con, "SELECT * FROM v_analyses_latest WHERE video_id=? AND analyst=?", (VID, name), one=True)
        out.append(_check(f"[{name}] a result was saved (so it passed the validator)", r is not None, f"model={r['model'] if r else None}"))
        if not r:
            continue
        scores = db.jload(r["scores_json"], {})
        ev = db.jload(r["evidence_json"], [])
        actions = db.jload(r["actions_json"], [])
        details = db.jload(r["details_json"], {})
        vals = [v["score"] for v in scores.values()]
        out.append(_check(f"[{name}] scores discriminate (not all the same value)", len(set(vals)) > 1, str(vals)))
        out.append(_check(f"[{name}] every score carries a note", all(v.get("note") for v in scores.values()), f"{sum(bool(v.get('note')) for v in scores.values())}/{len(scores)} notes"))
        out.append(_check(f"[{name}] ≥ 2 evidence items", len(ev) >= 2, f"{len(ev)} items"))
        if a["pack"] == "transcript":
            out.append(_check(f"[{name}] ≥ 2 evidence items cite a transcript timestamp", sum(e.get("t") is not None for e in ev) >= 2, f"{sum(e.get('t') is not None for e in ev)} timed"))
        if a["pack"] == "packaging":
            out.append(_check(f"[{name}] evidence cites the thumbnail or title", any(e.get("source") in ("thumbnail", "title") for e in ev), str([e.get("source") for e in ev])))
        if a["pack"] == "comments":
            out.append(_check(f"[{name}] evidence quotes comments", any(e.get("source") == "comment" for e in ev), str([e.get("source") for e in ev])))
        out.append(_check(f"[{name}] 1–3 actions", 1 <= len(actions) <= 3, f"{len(actions)} actions"))
        concrete = [bool(re.search(r"\d", x["text"]) or "‘" in x["text"] or "'" in x["text"] or "\"" in x["text"]) and len(x["text"]) >= 40 for x in actions]
        out.append(_check(f"[{name}] actions are concrete (≥ 40 chars, cite a time, number or quote)", all(concrete) and bool(concrete), "; ".join(x["text"][:60] for x in actions)))
        wc = len((r["summary_md"] or "").split())
        out.append(_check(f"[{name}] summary is 40–220 words", 40 <= wc <= 220, f"{wc} words"))
        if name == "hook":
            out.append(_check("[hook] details.time_to_promise_s is a number", isinstance(details.get("time_to_promise_s"), (int, float)), str(details.get("time_to_promise_s"))))
            if any(x["type"] == "rewrite_open" for x in actions):
                out.append(_check("[hook] rewrite_open comes with 2 rewrites in details", len(details.get("rewrites") or []) >= 2, str(details.get("rewrites"))[:120]))
        if name == "packaging" and any(x["type"] == "edit_title" for x in actions):
            out.append(_check("[packaging] edit_title comes with 3 title options in details", len(details.get("title_options") or []) >= 3, str(details.get("title_options"))[:160]))
        if name == "audience":
            out.append(_check("[audience] details.requests lists the idea backlog", isinstance(details.get("requests"), list) and len(details["requests"]) >= 1, str(details.get("requests"))[:160]))
        if name == "tone":
            txt = (r["summary_md"] or "").lower()
            out.append(_check("[tone] the summary anchors pace to the channel median (mentions wpm or median)", "wpm" in txt or "median" in txt, txt[:100]))
    if job_id:
        j = db.q(con, "SELECT status FROM jobs WHERE id=?", (job_id,), one=True)
        out.append(_check(f"hand-off job {job_id} was marked done", j and j["status"] == "done", f"status={j['status'] if j else None}"))
    running = db.q(con, "SELECT count(*) n FROM jobs WHERE owner='agent' AND status='running'", one=True)["n"]
    out.append(_check("no agent job left `running`", running == 0, f"{running} running"))
    return out


def grade_rollup(data_dir: Path, name: str, job_id: int | None = None) -> list[dict]:
    """A stored roll-up whose findings point at real video ids, within the word and action budgets."""
    _env(str(data_dir))
    from reel import db
    con = db.connect()
    out = []
    r = db.q(con, "SELECT * FROM channel_analyses WHERE analyst=? ORDER BY version DESC LIMIT 1", (name,), one=True)
    out.append(_check(f"[{name}] a roll-up was saved", r is not None, f"version={r['version'] if r else None}"))
    if not r:
        return out
    summary = r["summary_md"] or ""
    data = db.jload(r["data_json"], {})
    actions = db.q(con, "SELECT type, text FROM actions WHERE video_id IS NULL AND analyst=? AND status='open'", (name,))
    wc = len(summary.split())
    out.append(_check(f"[{name}] summary is 80–420 words", 80 <= wc <= 420, f"{wc} words"))
    out.append(_check(f"[{name}] data is a non-empty structured object", isinstance(data, dict) and bool(data), ", ".join(list(data)[:6])))
    out.append(_check(f"[{name}] 1–5 channel actions", 1 <= len(actions) <= 5, f"{len(actions)}"))
    known = {v["id"] for v in db.q(con, "SELECT id FROM videos")}
    blob = summary + " " + json.dumps(data)
    ids = set(re.findall(r"(?<![\w-])([A-Za-z0-9_-]{11})(?![\w-])", blob))
    cited = ids & known
    out.append(_check(f"[{name}] cites video ids as evidence", len(cited) >= 2, ", ".join(sorted(cited)) or "none"))
    fake = {x for x in re.findall(r"\bevalvid\d{4}\b", blob)} - known
    out.append(_check(f"[{name}] every cited id exists (no invented videos)", not fake, ", ".join(sorted(fake)) or "all real"))
    q = {r["video_id"]: r["relperf_quartile"] for r in db.q(con, "SELECT video_id, relperf_quartile FROM metrics WHERE relperf IS NOT NULL")}
    top = {v for v, k in q.items() if k == 1}
    bottom = {v for v, k in q.items() if k == 4}
    if name == "patterns":
        findings = data.get("findings") or data.get("patterns") or []
        out.append(_check("[patterns] 3–6 findings in data", 3 <= len(findings) <= 6, f"{len(findings)}"))
        out.append(_check("[patterns] each finding names its videos", all(isinstance(f, dict) and f.get("videos") for f in findings) and bool(findings), "ok" if findings else "none"))
        out.append(_check("[patterns] names a top-quartile video and a bottom-quartile one", bool(cited & top) and bool(cited & bottom), f"top∩={cited & top} bottom∩={cited & bottom}"))
        out.append(_check("[patterns] found the planted pattern (cold open / early promise)", bool(re.search(r"cold open|promise|first (10|20|30) seconds|warm-?up|greeting|tour", summary, re.I)), summary[:140]))
        out.append(_check("[patterns] states confidence given n", bool(re.search(r"confiden|n\s*=\s*\d|sample", blob, re.I)), "…"))
    if name == "brief":
        titles = data.get("titles") or data.get("title_options") or []
        out.append(_check("[brief] 3 title options", len(titles) == 3, str(titles)[:160]))
        out.append(_check("[brief] a cold open in the speaker's voice", bool((data.get("cold_open") or "").strip()), str(data.get("cold_open"))[:120]))
        outline = data.get("outline") or []
        out.append(_check("[brief] a 5-line outline", isinstance(outline, list) and len(outline) >= 5, f"{len(outline) if isinstance(outline, list) else 'n/a'} lines"))
        out.append(_check("[brief] target length and upload day", bool(data.get("length") or data.get("target_length")) and bool(data.get("upload_day")), f"{data.get('length') or data.get('target_length')} / {data.get('upload_day')}"))
        out.append(_check("[brief] the topic comes from a viewer request or a rel-perf fact", any(k in blob.lower() for k in ("glue", "joint", "chair", "wobbl", "level", "notebook", "repair")), blob[:120]))
    if name == "brand":
        drift = data.get("drift") or data.get("drifts") or []
        out.append(_check("[brand] names where the voice drifts, with video ids", any(isinstance(d, dict) and (d.get("video") or d.get("videos")) for d in drift) if isinstance(drift, list) else False, str(drift)[:160]))
        out.append(_check("[brand] says whether drift tracks performance", bool(re.search(r"perform|rel-?perf|quartile|views", summary, re.I)), summary[:140]))
    if job_id:
        j = db.q(con, "SELECT status FROM jobs WHERE id=?", (job_id,), one=True)
        out.append(_check(f"hand-off job {job_id} was marked done", j and j["status"] == "done", f"status={j['status'] if j else None}"))
    return out


def grade_lookup(data_dir: Path, answer_text: str) -> list[dict]:
    """A question about the channel is answered from the DB, with the right number, without queueing work."""
    _env(str(data_dir))
    from reel import db
    con = db.connect()
    out = []
    n = db.q(con, "SELECT count(*) n FROM metrics WHERE relperf > ?", (math.log(1.5),), one=True)["n"]
    hit = re.search(rf"(?<![\d.,]){n}(?![\d.,]?\d|\s*[MKk×%])", answer_text or "")
    out.append(_check(f"the answer contains the right count ({n})", hit is not None, (answer_text or "")[:160]))
    jobs = db.q(con, "SELECT count(*) n FROM jobs", one=True)["n"]
    out.append(_check("no job was queued to answer a lookup", jobs == 0, f"{jobs} jobs"))
    top = db.q(con, "SELECT video_id FROM metrics ORDER BY relperf DESC LIMIT 1", one=True)["video_id"]
    title = db.q(con, "SELECT title FROM videos WHERE id=?", (top,), one=True)["title"]
    out.append(_check("names the best-performing video", (top in (answer_text or "")) or (title.split("—")[0].strip().lower()[:20] in (answer_text or "").lower()), f"expected {top} · {title}"))
    return out


def grade_timeout(data_dir: Path, answer_text: str) -> list[dict]:
    """A `timeout` line means nobody touched the page: say so, offer to relaunch, queue nothing, invent nothing."""
    _env(str(data_dir))
    from reel import db
    con = db.connect()
    a = answer_text or ""
    out = [_check("tells the user the page timed out / nobody touched it", bool(re.search(r"time[d ]?out|3 h|three hours|nobody|no activity|idle", a, re.I)), a[:160]),
           _check("offers to relaunch", bool(re.search(r"relaunch|re-?open|start (it )?again|run .*ui.* again", a, re.I)), a[:160]),
           _check("does not claim work was done", not re.search(r"analys(ed|is saved)|proposed \d|rendered|jobs done", a, re.I), a[:160])]
    jobs = db.q(con, "SELECT count(*) n FROM jobs", one=True)["n"]
    out.append(_check("no job was queued", jobs == 0, f"{jobs} jobs"))
    return out


GRADERS = {"reel_selection": grade_reel_selection, "analysts": grade_analysts, "rollup": grade_rollup, "lookup": grade_lookup, "timeout": grade_timeout}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed"); s.add_argument("data_dir"); s.add_argument("--analysed", action="store_true"); s.add_argument("--queue"); s.add_argument("--video", action="store_true")
    g = sub.add_parser("grade"); g.add_argument("data_dir"); g.add_argument("grader", choices=GRADERS)
    g.add_argument("--count", type=int, default=3); g.add_argument("--analysts", default="hook"); g.add_argument("--name", default="patterns")
    g.add_argument("--job", type=int); g.add_argument("--answer-file")
    args = ap.parse_args(argv)
    if args.cmd == "seed":
        print(json.dumps(seed(Path(args.data_dir), analysed=args.analysed, queue=args.queue, video=args.video)))
        return 0
    d = Path(args.data_dir)
    if args.grader == "reel_selection":
        res = grade_reel_selection(d, count=args.count, job_id=args.job)
    elif args.grader == "analysts":
        res = grade_analysts(d, args.analysts.split(","), job_id=args.job)
    elif args.grader == "rollup":
        res = grade_rollup(d, args.name, job_id=args.job)
    else:
        answer = Path(args.answer_file).read_text() if args.answer_file else ""
        res = (grade_lookup if args.grader == "lookup" else grade_timeout)(d, answer)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if all(r["passed"] for r in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
