"""Channels and videos: listing, tiered fetching, stats snapshots.

    T0  flat listing        yt-dlp --flat-playlist on /videos, /shorts, /streams — ids, titles,
                            durations, view counts. ~8 s for 450 videos. Every open, daily.
    T1  detail              slim info + thumbnail + captions → words/packed + comments + signals
                            + metrics. ~0.5 MB and ~10 s per video. On click / when analysis is queued.
    T2  audio               audio-only download + local Whisper when there are no captions.
    T3  reel                the full ingest (video, proxy, waveform, shots) into <video dir>/reel/.

Layout: data/channels/<UC…>/videos/<video id>/  (thumb.jpg info.json subs.*.json3
comments.json words.json packed.md signals.json metrics.json reel/)
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import db
from . import ingest as I
from . import metrics as M
from . import transcript as T
from .workspace import Workspace, now_iso, require_binary, run, video_id_from_url

Progress = Callable[[str, str], None]
TABS = ("videos", "shorts", "streams")
STATS_MIN_INTERVAL_H = 6
DETAIL_TTL_DAYS = 7


def _noop(step: str, msg: str) -> None:
    print(f"[{step}] {msg}", flush=True)


# -------- paths --------------------------------------------------------------


def rel_path(p: Path) -> str:
    """Path relative to the data dir when inside it, else absolute (legacy workspaces)."""
    try:
        return str(Path(p).resolve().relative_to(db.DATA_DIR.resolve()))
    except ValueError:
        return str(Path(p).resolve())


def abs_path(s: str) -> Path:
    p = Path(s)
    return p if p.is_absolute() else db.DATA_DIR / p


def channel_dir(channel_id: str) -> Path:
    return db.DATA_DIR / "channels" / channel_id


def video_dir(con, video_id: str) -> Path:
    r = db.q(con, "SELECT channel_id, dir_path FROM videos WHERE id=?", (video_id,), one=True)
    if not r:
        raise RuntimeError(f"unknown video {video_id} — add its channel first (reel.py channel add <url>)")
    if r["dir_path"]:
        return abs_path(r["dir_path"])
    return channel_dir(r["channel_id"]) / "videos" / video_id


def reel_workspace(con, video_id: str) -> Workspace:
    """The reel workspace for a video: a legacy `workspaces/shorts-<id>` if one exists, else <video dir>/reel."""
    r = db.q(con, "SELECT workspace_path FROM reel_runs WHERE video_id=? ORDER BY updated_at DESC LIMIT 1", (video_id,), one=True)
    if r:
        p = abs_path(r["workspace_path"])
        if (p / "state.json").exists():
            return Workspace(p)
    return Workspace(video_dir(con, video_id) / "reel")


# -------- url normalisation --------------------------------------------------

CHANNEL_RE = re.compile(r"youtube\.com/(@[\w.\-]+|channel/UC[\w\-]+|c/[^/?#]+|user/[^/?#]+)", re.I)


def normalise_channel_url(url: str) -> tuple[str, str | None]:
    """→ (base url without tab, channel_id if already known). Derives the channel from a video URL."""
    url = url.strip()
    m = CHANNEL_RE.search(url)
    if m:
        seg = m.group(1)
        base = f"https://www.youtube.com/{seg}"
        cid = seg.split("/", 1)[1] if seg.startswith("channel/") else None
        return base, cid
    if re.match(r"^UC[\w\-]{20,}$", url):
        return f"https://www.youtube.com/channel/{url}", url
    if re.match(r"^@[\w.\-]+$", url):
        return f"https://www.youtube.com/{url}", None
    if video_id_from_url(url):
        require_binary("yt-dlp")
        proc = run(["yt-dlp", "--skip-download", "--no-playlist", "--no-warnings", "--print", "%(channel_id)s\t%(channel_url)s", url],
                   check=False, timeout=90)
        line = (proc.stdout.strip().splitlines() or [""])[0]
        if "\t" in line:
            cid, curl = line.split("\t", 1)
            if cid and cid != "NA":
                return f"https://www.youtube.com/channel/{cid}", cid
        raise RuntimeError("could not derive the channel from that video URL")
    raise RuntimeError("not a YouTube channel URL (expected youtube.com/@handle, /channel/UC…, /c/…, or a video URL)")


# -------- T0: flat listing ---------------------------------------------------


def list_tab(base: str, tab: str, limit: int | None = None) -> dict:
    cmd = ["yt-dlp", "--flat-playlist", "-J", "--no-warnings", "--extractor-args", "youtubetab:approximate_date"]
    if limit:
        cmd += ["--playlist-items", f"1:{limit}"]
    cmd.append(f"{base}/{tab}")
    proc = run(cmd, check=False, timeout=600)
    if proc.returncode != 0 or not proc.stdout.strip():
        err = (proc.stderr or "").strip()
        if "does not have a" in err or "This channel does not have" in err or "not have a" in err:
            return {}
        raise RuntimeError(f"yt-dlp could not list {base}/{tab}: {err[-300:]}")
    return json.loads(proc.stdout)


def _kind_for(tab: str, entry: dict) -> str:
    if tab == "shorts":
        return "short"
    if tab == "streams" or entry.get("live_status") in ("was_live", "is_live", "post_live"):
        return "live"
    return "video"


def _availability(entry: dict) -> str:
    t = (entry.get("title") or "").strip().lower()
    if t in ("[private video]", "[deleted video]"):
        return "private" if "private" in t else "deleted"
    a = entry.get("availability")
    return a if a in ("public", "unlisted", "private", "needs_auth", "premium_only", "subscriber_only") else "public"


def _thumb(entry: dict) -> str | None:
    th = entry.get("thumbnails") or []
    if th:
        best = max(th, key=lambda t: (t.get("width") or 0))
        return best.get("url")
    vid = entry.get("id")
    return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else None


def _date8(s: str | None) -> str | None:
    if not s or not re.match(r"^\d{8}$", s):
        return None
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"


def _iso_from_ts(ts) -> str | None:
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z") if ts else None
    except (TypeError, ValueError, OverflowError):
        return None


def add_channel(con, url: str, progress: Progress = _noop, kind: str = "own", limit: int | None = None) -> dict:
    """Upsert the channel and list every tab. Returns the channel row."""
    require_binary("yt-dlp")
    base, cid = normalise_channel_url(url)
    progress("channel", f"listing {base}")
    now = now_iso()
    channel_row: dict | None = None
    total = 0
    seen: set[str] = set()
    for tab in TABS:
        data = list_tab(base, tab, limit)
        entries = [e for e in (data.get("entries") or []) if e and e.get("id")]
        if channel_row is None and data:
            cid = data.get("channel_id") or cid
            if not cid:
                raise RuntimeError("yt-dlp returned no channel_id for this URL")
            channel_row = {
                "id": cid, "handle": data.get("uploader_id") if str(data.get("uploader_id", "")).startswith("@") else None,
                "title": data.get("channel") or data.get("uploader") or data.get("title"),
                "description": data.get("description"), "url": f"https://www.youtube.com/channel/{cid}", "input_url": url,
                "thumbnail_url": _thumb(data), "subscriber_count": data.get("channel_follower_count"),
                "video_count": None, "kind": kind, "raw_json": json.dumps({k: data.get(k) for k in ("channel", "uploader_id", "channel_url", "tags", "playlist_count")}),
                "is_active": 1, "created_at": now, "last_listed_at": now, "updated_at": now,
            }
            with db.tx(con):
                db.upsert(con, "channels", channel_row, ("id",), keep=("handle", "title", "description", "thumbnail_url", "subscriber_count", "created_at"))
                con.execute("UPDATE channels SET kind=? WHERE id=? AND kind='own'", (kind, cid))
        if not data:
            continue
        progress("channel", f"{tab}: {len(entries)} entries")
        with db.tx(con):
            for idx, e in enumerate(entries):
                vid = e["id"]
                seen.add(vid)
                db.upsert(con, "videos", {
                    "id": vid, "channel_id": cid, "title": e.get("title") or vid, "url": f"https://www.youtube.com/watch?v={vid}",
                    "kind": _kind_for(tab, e), "availability": _availability(e), "duration_s": e.get("duration"),
                    "upload_date": _date8(e.get("upload_date")) or (_iso_from_ts(e.get("timestamp")) or "")[:10] or None,
                    "published_at": _iso_from_ts(e.get("timestamp")), "thumbnail_url": _thumb(e),
                    "playlist_index": idx if tab == "videos" else None, "listed_at": now, "last_seen_at": now,
                    "missing_count": 0, "created_at": now, "updated_at": now,
                }, ("id",), keep=("duration_s", "upload_date", "published_at", "thumbnail_url", "playlist_index", "created_at"))
                total += 1
        _snapshot_from_entries(con, entries, now, "flat")
    if channel_row is None:
        raise RuntimeError("no videos found — is that a channel URL?")
    with db.tx(con):
        # videos not in any tab this time
        con.execute("UPDATE videos SET missing_count=missing_count+1, updated_at=? WHERE channel_id=? AND last_seen_at<>?", (now, cid, now))
        con.execute("UPDATE videos SET availability='unavailable' WHERE channel_id=? AND missing_count>=2 AND availability='public'", (cid,))
        con.execute("UPDATE channels SET video_count=(SELECT count(*) FROM videos WHERE channel_id=? AND kind='video'), last_listed_at=?, updated_at=? WHERE id=?",
                    (cid, now, now, cid))
    _channel_snapshot(con, cid, now)
    n = M.compute_relperf(con, cid)
    progress("channel", f"{total} videos listed · rel-perf on {n}")
    if not db.setting(con, "active_channel_id"):
        db.set_setting(con, "active_channel_id", cid)
    return db.q(con, "SELECT * FROM channels WHERE id=?", (cid,), one=True)


def _snapshot_from_entries(con, entries: list[dict], now: str, source: str) -> int:
    """One stats row per video unless the latest is younger than STATS_MIN_INTERVAL_H."""
    cutoff = _hours_ago(STATS_MIN_INTERVAL_H)
    n = 0
    with db.tx(con):
        for e in entries:
            vid = e.get("id")
            views = e.get("view_count")
            if not vid or views is None:
                continue
            last = con.execute("SELECT captured_at FROM video_stats WHERE video_id=? ORDER BY captured_at DESC LIMIT 1", (vid,)).fetchone()
            if last and last[0] > cutoff and source == "flat":
                continue
            con.execute("INSERT OR IGNORE INTO video_stats (video_id, captured_at, view_count, like_count, comment_count, source) VALUES (?,?,?,?,?,?)",
                        (vid, now, views, e.get("like_count"), e.get("comment_count"), source))
            n += 1
    return n


def _channel_snapshot(con, cid: str, now: str) -> None:
    row = db.q(con, """SELECT sum(s.view_count) v, sum(s.like_count) l, sum(s.comment_count) c FROM videos x
                        JOIN v_video_latest_stats s ON s.video_id=x.id WHERE x.channel_id=?""", (cid,), one=True) or {}
    ch = db.q(con, "SELECT subscriber_count, video_count FROM channels WHERE id=?", (cid,), one=True) or {}
    with db.tx(con):
        con.execute("INSERT OR IGNORE INTO channel_stats (channel_id, captured_at, subscriber_count, video_count, total_views, total_likes, total_comments) VALUES (?,?,?,?,?,?,?)",
                    (cid, now, ch.get("subscriber_count"), ch.get("video_count"), row.get("v"), row.get("l"), row.get("c")))


def _hours_ago(h: float) -> str:
    from datetime import timedelta
    return (datetime.now(timezone.utc) - timedelta(hours=h)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def refresh_listing(con, channel_id: str, progress: Progress = _noop) -> dict:
    ch = db.q(con, "SELECT * FROM channels WHERE id=?", (channel_id,), one=True)
    if not ch:
        raise RuntimeError(f"unknown channel {channel_id}")
    return add_channel(con, ch["url"], progress, kind=ch["kind"])


# -------- T1: detail ---------------------------------------------------------


def fetch_detail(con, video_id: str, progress: Progress = _noop, language: str | None = None, force: bool = False) -> dict:
    """Metadata + thumbnail + captions + comments + signals + metrics, no video download."""
    v = db.q(con, "SELECT * FROM videos WHERE id=?", (video_id,), one=True)
    if not v:
        raise RuntimeError(f"unknown video {video_id}")
    vdir = video_dir(con, video_id)
    vdir.mkdir(parents=True, exist_ok=True)
    url = v["url"]
    info_path = vdir / "info.json"
    fresh = v["detailed_at"] and v["detailed_at"] > _hours_ago(DETAIL_TTL_DAYS * 24)
    if info_path.exists() and fresh and not force:
        info = json.loads(info_path.read_text())
        client = None
        progress("probe", "cached metadata")
    else:
        progress("probe", f"reading metadata for {v['title'][:60]}")
        full, client = I.probe(url)
        info = I.slim_info(full)
        info["timestamp"] = full.get("timestamp")
        info["live_status"] = full.get("live_status")
        info["thumbnails"] = [t for t in (full.get("thumbnails") or []) if t.get("url", "").endswith(".jpg") or t.get("url", "").endswith(".webp")][-3:]
        info["categories"] = full.get("categories")
        info_path.write_text(json.dumps(info, ensure_ascii=False))
    now = now_iso()
    with db.tx(con):
        db.upsert(con, "videos", {
            "id": video_id, "channel_id": v["channel_id"], "title": info.get("title") or v["title"], "description": info.get("description"),
            "url": url, "availability": "public", "duration_s": info.get("duration"), "upload_date": _date8(info.get("upload_date")),
            "published_at": _iso_from_ts(info.get("timestamp")), "language": info.get("language"),
            "width": info.get("width"), "height": info.get("height"), "fps": info.get("fps"),
            "thumbnail_url": v["thumbnail_url"] or _thumb(info), "tags_json": db.jdump(info.get("tags")),
            "chapters_json": db.jdump(info.get("chapters")), "heatmap_json": db.jdump(info.get("heatmap")),
            "caption_langs_json": json.dumps({"auto": info.get("auto_caption_langs", []), "manual": info.get("manual_caption_langs", [])}),
            "raw_json": json.dumps(info, ensure_ascii=False), "detail_level": max(1, v["detail_level"]),
            "dir_path": rel_path(vdir), "detailed_at": now, "listed_at": v["listed_at"], "last_seen_at": now,
            "created_at": v["created_at"], "updated_at": now,
        }, ("id",), keep=("thumbnail_url", "upload_date", "duration_s"))
        if info.get("view_count") is not None:
            con.execute("INSERT OR IGNORE INTO video_stats (video_id, captured_at, view_count, like_count, comment_count, source) VALUES (?,?,?,?,?,'detail')",
                        (video_id, now, info.get("view_count"), info.get("like_count"), info.get("comment_count")))
    download_thumbnail(info, v["thumbnail_url"], vdir / "thumb.jpg", progress)

    # captions → words → transcript rows
    subs, lang, kind = I.download_captions(url, vdir, info, client, language, progress)
    words: list[dict] = []
    wpath = vdir / "words.json"
    if subs and not wpath.exists():
        words = T.words_from_json3(subs)
        translated = T.looks_translated(info, lang)
        data = T.word_json("youtube", lang, words, caption_kind=kind, translated=translated, spoken_language=info.get("language"))
        wpath.write_text(json.dumps(data, ensure_ascii=False))
    elif wpath.exists():
        data = json.loads(wpath.read_text())
        words = data.get("words", [])
    if words:
        save_transcript(con, video_id, vdir, data, progress)

    # comments
    cpath = I.download_comments(url, vdir, client, progress)
    comments = I.load_comments(cpath) if cpath else []
    if comments:
        save_comments(con, video_id, comments)

    sig = I.signals_data(info, comments)
    (vdir / "signals.json").write_text(json.dumps(sig, ensure_ascii=False))
    if words:
        (vdir / "packed.md").write_text(T.pack_markdown(info, words, "youtube", sig,
                                                        translated=lang if T.looks_translated(info, lang) else None))
    m = M.video_metrics(info, words)
    M.save_video_metrics(con, video_id, m)
    (vdir / "metrics.json").write_text(json.dumps(m))
    with db.tx(con):
        con.execute("UPDATE videos SET detail_level=2, updated_at=? WHERE id=?", (now_iso(), video_id))
    M.compute_relperf(con, v["channel_id"])
    progress("done", f"{len(words)} words · {len(comments)} comments · {len(sig['heatmap_peaks'])} replay peaks")
    return {"video": video_id, "words": len(words), "comments": len(comments), "captions": f"{kind}:{lang}" if lang else None, "dir": str(vdir)}


def download_thumbnail(info: dict, fallback_url: str | None, dest: Path, progress: Progress) -> Path | None:
    if dest.exists():
        return dest
    urls = [t.get("url") for t in (info.get("thumbnails") or []) if t.get("url")]
    vid = info.get("id")
    if vid:
        urls = [f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg", f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"] + urls[::-1]
    if fallback_url:
        urls.append(fallback_url)
    for u in urls:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                blob = r.read()
            if len(blob) < 2000:      # YouTube serves a tiny placeholder for missing maxres
                continue
            dest.write_bytes(blob)
            return dest
        except Exception:
            continue
    progress("thumbnail", "could not download a thumbnail")
    return None


def save_transcript(con, video_id: str, vdir: Path, data: dict, progress: Progress) -> int:
    import hashlib
    words = data.get("words", [])
    h = hashlib.sha256(json.dumps([(w["w"], w["start"]) for w in words]).encode()).hexdigest()[:16]
    existing = db.q(con, "SELECT id, words_hash FROM transcripts WHERE video_id=? AND is_current=1", (video_id,), one=True)
    if existing and existing["words_hash"] == h:
        return existing["id"]
    segs = T.phrases(words, gap=0.5, max_len=25.0)
    now = now_iso()
    with db.tx(con):
        con.execute("UPDATE transcripts SET is_current=0 WHERE video_id=?", (video_id,))
        con.execute("DELETE FROM transcripts WHERE video_id=? AND provider=? AND coalesce(language,'')=?",
                    (video_id, data.get("provider", "youtube"), data.get("language") or ""))
        cur = con.execute("""INSERT INTO transcripts (video_id, provider, caption_kind, language, translated, word_count, words_path, packed_path, words_hash, is_current, created_at)
                             VALUES (?,?,?,?,?,?,?,?,?,1,?)""",
                          (video_id, data.get("provider", "youtube"), data.get("caption_kind"), data.get("language"),
                           1 if data.get("translated") else 0, len(words), rel_path(vdir / "words.json"),
                           rel_path(vdir / "packed.md"), h, now))
        tid = cur.lastrowid
        con.execute("DELETE FROM transcript_segments WHERE video_id=?", (video_id,))
        con.executemany("INSERT INTO transcript_segments (transcript_id, video_id, idx, start_s, end_s, text) VALUES (?,?,?,?,?,?)",
                        [(tid, video_id, i, s["start"], s["end"], s["text"]) for i, s in enumerate(segs)])
    progress("transcript", f"{len(words)} words in {len(segs)} segments")
    return tid


def save_comments(con, video_id: str, comments: list[dict]) -> int:
    now = now_iso()
    rows = []
    for c in comments:
        if not c.get("id") or not c.get("text"):
            continue
        ts = [m.group(0) for m in I.TS_RE.finditer(c["text"])]
        rows.append((c["id"], video_id, c.get("parent"), c.get("author"), c.get("author_id"), 1 if c.get("author_is_uploader") else 0,
                     c["text"], int(c.get("like_count") or 0), 1 if c.get("is_pinned") else 0, 1 if c.get("is_favorited") else 0,
                     _iso_from_ts(c.get("timestamp")), c.get("time_text"), json.dumps(ts) if ts else None, now))
    with db.tx(con):
        con.executemany("""INSERT INTO comments (yt_id, video_id, parent_yt_id, author, author_id, author_is_uploader, text, like_count, is_pinned, is_favorited, published_at, time_text, video_timestamps_json, fetched_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(yt_id) DO UPDATE SET like_count=excluded.like_count, text=excluded.text, fetched_at=excluded.fetched_at""", rows)
    return len(rows)


# -------- T2: audio + whisper -----------------------------------------------


def fetch_audio_transcript(con, video_id: str, progress: Progress = _noop, language: str | None = None) -> dict:
    """When YouTube has no captions: audio-only download, local Whisper, then the same transcript rows."""
    from .workspace import SCRIPTS_DIR, which
    if not which("uv"):
        raise RuntimeError("uv is needed for local Whisper (https://astral.sh/uv)")
    v = db.q(con, "SELECT * FROM videos WHERE id=?", (video_id,), one=True)
    vdir = video_dir(con, video_id)
    vdir.mkdir(parents=True, exist_ok=True)
    audio = vdir / "audio.m4a"
    if not audio.exists():
        progress("audio", "downloading audio only")
        proc = run(["yt-dlp", "-f", "ba[ext=m4a]/ba", "--no-playlist", "--no-warnings", "-o", str(vdir / "audio.%(ext)s"), v["url"]],
                   check=False, timeout=1800)
        found = [p for p in vdir.glob("audio.*") if p.suffix not in (".part",)]
        if proc.returncode != 0 or not found:
            raise RuntimeError("audio download failed")
        audio = found[0]
    out = vdir / "words.json"
    progress("transcript", "running local Whisper (small) — first run downloads the model")
    cmd = ["uv", "run", "--quiet", str(SCRIPTS_DIR / "transcribe_local.py"), "--audio", str(audio), "--out", str(out)]
    if language and language != "auto":
        cmd += ["--language", language.split("-")[0]]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError("local Whisper failed: " + proc.stderr[-800:])
    data = json.loads(out.read_text())
    info = json.loads((vdir / "info.json").read_text()) if (vdir / "info.json").exists() else {"title": v["title"], "duration": v["duration_s"]}
    save_transcript(con, video_id, vdir, data, progress)
    sig = db.jload((vdir / "signals.json").read_text(), {}) if (vdir / "signals.json").exists() else I.signals_data(info, [])
    (vdir / "packed.md").write_text(T.pack_markdown(info, data["words"], data.get("provider", "local"), sig))
    M.save_video_metrics(con, video_id, M.video_metrics(info, data["words"]))
    try:
        audio.unlink()
    except OSError:
        pass
    return {"video": video_id, "words": len(data["words"])}


# -------- T3: reel workspace -------------------------------------------------


def seed_reel_workspace(con, video_id: str) -> Workspace:
    """Create <video dir>/reel and copy what T1 already fetched so ingest skips those steps."""
    ws = reel_workspace(con, video_id)
    ws.create()
    vdir = video_dir(con, video_id)
    pairs = [(vdir / "info.json", ws.info), (vdir / "comments.json", ws.source / "comments.json"),
             (vdir / "words.json", ws.words), (vdir / "packed.md", ws.packed)]
    pairs += [(p, ws.source / p.name) for p in vdir.glob("subs.*.json3")]
    for src, dst in pairs:
        if src.exists() and not dst.exists():
            shutil.copy(src, dst)
    return ws


def ensure_video(con, url: str, progress: Progress = _noop) -> str:
    """A bare video URL (chat entry): make sure its channel and row exist. Returns the video id."""
    vid = video_id_from_url(url)
    if not vid:
        raise RuntimeError("not a YouTube video URL")
    if db.q(con, "SELECT 1 FROM videos WHERE id=?", (vid,), one=True):
        return vid
    full, _client = I.probe(url)
    cid = full.get("channel_id")
    if not cid:
        raise RuntimeError("yt-dlp returned no channel_id")
    now = now_iso()
    if not db.q(con, "SELECT 1 FROM channels WHERE id=?", (cid,), one=True):
        with db.tx(con):
            db.upsert(con, "channels", {"id": cid, "handle": full.get("uploader_id") if str(full.get("uploader_id", "")).startswith("@") else None,
                                        "title": full.get("channel") or full.get("uploader"), "url": f"https://www.youtube.com/channel/{cid}",
                                        "input_url": url, "thumbnail_url": None, "is_active": 0, "created_at": now, "updated_at": now}, ("id",))
        progress("channel", f"new channel stub: {full.get('channel')} — run `channel add` to list all its videos")
    info = I.slim_info(full)
    vdir = channel_dir(cid) / "videos" / vid
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "info.json").write_text(json.dumps({**info, "timestamp": full.get("timestamp"), "thumbnails": (full.get("thumbnails") or [])[-3:]}, ensure_ascii=False))
    with db.tx(con):
        db.upsert(con, "videos", {"id": vid, "channel_id": cid, "title": info.get("title") or vid, "description": info.get("description"),
                                  "url": f"https://www.youtube.com/watch?v={vid}", "kind": "video", "duration_s": info.get("duration"),
                                  "upload_date": _date8(info.get("upload_date")), "published_at": _iso_from_ts(full.get("timestamp")),
                                  "language": info.get("language"), "thumbnail_url": _thumb(full), "tags_json": db.jdump(info.get("tags")),
                                  "chapters_json": db.jdump(info.get("chapters")), "heatmap_json": db.jdump(info.get("heatmap")),
                                  "raw_json": json.dumps(info, ensure_ascii=False), "detail_level": 1, "dir_path": rel_path(vdir),
                                  "listed_at": now, "last_seen_at": now, "detailed_at": now, "created_at": now, "updated_at": now}, ("id",))
        if info.get("view_count") is not None:
            con.execute("INSERT OR IGNORE INTO video_stats (video_id, captured_at, view_count, like_count, comment_count, source) VALUES (?,?,?,?,?,'detail')",
                        (vid, now, info.get("view_count"), info.get("like_count"), info.get("comment_count")))
    return vid


# -------- queries the UI/CLI need -------------------------------------------


def active_channel(con) -> dict | None:
    cid = db.setting(con, "active_channel_id")
    if cid:
        ch = db.q(con, "SELECT * FROM channels WHERE id=?", (cid,), one=True)
        if ch:
            return ch
    return db.q(con, "SELECT * FROM channels WHERE kind='own' AND is_active=1 ORDER BY created_at LIMIT 1", one=True)


SORTS = {"date": "coalesce(upload_date,'') DESC, coalesce(playlist_index, 999999) ASC",
         "views": "coalesce(view_count,-1) DESC", "relperf": "coalesce(relperf,-99) DESC",
         "score": "coalesce(score,-1) DESC, analysts_done DESC", "duration": "coalesce(duration_s,0) DESC"}


def list_videos(con, channel_id: str, sort: str = "date", kind: str | None = "video", q: str | None = None,
                quartile: int | None = None, needs: str | None = None, limit: int = 500, offset: int = 0) -> list[dict]:
    where = ["channel_id=?"]
    args: list = [channel_id]
    if kind and kind != "all":
        where.append("kind=?"); args.append(kind)
    where.append("availability IN ('public','unlisted')")
    if quartile:
        where.append("relperf_quartile=?"); args.append(quartile)
    if needs == "analysis":
        where.append("analysts_done=0")
    elif needs == "transcript":
        where.append("id NOT IN (SELECT video_id FROM transcripts WHERE is_current=1)")
    if q:
        where.append("id IN (SELECT video_id FROM videos_fts WHERE videos_fts MATCH ?)"); args.append(fts_query(q))
    sql = f"SELECT * FROM v_videos WHERE {' AND '.join(where)} ORDER BY {SORTS.get(sort, SORTS['date'])} LIMIT ? OFFSET ?"
    rows = db.q(con, sql, args + [limit, offset])
    for r in rows:
        r.pop("raw_json", None); r.pop("heatmap_json", None); r.pop("description", None)
        r["has_transcript"] = bool(r.pop("chapters_json", None) is not None or r["detail_level"] >= 2)
    return rows


def fts_query(text: str) -> str:
    """User text → a safe FTS5 query: quoted terms, implicit AND."""
    terms = [t for t in re.findall(r"[\w'\-]+", text) if t]
    return " ".join(f'"{t}"' for t in terms) or '""'


def search(con, text: str, where: str = "all", limit: int = 50) -> dict:
    fq = fts_query(text)
    out: dict = {"query": text}
    if where in ("all", "titles"):
        out["videos"] = db.q(con, """SELECT v.id, v.title, v.upload_date, snippet(videos_fts, 2, '[', ']', '…', 12) AS hit
                                     FROM videos_fts f JOIN videos v ON v.id=f.video_id WHERE videos_fts MATCH ? ORDER BY rank LIMIT ?""", (fq, limit))
    if where in ("all", "transcripts"):
        out["segments"] = db.q(con, """SELECT v.id, v.title, ts.start_s, ts.end_s, snippet(segments_fts, 0, '[', ']', '…', 14) AS hit
                                       FROM segments_fts f JOIN transcript_segments ts ON ts.id=f.rowid JOIN videos v ON v.id=ts.video_id
                                       WHERE segments_fts MATCH ? ORDER BY rank LIMIT ?""", (fq, limit))
    if where in ("all", "comments"):
        out["comments"] = db.q(con, """SELECT v.id, v.title, c.author, c.like_count, snippet(comments_fts, 0, '[', ']', '…', 14) AS hit
                                       FROM comments_fts f JOIN comments c ON c.id=f.rowid JOIN videos v ON v.id=c.video_id
                                       WHERE comments_fts MATCH ? ORDER BY rank LIMIT ?""", (fq, limit))
    return out


def video_detail(con, video_id: str) -> dict | None:
    v = db.q(con, "SELECT * FROM v_videos WHERE id=?", (video_id,), one=True)
    if not v:
        return None
    v["tags"] = db.jload(v.pop("tags_json"), [])
    v["chapters"] = db.jload(v.pop("chapters_json"), [])
    v["heatmap"] = db.jload(v.pop("heatmap_json"), [])
    v["caption_langs"] = db.jload(v.pop("caption_langs_json"), {})
    v.pop("raw_json", None)
    v["stats"] = db.q(con, "SELECT captured_at, view_count, like_count, comment_count FROM video_stats WHERE video_id=? ORDER BY captured_at", (video_id,))
    m = db.q(con, "SELECT * FROM metrics WHERE video_id=?", (video_id,), one=True)
    v["metrics"] = {**db.jload(m.pop("data_json"), {}), "relperf": m["relperf"], "relperf_quartile": m["relperf_quartile"]} if m else None
    v["transcript"] = db.q(con, "SELECT provider, caption_kind, language, translated, word_count FROM transcripts WHERE video_id=? AND is_current=1", (video_id,), one=True)
    v["comments"] = db.q(con, "SELECT author, text, like_count, author_is_uploader, video_timestamps_json FROM comments WHERE video_id=? AND parent_yt_id IS NULL ORDER BY like_count DESC LIMIT 25", (video_id,))
    for c in v["comments"]:
        c["timestamps"] = db.jload(c.pop("video_timestamps_json"), [])
    v["analyses"] = analyses_for(con, video_id)
    v["actions"] = db.q(con, "SELECT * FROM actions WHERE video_id=? ORDER BY status='open' DESC, id", (video_id,))
    v["reel"] = db.q(con, "SELECT * FROM reel_runs WHERE video_id=? ORDER BY updated_at DESC LIMIT 1", (video_id,), one=True)
    if v["reel"]:
        v["reel"]["clips"] = db.q(con, "SELECT * FROM reel_clips WHERE run_id=? ORDER BY rank, clip_id", (v["reel"]["id"],))
    v["jobs"] = [j for j in db.q(con, "SELECT id, kind, owner, status, progress_json, error, created_at FROM jobs WHERE target_type='video' AND target_id=? ORDER BY id DESC LIMIT 12", (video_id,))]
    for j in v["jobs"]:
        j["progress"] = db.jload(j.pop("progress_json"))
    vdir = video_dir(con, video_id)
    v["has_thumb"] = (vdir / "thumb.jpg").exists()
    v["has_packed"] = (vdir / "packed.md").exists()
    return v


def analyses_for(con, video_id: str) -> list[dict]:
    rows = db.q(con, "SELECT * FROM v_analyses_latest WHERE video_id=? ORDER BY analyst", (video_id,))
    for r in rows:
        r.pop("rn", None)
        for k in ("scores", "evidence", "actions", "details"):
            r[k] = db.jload(r.pop(f"{k}_json"), [] if k in ("evidence", "actions") else {})
    return rows
