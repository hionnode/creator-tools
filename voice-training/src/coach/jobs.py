"""The job queue the server and Claude Code share.

owner='server'  mechanical work the server's worker thread runs: analyse_audio (Sarvam + acoustics)
owner='agent'   judgement Claude Code does, via `coach ui` / `jobs next` → `pack` → `save`:
                bank_fill, judge_writing, judge_speaking, review_take, review_doc
"""

from __future__ import annotations

import sqlite3

from . import db

AGENT_KINDS = ("bank_fill", "judge_writing", "judge_speaking", "review_take", "review_doc")
SERVER_KINDS = ("analyse_audio",)
STALE_S = 15 * 60


def create(con: sqlite3.Connection, kind: str, params: dict, dedupe_on: tuple[str, ...] = ()) -> int:
    """Queue a job. With `dedupe_on`, an open job of the same kind whose params match on those keys is returned
    instead of a new one."""
    owner = "agent" if kind in AGENT_KINDS else "server"
    if dedupe_on:
        for j in db.rows(con.execute("SELECT * FROM jobs WHERE kind=? AND status IN ('pending','claimed')", (kind,))):
            if all(j["params"].get(k) == params.get(k) for k in dedupe_on):
                return j["id"]
    cur = con.execute("INSERT INTO jobs(kind, owner, params_json, created_at) VALUES(?,?,?,?)",
                      (kind, owner, db.dumps(params), db.now()))
    return cur.lastrowid


def get(con: sqlite3.Connection, jid: int) -> dict | None:
    return db.row(con.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())


def claim(con: sqlite3.Connection, owner: str, kinds: tuple[str, ...] | None = None, limit: int = 1) -> list[dict]:
    """Claim up to `limit` pending jobs (oldest first). A claim older than STALE_S is treated as abandoned."""
    t = db.now()
    con.execute("UPDATE jobs SET status='pending', claimed_at=NULL WHERE status='claimed' AND claimed_at < ?", (t - STALE_S,))
    q = "SELECT * FROM jobs WHERE owner=? AND status='pending'"
    args: list = [owner]
    if kinds:
        q += f" AND kind IN ({','.join('?' * len(kinds))})"
        args += list(kinds)
    out = []
    for j in db.rows(con.execute(q + " ORDER BY id LIMIT ?", (*args, limit))):
        n = con.execute("UPDATE jobs SET status='claimed', claimed_at=? WHERE id=? AND status='pending'", (t, j["id"])).rowcount
        if n:
            j["status"] = "claimed"
            out.append(j)
    return out


def pending(con: sqlite3.Connection, owner: str = "agent") -> list[dict]:
    return db.rows(con.execute("SELECT * FROM jobs WHERE owner=? AND status IN ('pending','claimed') ORDER BY id", (owner,)))


def done(con: sqlite3.Connection, jid: int, result: dict | None = None) -> None:
    con.execute("UPDATE jobs SET status='done', result_json=?, finished_at=? WHERE id=?",
                (db.dumps(result or {}), db.now(), jid))


def fail(con: sqlite3.Connection, jid: int, error: str) -> None:
    con.execute("UPDATE jobs SET status='failed', error=?, finished_at=? WHERE id=?", (error[:2000], db.now(), jid))


def touch_presence(con: sqlite3.Connection) -> None:
    db.set_setting(con, "agent_seen_at", db.now())


def agent_connected(con: sqlite3.Connection) -> bool:
    return db.now() - float(db.setting(con, "agent_seen_at", 0) or 0) < 120
