"""The job queue the server and the agent share.

    owner='server'  mechanical work the server's worker thread runs in-process:
                    list_channel, fetch (tier 1/2), stats_snapshot, ingest_reel, render, metrics
    owner='agent'   work that needs judgement. The server never runs these; it
                    creates them and your coding agent takes them:
                    reel_select, reel_review, reel_done, analyse, channel_rollup, brief,
                    explainer_gate (you decided an approval gate; reel/gates.py)

`reel.py ui`, `jobs wait` and `jobs next` are how the agent (Claude Code, Codex, Hermes …) waits for and takes them.

A job's `params_json` is its input; `result_json` its output; `progress_json`
the last `{step, msg}`; the in-memory log lives in the server (see server.App).
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Any

from . import db
from .workspace import now_iso

AGENT = "agent"
AGENT_KINDS = ("reel_select", "reel_review", "reel_done", "analyse", "channel_rollup", "brief", "explainer_gate")
EVENT_KINDS = ("explainer_gate",)   # besides reel_*: kinds whose hand-off event is params.event
STALE_MINUTES = 10

PRESENCE_EVERY_S = 30               # how often a waiting/claiming agent records that it is alive
PRESENCE_LIVE_S = 120               # seen within this → shown as connected


def _owner(o: str | None) -> str | None:
    return AGENT if o == "claude" else o


def touch(con: sqlite3.Connection, holder: str, force: bool = False) -> None:
    """Record that the agent `holder` is alive. Throttled to one write per PRESENCE_EVERY_S."""
    cur = db.setting(con, "agent.seen", {}) or {}
    now = time.time()
    if not force and cur.get("holder") == holder and now - float(cur.get("ts") or 0) < PRESENCE_EVERY_S:
        return
    db.set_setting(con, "agent.seen", {"holder": holder, "ts": now, "at": now_iso()})


def presence(con: sqlite3.Connection) -> dict:
    """What the page shows about the agent: who was seen last, and whether that was a moment ago."""
    seen = db.setting(con, "agent.seen", {}) or {}
    return {**seen, "live": time.time() - float(seen.get("ts") or 0) < PRESENCE_LIVE_S}


def enqueue(con: sqlite3.Connection, kind: str, target_type: str, target_id: str, params: dict | None = None,
            owner: str | None = None, priority: int = 0, dedupe: bool = True) -> dict:
    """Insert a job. With `dedupe`, an identical active job is returned instead of a duplicate."""
    params = params or {}
    owner = _owner(owner) or (AGENT if kind in AGENT_KINDS else "server")
    key = None
    if dedupe:
        key = f"{kind}:{target_id}:{json.dumps(params, sort_keys=True)}"[:400]
        existing = db.q(con, "SELECT * FROM jobs WHERE dedupe_key=? AND status IN ('queued','running')", (key,), one=True)
        if existing:
            return existing
    now = now_iso()
    with db.tx(con):
        cur = con.execute(
            "INSERT INTO jobs (kind,target_type,target_id,params_json,owner,status,priority,dedupe_key,created_at) "
            "VALUES (?,?,?,?,?,'queued',?,?,?)",
            (kind, target_type, target_id, json.dumps(params, ensure_ascii=False), owner, priority, key, now))
        jid = cur.lastrowid
    return get(con, jid)


def get(con: sqlite3.Connection, jid: int) -> dict | None:
    r = db.q(con, "SELECT * FROM jobs WHERE id=?", (jid,), one=True)
    return _hydrate(r) if r else None


def _hydrate(r: dict) -> dict:
    r["params"] = db.jload(r.pop("params_json"), {})
    r["result"] = db.jload(r.pop("result_json"))
    r["progress"] = db.jload(r.pop("progress_json"))
    return r


def claim(con: sqlite3.Connection, owner: str, who: str, kinds: tuple[str, ...] | None = None,
          ) -> dict | None:
    """Atomically take the next queued job for `owner`.

    Claiming an agent job also records that the agent is alive, which the page shows.
    """
    owner = _owner(owner)
    if owner == AGENT:
        touch(con, who)
    kind_sql = ""
    args: list[Any] = [owner]
    if kinds:
        kind_sql = f" AND kind IN ({','.join('?' for _ in kinds)})"
        args += list(kinds)
    now = now_iso()
    with db.tx(con):
        r = con.execute(
            "UPDATE jobs SET status='running', claimed_by=?, started_at=?, heartbeat_at=?, attempts=attempts+1 "
            f"WHERE id=(SELECT id FROM jobs WHERE owner=? AND status='queued'{kind_sql} ORDER BY priority DESC, id LIMIT 1) "
            "RETURNING *", [who, now, now] + args).fetchone()
    return _hydrate(dict(r)) if r else None


def progress(con: sqlite3.Connection, jid: int, step: str, msg: str) -> None:
    with db.tx(con):
        con.execute("UPDATE jobs SET progress_json=?, heartbeat_at=? WHERE id=?",
                    (json.dumps({"step": step, "msg": msg}), now_iso(), jid))


def finish(con: sqlite3.Connection, jid: int, result: Any = None) -> None:
    with db.tx(con):
        con.execute("UPDATE jobs SET status='done', result_json=?, finished_at=? WHERE id=?",
                    (db.jdump(result), now_iso(), jid))


def fail(con: sqlite3.Connection, jid: int, error: str) -> None:
    with db.tx(con):
        con.execute("UPDATE jobs SET status='failed', error=?, finished_at=? WHERE id=?", (error[:2000], now_iso(), jid))


def cancel(con: sqlite3.Connection, jid: int) -> bool:
    with db.tx(con):
        cur = con.execute("UPDATE jobs SET status='cancelled', finished_at=? WHERE id=? AND status IN ('queued','running')",
                          (now_iso(), jid))
    return cur.rowcount > 0


def requeue_stale(con: sqlite3.Connection, owner: str = "server", everything: bool = False) -> int:
    """Jobs left `running` by a dead process go back to the queue. At server boot, all of them are."""
    owner = _owner(owner)
    with db.tx(con):
        if everything:
            cur = con.execute("UPDATE jobs SET status='queued', claimed_by=NULL WHERE owner=? AND status='running'", (owner,))
        else:
            cur = con.execute(
                "UPDATE jobs SET status='queued', claimed_by=NULL WHERE owner=? AND status='running' AND "
                "(heartbeat_at IS NULL OR heartbeat_at < ?)",
                (owner, _minutes_ago(STALE_MINUTES)))
    return cur.rowcount


def _minutes_ago(m: int) -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(minutes=m)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def list_jobs(con: sqlite3.Connection, status: str | None = None, owner: str | None = None, limit: int = 50) -> list[dict]:
    where, args = [], []
    if status:
        where.append("status=?"); args.append(status)
    if owner:
        where.append("owner=?"); args.append(_owner(owner))
    sql = "SELECT j.*, v.title AS video_title FROM jobs j LEFT JOIN videos v ON j.target_type='video' AND v.id=j.target_id"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END, id DESC LIMIT ?"
    return [_hydrate(r) for r in db.q(con, sql, args + [limit])]


def pending_for_agent(con: sqlite3.Connection) -> list[dict]:
    return list_jobs(con, status="queued", owner=AGENT, limit=100)


def wait_for_agent(timeout_minutes: float = 180, poll: float = 2.0, holder: str = "cli") -> dict:
    """Block until an agent job is queued. Returns the handoff event for the oldest one (not claimed).

    Reel jobs carry their event in params (`ingested` / `review` / `done`) so the
    skill reads the same words it always did; an approval gate's decision says `gate`.
    Other kinds report `event: "jobs"`.
    """
    deadline = time.time() + timeout_minutes * 60
    con = db.connect()
    db.migrate(con)
    while True:
        touch(con, holder)
        rows = db.q(con, "SELECT * FROM jobs WHERE owner=? AND status='queued' ORDER BY priority DESC, id LIMIT 100", (AGENT,))
        if rows:
            first = _hydrate(rows[0])
            event = first["params"].get("event") if first["kind"].startswith("reel_") or first["kind"] in EVENT_KINDS else "jobs"
            return {"event": event, "job": first["id"], "kind": first["kind"], "video": first["target_id"] or None,
                    **{k: v for k, v in first["params"].items() if k != "event"},
                    "pending": [{"id": r["id"], "kind": r["kind"], "video": r["target_id"]} for r in rows]}
        if time.time() > deadline:
            return {"event": "timeout"}
        time.sleep(poll)

