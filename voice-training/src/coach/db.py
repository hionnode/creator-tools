"""SQLite: one file, `data/studio.db`. Every JSON column ends in `_json`."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);

-- one test item (a passage, a prompt, a diagram); `used_attempt` stops it being served twice
CREATE TABLE IF NOT EXISTS forms (
  id INTEGER PRIMARY KEY, tool TEXT NOT NULL, test TEXT NOT NULL, body_json TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'agent', used_attempt INTEGER, created_at REAL NOT NULL);

CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY, tool TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'in_progress',
  plan_json TEXT NOT NULL, profile_json TEXT, judge_model TEXT,
  started_at REAL NOT NULL, finished_at REAL);

-- one answer to one test; speaking answers carry audio and, once analysed, transcript + metrics
CREATE TABLE IF NOT EXISTS responses (
  id INTEGER PRIMARY KEY, attempt_id INTEGER NOT NULL, test TEXT NOT NULL, part INTEGER NOT NULL DEFAULT 0,
  form_id INTEGER, text TEXT, answer_json TEXT, audio_path TEXT, duration_s REAL,
  transcript_json TEXT, metrics_json TEXT, analysis TEXT NOT NULL DEFAULT 'none', error TEXT,
  created_at REAL NOT NULL, UNIQUE(attempt_id, test, part));

CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, owner TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  params_json TEXT NOT NULL DEFAULT '{}', result_json TEXT, error TEXT,
  created_at REAL NOT NULL, claimed_at REAL, finished_at REAL);

CREATE TABLE IF NOT EXISTS docs (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL DEFAULT 'Untitled', body TEXT NOT NULL DEFAULT '',
  typed_chars INTEGER NOT NULL DEFAULT 0, pasted_chars INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);

CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL, mode TEXT NOT NULL, body_snapshot TEXT NOT NULL,
  result_json TEXT, status TEXT NOT NULL DEFAULT 'pending', created_at REAL NOT NULL);

CREATE TABLE IF NOT EXISTS takes (
  id INTEGER PRIMARY KEY, script TEXT, audio_path TEXT, duration_s REAL, transcript_json TEXT,
  metrics_json TEXT, review_json TEXT, analysis TEXT NOT NULL DEFAULT 'pending', error TEXT, created_at REAL NOT NULL);

CREATE TABLE IF NOT EXISTS drills (
  attempt_id INTEGER NOT NULL, day INTEGER NOT NULL, idx INTEGER NOT NULL, done_at REAL,
  PRIMARY KEY(attempt_id, day, idx));

-- the daily session (session.py): one topic, its six lines, what was heard on playback
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, topic TEXT NOT NULL, reader TEXT NOT NULL DEFAULT '',
  target TEXT NOT NULL, lines_json TEXT, note TEXT, checks_json TEXT, discarded INTEGER NOT NULL DEFAULT 0,
  started_at REAL NOT NULL, finished_at REAL);

CREATE TABLE IF NOT EXISTS session_takes (
  take_id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, step TEXT NOT NULL);

-- words and sentences that went wrong, brought back on a widening gap until they stick
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY, text TEXT NOT NULL, session_id INTEGER NOT NULL, passes INTEGER NOT NULL DEFAULT 0,
  due_day INTEGER NOT NULL, retired INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);

CREATE TABLE IF NOT EXISTS item_results (
  session_id INTEGER NOT NULL, item_id INTEGER NOT NULL, ok INTEGER NOT NULL, PRIMARY KEY(session_id, item_id));

-- takes from the earlier 14-day speaking plan, kept so old recordings stay labelled; nothing writes here now
CREATE TABLE IF NOT EXISTS drill_takes (
  take_id INTEGER PRIMARY KEY, attempt_id INTEGER NOT NULL, day INTEGER NOT NULL);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or config.DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=30, check_same_thread=False, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    return con


def now() -> float:
    return time.time()


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def row(r: sqlite3.Row | None) -> dict | None:
    """A row as a dict, with every `*_json` column parsed under its name minus the suffix."""
    if r is None:
        return None
    out = {}
    for k in r.keys():
        v = r[k]
        if k.endswith("_json"):
            out[k[:-5]] = json.loads(v) if v else None
        else:
            out[k] = v
    return out


def rows(rs) -> list[dict]:
    return [row(r) for r in rs]


def setting(con: sqlite3.Connection, key: str, default: Any = None) -> Any:
    r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def set_setting(con: sqlite3.Connection, key: str, value: Any) -> None:
    con.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, dumps(value)))
