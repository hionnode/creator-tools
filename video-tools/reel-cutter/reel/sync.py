"""Mirror reel workspaces into the DB. Disk stays authoritative for the reel pipeline.

    state.json                      → reel_runs
    candidates.json + results.json  → reel_clips
    source/info.json                → channels (stub) + videos (if the video is unknown)
    transcript/words.json           → transcripts + transcript_segments (when the video has none yet)
    source/comments.json            → comments (same)

`sync_workspace` is idempotent and cheap; the server calls it after every stage.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import db
from . import metrics as M
from . import transcript as T
from .workspace import DEFAULT_ROOT, Workspace, now_iso


def _rel(p: Path) -> str:
    from .channel import rel_path
    return rel_path(p)


def sync_workspace(con, ws: Workspace) -> dict | None:
    if not ws.exists():
        return None
    st = ws.state()
    info = ws.read_json(ws.info, {}) or {}
    vid = info.get("id") or (ws.name[len("shorts-"):] if ws.name.startswith("shorts-") else None)
    if not vid:
        return None
    _ensure_video(con, vid, info, ws)
    cands = (ws.read_json(ws.candidates, {}) or {}).get("candidates", [])
    results = {r["id"]: r for r in (ws.read_json(ws.output / "results.json", []) or [])}
    approved = ws.read_json(ws.approved, {}) or {}
    approved_ids = set(approved.get("ids") or approved.get("approved") or [])
    now = now_iso()
    with db.tx(con):
        db.upsert(con, "reel_runs", {
            "video_id": vid, "workspace_path": _rel(ws.path), "phase": st.get("phase", "new"),
            "inputs_json": db.jdump(st.get("inputs")), "stages_json": db.jdump({k: {kk: vv for kk, vv in v.items() if kk != "probe"} for k, v in st.get("stages", {}).items()}),
            "candidates_count": len(cands), "approved_count": len(approved_ids or [c for c in cands if c.get("status") == "approve"]),
            "rendered_count": sum(1 for r in results.values() if r.get("file")), "review_version": ws.next_review_version() - 1,
            "error": st.get("error"), "synced_at": now, "created_at": st.get("created_at") or now, "updated_at": st.get("updated_at") or now,
        }, ("workspace_path",), keep=("created_at",))
        run_id = con.execute("SELECT id FROM reel_runs WHERE workspace_path=?", (_rel(ws.path),)).fetchone()[0]
        con.execute("DELETE FROM reel_clips WHERE run_id=? AND clip_id NOT IN (%s)" % (",".join("?" for _ in cands) or "''"),
                    [run_id] + [c["id"] for c in cands])
        for c in cands:
            r = results.get(c["id"], {})
            status = c.get("status") or "proposed"
            if r.get("file"):
                status = "rendered"
            elif r.get("error"):
                status = "failed"
            db.upsert(con, "reel_clips", {
                "run_id": run_id, "clip_id": c["id"], "rank": c.get("rank"), "title": c.get("title"), "hook": c.get("hook"), "why": c.get("why"),
                "in_s": c["in"], "out_s": c["out"], "cuts_json": db.jdump(c.get("cuts")), "aspect": c.get("aspect") or "9x16", "status": status,
                "signals_json": db.jdump(c.get("signals")), "post_caption": c.get("post_caption"), "hashtags_json": db.jdump(c.get("hashtags")),
                "output_file": r.get("file"), "thumb_file": r.get("thumb"), "text_file": r.get("text"), "duration_s": r.get("duration") or c.get("duration"),
                "size_mb": r.get("size_mb"), "framing": r.get("framing"), "quality": r.get("quality"), "rendered_at": now if r.get("file") else None,
                "updated_at": now}, ("run_id", "clip_id"))
    return {"video": vid, "run_id": run_id, "phase": st.get("phase"), "clips": len(cands)}


def _ensure_video(con, vid: str, info: dict, ws: Workspace) -> None:
    if db.q(con, "SELECT 1 FROM videos WHERE id=?", (vid,), one=True):
        _maybe_transcript(con, vid, ws)
        return
    cid = info.get("channel_id") or "UC_unknown"
    now = now_iso()
    with db.tx(con):
        if not db.q(con, "SELECT 1 FROM channels WHERE id=?", (cid,), one=True):
            db.upsert(con, "channels", {"id": cid, "title": info.get("channel") or info.get("uploader") or "unknown",
                                        "url": f"https://www.youtube.com/channel/{cid}", "input_url": info.get("webpage_url") or "",
                                        "is_active": 0, "created_at": now, "updated_at": now}, ("id",))
        ud = info.get("upload_date")
        db.upsert(con, "videos", {"id": vid, "channel_id": cid, "title": info.get("title") or vid, "description": info.get("description"),
                                  "url": info.get("webpage_url") or f"https://www.youtube.com/watch?v={vid}", "kind": "video",
                                  "duration_s": info.get("duration"), "upload_date": f"{ud[:4]}-{ud[4:6]}-{ud[6:]}" if ud and len(ud) == 8 else None,
                                  "language": info.get("language"), "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                                  "tags_json": db.jdump(info.get("tags")), "chapters_json": db.jdump(info.get("chapters")),
                                  "heatmap_json": db.jdump(info.get("heatmap")), "raw_json": json.dumps(info, ensure_ascii=False),
                                  "detail_level": 1, "listed_at": now, "last_seen_at": now, "detailed_at": now, "created_at": now, "updated_at": now}, ("id",))
        if info.get("view_count") is not None:
            con.execute("INSERT OR IGNORE INTO video_stats (video_id, captured_at, view_count, like_count, comment_count, source) VALUES (?,?,?,?,?,'detail')",
                        (vid, now, info.get("view_count"), info.get("like_count"), info.get("comment_count")))
    _maybe_transcript(con, vid, ws)


def _maybe_transcript(con, vid: str, ws: Workspace) -> None:
    from . import channel as CH
    from . import ingest as I
    if not db.q(con, "SELECT 1 FROM transcripts WHERE video_id=? AND is_current=1", (vid,), one=True) and ws.words.exists():
        data = ws.read_json(ws.words, {}) or {}
        if data.get("words"):
            CH.save_transcript(con, vid, ws.transcript, data, lambda *a: None)
            info = ws.read_json(ws.info, {}) or {}
            M.save_video_metrics(con, vid, M.video_metrics(info, data["words"]))
    if not db.q(con, "SELECT 1 FROM comments WHERE video_id=? LIMIT 1", (vid,), one=True):
        comments = I.load_comments(ws.source / "comments.json")
        # legacy shape {text, likes} has no ids: give them stable synthetic ones
        rows = []
        for i, c in enumerate(comments):
            if not c.get("text"):
                continue
            rows.append({**c, "id": c.get("id") or f"{vid}:legacy:{i}", "like_count": I.comment_likes(c)})
        if rows:
            CH.save_comments(con, vid, rows)


def sync_all(con, roots: list[Path] | None = None) -> list[dict]:
    """Every workspace under the legacy root and under data/channels."""
    roots = roots or [DEFAULT_ROOT, db.DATA_DIR / "channels"]
    out = []
    for root in roots:
        if not root.exists():
            continue
        for state in root.rglob("state.json"):
            if state.parent.name.startswith("shorts-") or state.parent.name == "reel":
                r = sync_workspace(con, Workspace(state.parent))
                if r:
                    out.append(r)
    return out


def all_workspaces() -> list[Workspace]:
    out = []
    for root in (DEFAULT_ROOT, db.DATA_DIR / "channels"):
        if root.exists():
            out += [Workspace(s.parent) for s in root.rglob("state.json")
                    if s.parent.name.startswith("shorts-") or s.parent.name == "reel"]
    return out
