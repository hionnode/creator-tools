"""YouTube Data API v3 — optional, key only (no OAuth). Used when YOUTUBE_API_KEY is set.

    videos.list           1 quota unit per 50 ids → a daily stats snapshot of 300 videos is ~6 units
    channels.list         1 unit: subscriber/video counts
    commentThreads.list   1 unit per 100 threads

The key is read from the environment (load_dotenv_keys puts it there); it is
sent only as a query parameter to googleapis.com and never printed or stored.
Without a key every caller falls back to yt-dlp.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Callable

from . import db
from . import metrics as M
from .workspace import now_iso

BASE = "https://www.googleapis.com/youtube/v3"
Progress = Callable[[str, str], None]


def available() -> bool:
    return bool(os.environ.get("YOUTUBE_API_KEY"))


def _get(resource: str, **params) -> dict:
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise RuntimeError("YOUTUBE_API_KEY is not set")
    qs = urllib.parse.urlencode({**params, "key": key})
    req = urllib.request.Request(f"{BASE}/{resource}?{qs}", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")[:300].replace(key, "…")
        raise RuntimeError(f"YouTube Data API {exc.code}: {body}") from None


def _iso_duration(s: str | None) -> float | None:
    if not s:
        return None
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s)
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return float(d * 86400 + h * 3600 + mi * 60 + se)


def snapshot_channel(con, channel_id: str, progress: Progress = lambda *a: None) -> dict:
    """Stats for every known video of the channel, 50 per call, plus the channel's counts."""
    ids = [r["id"] for r in db.q(con, "SELECT id FROM videos WHERE channel_id=? AND availability IN ('public','unlisted')", (channel_id,))]
    now = now_iso()
    n = 0
    for i in range(0, len(ids), 50):
        batch = ids[i:i + 50]
        data = _get("videos", part="statistics,contentDetails,snippet", id=",".join(batch), maxResults=50)
        with db.tx(con):
            for it in data.get("items", []):
                st = it.get("statistics", {})
                sn = it.get("snippet", {})
                cd = it.get("contentDetails", {})
                con.execute("INSERT OR IGNORE INTO video_stats (video_id, captured_at, view_count, like_count, comment_count, source) VALUES (?,?,?,?,?,'api')",
                            (it["id"], now, _int(st.get("viewCount")), _int(st.get("likeCount")), _int(st.get("commentCount"))))
                pub = sn.get("publishedAt")
                con.execute("""UPDATE videos SET published_at=coalesce(?, published_at), upload_date=coalesce(?, upload_date),
                               duration_s=coalesce(duration_s, ?), tags_json=coalesce(tags_json, ?), updated_at=? WHERE id=?""",
                            (pub, pub[:10] if pub else None, _iso_duration(cd.get("duration")), db.jdump(sn.get("tags")), now, it["id"]))
                n += 1
        progress("stats", f"{min(i + 50, len(ids))}/{len(ids)} videos")
    ch = _get("channels", part="statistics,snippet", id=channel_id).get("items") or []
    if ch:
        st = ch[0].get("statistics", {})
        with db.tx(con):
            con.execute("UPDATE channels SET subscriber_count=?, updated_at=? WHERE id=?", (_int(st.get("subscriberCount")), now, channel_id))
            row = db.q(con, """SELECT sum(s.view_count) v, sum(s.like_count) l, sum(s.comment_count) c FROM videos x
                               JOIN v_video_latest_stats s ON s.video_id=x.id WHERE x.channel_id=?""", (channel_id,), one=True) or {}
            con.execute("INSERT OR IGNORE INTO channel_stats (channel_id, captured_at, subscriber_count, video_count, total_views, total_likes, total_comments) VALUES (?,?,?,?,?,?,?)",
                        (channel_id, now, _int(st.get("subscriberCount")), _int(st.get("videoCount")), row.get("v"), row.get("l"), row.get("c")))
    M.compute_relperf(con, channel_id)
    return {"channel": channel_id, "videos": n, "source": "api", "captured_at": now}


def fetch_comments(con, video_id: str, max_threads: int = 300, progress: Progress = lambda *a: None) -> int:
    """Top-level comment threads by relevance → comments rows (same shape yt-dlp gives)."""
    from .channel import save_comments
    rows: list[dict] = []
    token = None
    while len(rows) < max_threads:
        params = dict(part="snippet", videoId=video_id, maxResults=100, order="relevance", textFormat="plainText")
        if token:
            params["pageToken"] = token
        try:
            data = _get("commentThreads", **params)
        except RuntimeError as exc:
            if "403" in str(exc) and "disabled" in str(exc).lower():
                progress("comments", "comments are disabled on this video")
                return 0
            raise
        for it in data.get("items", []):
            top = it["snippet"]["topLevelComment"]
            s = top["snippet"]
            rows.append({"id": top["id"], "parent": None, "author": s.get("authorDisplayName"),
                         "author_id": (s.get("authorChannelId") or {}).get("value"),
                         "author_is_uploader": False, "text": s.get("textDisplay") or s.get("textOriginal") or "",
                         "like_count": int(s.get("likeCount") or 0), "timestamp": _ts(s.get("publishedAt")), "time_text": None,
                         "is_pinned": False, "is_favorited": False})
        token = data.get("nextPageToken")
        if not token:
            break
    n = save_comments(con, video_id, rows)
    progress("comments", f"{n} comments via Data API")
    return n


def _int(v) -> int | None:
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _ts(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None
