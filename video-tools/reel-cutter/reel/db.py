"""SQLite data layer — `data/app.db`.

Rule: media and large blobs live on disk; anything you filter, sort, join,
chart or search lives here, with a `*_path` pointer to the disk artifact.

    channels, videos, video_stats, channel_stats      what the channel is and how it is doing
    transcripts, transcript_segments (+FTS)           where the words are, searchable
    comments (+FTS)                                   what viewers said
    metrics                                           deterministic per-video numbers (WPM, rel-perf …)
    analyses, analysis_scores, actions                what the analysts said and what to do about it
    channel_analyses                                  cross-video syntheses
    jobs                                              the queue the server and the agent share
    reel_runs, reel_clips                             mirrors of the reel workspaces
    gates                                             approval gates (reel/gates.py)
    settings                                          key → JSON

Connections: WAL, foreign keys on, busy_timeout 5 s, `isolation_level=None`
with explicit `BEGIN IMMEDIATE` (see `tx`). One connection per thread.
Migrations are ordered SQL scripts in MIGRATIONS; never edit an applied one.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .workspace import REPO_ROOT, now_iso

DATA_DIR = Path(os.environ.get("REEL_DATA") or REPO_ROOT / "data")
DB_PATH = Path(os.environ.get("REEL_DB") or DATA_DIR / "app.db")
MIN_SQLITE = (3, 37, 0)   # STRICT tables

_local = threading.local()

DDL_001 = r"""
CREATE TABLE channels (
  id TEXT PRIMARY KEY,
  handle TEXT, title TEXT, description TEXT,
  url TEXT NOT NULL, input_url TEXT NOT NULL,
  thumbnail_url TEXT,
  subscriber_count INTEGER, video_count INTEGER,
  kind TEXT NOT NULL DEFAULT 'own' CHECK (kind IN ('own','competitor')),
  profile_md TEXT,
  settings_json TEXT NOT NULL DEFAULT '{}',
  raw_json TEXT,
  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, last_listed_at TEXT, updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE videos (
  id TEXT PRIMARY KEY,
  channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
  title TEXT NOT NULL, description TEXT,
  url TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'video' CHECK (kind IN ('video','short','live','unknown')),
  availability TEXT NOT NULL DEFAULT 'public',
  duration_s REAL,
  upload_date TEXT, published_at TEXT,
  language TEXT, width INTEGER, height INTEGER, fps REAL, thumbnail_url TEXT,
  tags_json TEXT, chapters_json TEXT, heatmap_json TEXT, caption_langs_json TEXT,
  raw_json TEXT,
  detail_level INTEGER NOT NULL DEFAULT 0,
  playlist_index INTEGER,
  dir_path TEXT,
  listed_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, detailed_at TEXT,
  missing_count INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX videos_channel_date ON videos(channel_id, upload_date DESC);
CREATE INDEX videos_channel_detail ON videos(channel_id, detail_level);

CREATE TABLE video_stats (
  id INTEGER PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  captured_at TEXT NOT NULL,
  view_count INTEGER, like_count INTEGER, comment_count INTEGER,
  source TEXT NOT NULL DEFAULT 'flat' CHECK (source IN ('flat','detail','api','manual')),
  UNIQUE (video_id, captured_at)
) STRICT;
CREATE INDEX video_stats_video_time ON video_stats(video_id, captured_at DESC);

CREATE TABLE channel_stats (
  id INTEGER PRIMARY KEY,
  channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
  captured_at TEXT NOT NULL,
  subscriber_count INTEGER, video_count INTEGER,
  total_views INTEGER, total_likes INTEGER, total_comments INTEGER,
  UNIQUE (channel_id, captured_at)
) STRICT;

CREATE TABLE transcripts (
  id INTEGER PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  provider TEXT NOT NULL,
  caption_kind TEXT, language TEXT,
  translated INTEGER NOT NULL DEFAULT 0,
  word_count INTEGER NOT NULL,
  words_path TEXT NOT NULL, packed_path TEXT,
  words_hash TEXT,
  is_current INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  UNIQUE (video_id, provider, language)
) STRICT;
CREATE UNIQUE INDEX transcripts_current ON transcripts(video_id) WHERE is_current = 1;

CREATE TABLE transcript_segments (
  id INTEGER PRIMARY KEY,
  transcript_id INTEGER NOT NULL REFERENCES transcripts(id) ON DELETE CASCADE,
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  idx INTEGER NOT NULL, start_s REAL NOT NULL, end_s REAL NOT NULL,
  text TEXT NOT NULL,
  UNIQUE (transcript_id, idx)
) STRICT;
CREATE INDEX transcript_segments_video ON transcript_segments(video_id, start_s);

CREATE TABLE comments (
  id INTEGER PRIMARY KEY,
  yt_id TEXT NOT NULL UNIQUE,
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  parent_yt_id TEXT,
  author TEXT, author_id TEXT, author_is_uploader INTEGER NOT NULL DEFAULT 0,
  text TEXT NOT NULL,
  like_count INTEGER NOT NULL DEFAULT 0, is_pinned INTEGER NOT NULL DEFAULT 0, is_favorited INTEGER NOT NULL DEFAULT 0,
  published_at TEXT, time_text TEXT,
  video_timestamps_json TEXT,
  fetched_at TEXT NOT NULL
) STRICT;
CREATE INDEX comments_video_likes ON comments(video_id, like_count DESC);

CREATE TABLE metrics (
  video_id TEXT PRIMARY KEY REFERENCES videos(id) ON DELETE CASCADE,
  wpm REAL, pause_pct REAL, words INTEGER, time_to_first_claim_s REAL,
  chapter_count INTEGER, relperf REAL, relperf_quartile INTEGER,
  data_json TEXT NOT NULL DEFAULT '{}',
  computed_at TEXT NOT NULL
) STRICT;

CREATE TABLE jobs (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  target_type TEXT NOT NULL CHECK (target_type IN ('channel','video','none')),
  target_id TEXT NOT NULL DEFAULT '',
  params_json TEXT NOT NULL DEFAULT '{}',
  owner TEXT NOT NULL CHECK (owner IN ('server','claude')),
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','cancelled')),
  priority INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
  claimed_by TEXT,
  progress_json TEXT,
  result_json TEXT, error TEXT,
  dedupe_key TEXT,
  created_at TEXT NOT NULL, started_at TEXT, heartbeat_at TEXT, finished_at TEXT
) STRICT;
CREATE UNIQUE INDEX jobs_dedupe_active ON jobs(dedupe_key) WHERE status IN ('queued','running');
CREATE INDEX jobs_pick ON jobs(owner, status, priority DESC, id);
CREATE INDEX jobs_target ON jobs(target_type, target_id, created_at DESC);

CREATE TABLE analyses (
  id INTEGER PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  analyst TEXT NOT NULL,
  version INTEGER NOT NULL,
  model TEXT, prompt_hash TEXT, inputs_hash TEXT,
  overall_score REAL CHECK (overall_score IS NULL OR overall_score BETWEEN 0 AND 10),
  scores_json TEXT NOT NULL,
  evidence_json TEXT NOT NULL DEFAULT '[]',
  actions_json TEXT NOT NULL DEFAULT '[]',
  details_json TEXT NOT NULL DEFAULT '{}',
  summary_md TEXT NOT NULL,
  job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  UNIQUE (video_id, analyst, version)
) STRICT;

CREATE TABLE analysis_scores (
  analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
  aspect TEXT NOT NULL, score REAL NOT NULL,
  PRIMARY KEY (analysis_id, aspect)
) STRICT, WITHOUT ROWID;

CREATE TABLE actions (
  id INTEGER PRIMARY KEY,
  video_id TEXT REFERENCES videos(id) ON DELETE CASCADE,
  channel_id TEXT REFERENCES channels(id) ON DELETE CASCADE,
  analysis_id INTEGER REFERENCES analyses(id) ON DELETE CASCADE,
  analyst TEXT,
  type TEXT NOT NULL,
  text TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','done','dismissed')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX actions_status ON actions(status, created_at DESC);

CREATE TABLE channel_analyses (
  id INTEGER PRIMARY KEY,
  channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
  analyst TEXT NOT NULL,
  version INTEGER NOT NULL,
  model TEXT, prompt_hash TEXT, videos_covered INTEGER NOT NULL,
  data_json TEXT NOT NULL, summary_md TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (channel_id, analyst, version)
) STRICT;

CREATE TABLE reel_runs (
  id INTEGER PRIMARY KEY,
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  workspace_path TEXT NOT NULL UNIQUE,
  phase TEXT NOT NULL,
  inputs_json TEXT, stages_json TEXT,
  candidates_count INTEGER NOT NULL DEFAULT 0, approved_count INTEGER NOT NULL DEFAULT 0,
  rendered_count INTEGER NOT NULL DEFAULT 0, review_version INTEGER NOT NULL DEFAULT 0,
  error TEXT, synced_at TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX reel_runs_video ON reel_runs(video_id);

CREATE TABLE reel_clips (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES reel_runs(id) ON DELETE CASCADE,
  clip_id TEXT NOT NULL,
  rank INTEGER, title TEXT, hook TEXT, why TEXT,
  in_s REAL NOT NULL, out_s REAL NOT NULL, cuts_json TEXT,
  aspect TEXT NOT NULL DEFAULT '9x16',
  status TEXT NOT NULL,
  signals_json TEXT, post_caption TEXT, hashtags_json TEXT,
  output_file TEXT, thumb_file TEXT, text_file TEXT,
  duration_s REAL, size_mb REAL, framing TEXT, quality TEXT, rendered_at TEXT,
  updated_at TEXT NOT NULL,
  UNIQUE (run_id, clip_id)
) STRICT;

CREATE TABLE settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL) STRICT;

-- reserved: not filled by anything yet
CREATE TABLE analytics_daily (
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  day TEXT NOT NULL, views INTEGER, watch_minutes REAL, avg_view_pct REAL, subs_gained INTEGER,
  data_json TEXT, PRIMARY KEY (video_id, day)
) STRICT, WITHOUT ROWID;
CREATE TABLE retention (
  video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
  captured_at TEXT NOT NULL, curve_json TEXT NOT NULL, PRIMARY KEY (video_id, captured_at)
) STRICT, WITHOUT ROWID;

-- full text
CREATE VIRTUAL TABLE videos_fts USING fts5(video_id UNINDEXED, title, description, tags,
  tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER videos_ai AFTER INSERT ON videos BEGIN
  INSERT INTO videos_fts(video_id,title,description,tags) VALUES (new.id,new.title,coalesce(new.description,''),coalesce(new.tags_json,''));
END;
CREATE TRIGGER videos_au AFTER UPDATE OF title,description,tags_json ON videos BEGIN
  DELETE FROM videos_fts WHERE video_id = old.id;
  INSERT INTO videos_fts(video_id,title,description,tags) VALUES (new.id,new.title,coalesce(new.description,''),coalesce(new.tags_json,''));
END;
CREATE TRIGGER videos_ad AFTER DELETE ON videos BEGIN DELETE FROM videos_fts WHERE video_id = old.id; END;

CREATE VIRTUAL TABLE segments_fts USING fts5(text, content='transcript_segments', content_rowid='id',
  tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER segments_ai AFTER INSERT ON transcript_segments BEGIN INSERT INTO segments_fts(rowid,text) VALUES (new.id,new.text); END;
CREATE TRIGGER segments_ad AFTER DELETE ON transcript_segments BEGIN INSERT INTO segments_fts(segments_fts,rowid,text) VALUES ('delete',old.id,old.text); END;

CREATE VIRTUAL TABLE comments_fts USING fts5(text, author, content='comments', content_rowid='id',
  tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER comments_ai AFTER INSERT ON comments BEGIN INSERT INTO comments_fts(rowid,text,author) VALUES (new.id,new.text,coalesce(new.author,'')); END;
CREATE TRIGGER comments_ad AFTER DELETE ON comments BEGIN INSERT INTO comments_fts(comments_fts,rowid,text,author) VALUES ('delete',old.id,old.text,coalesce(old.author,'')); END;
CREATE TRIGGER comments_au AFTER UPDATE OF text ON comments BEGIN
  INSERT INTO comments_fts(comments_fts,rowid,text,author) VALUES ('delete',old.id,old.text,coalesce(old.author,''));
  INSERT INTO comments_fts(rowid,text,author) VALUES (new.id,new.text,coalesce(new.author,''));
END;

-- views
CREATE VIEW v_video_latest_stats AS
  SELECT video_id, captured_at, view_count, like_count, comment_count FROM (
    SELECT *, row_number() OVER (PARTITION BY video_id ORDER BY captured_at DESC) AS rn FROM video_stats) WHERE rn = 1;
CREATE VIEW v_analyses_latest AS
  SELECT * FROM (SELECT *, row_number() OVER (PARTITION BY video_id, analyst ORDER BY version DESC) AS rn FROM analyses) WHERE rn = 1;
CREATE VIEW v_videos AS
  SELECT v.*, s.view_count, s.like_count, s.comment_count, s.captured_at AS stats_at,
         m.relperf, m.relperf_quartile, m.wpm,
         (SELECT count(*) FROM v_analyses_latest a WHERE a.video_id = v.id) AS analysts_done,
         (SELECT round(avg(overall_score), 1) FROM v_analyses_latest a WHERE a.video_id = v.id) AS score,
         (SELECT count(*) FROM actions x WHERE x.video_id = v.id AND x.status = 'open') AS open_actions,
         r.phase AS reel_phase, r.rendered_count
  FROM videos v
  LEFT JOIN v_video_latest_stats s ON s.video_id = v.id
  LEFT JOIN metrics m ON m.video_id = v.id
  LEFT JOIN reel_runs r ON r.id = (SELECT id FROM reel_runs WHERE video_id = v.id ORDER BY updated_at DESC LIMIT 1);
"""

# 002: the judgement owner is 'agent', not 'claude' — any harness (Claude Code, Codex, Hermes)
# can drive it. SQLite cannot alter a CHECK, so the table is rebuilt; FK_OFF because
# analyses.job_id references jobs and a DROP with foreign keys on would null those links.
FK_OFF = "-- fk-off"
DDL_002 = FK_OFF + """
CREATE TABLE jobs_new (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  target_type TEXT NOT NULL CHECK (target_type IN ('channel','video','none')),
  target_id TEXT NOT NULL DEFAULT '',
  params_json TEXT NOT NULL DEFAULT '{}',
  owner TEXT NOT NULL CHECK (owner IN ('server','agent')),
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','cancelled')),
  priority INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
  claimed_by TEXT,
  progress_json TEXT,
  result_json TEXT, error TEXT,
  dedupe_key TEXT,
  created_at TEXT NOT NULL, started_at TEXT, heartbeat_at TEXT, finished_at TEXT
) STRICT;
INSERT INTO jobs_new SELECT id, kind, target_type, target_id, params_json,
  CASE owner WHEN 'claude' THEN 'agent' ELSE owner END,
  status, priority, attempts, claimed_by, progress_json, result_json, error, dedupe_key,
  created_at, started_at, heartbeat_at, finished_at FROM jobs;
DROP TABLE jobs;
ALTER TABLE jobs_new RENAME TO jobs;
CREATE UNIQUE INDEX jobs_dedupe_active ON jobs(dedupe_key) WHERE status IN ('queued','running');
CREATE INDEX jobs_pick ON jobs(owner, status, priority DESC, id);
CREATE INDEX jobs_target ON jobs(target_type, target_id, created_at DESC);
"""

# 003: approval gates — a person approves each step of a run on the page (reel/gates.py).
DDL_003 = """
CREATE TABLE gates (
  id INTEGER PRIMARY KEY,
  run TEXT NOT NULL,
  step TEXT NOT NULL,
  title TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  artifacts_json TEXT NOT NULL DEFAULT '[]',
  run_dir TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','changes','cancelled')),
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, decided_at TEXT,
  job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL
) STRICT;
CREATE INDEX gates_run_step ON gates(run, step, status);
CREATE INDEX gates_status ON gates(status, id DESC);
"""

MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "init", DDL_001),
    (2, "agent_owner", DDL_002),
    (3, "gates", DDL_003),
]


# -------- connections --------------------------------------------------------


def _check_sqlite() -> None:
    if sqlite3.sqlite_version_info < MIN_SQLITE:
        raise RuntimeError(f"SQLite {sqlite3.sqlite_version} is too old; 3.37+ is needed (STRICT tables)")
    if not any(o.startswith("ENABLE_FTS5") for o in _compile_options()):
        raise RuntimeError("this SQLite build has no FTS5 — transcript search would not work")


_opts: list[str] | None = None


def _compile_options() -> list[str]:
    global _opts
    if _opts is None:
        con = sqlite3.connect(":memory:")
        _opts = [r[0] for r in con.execute("PRAGMA compile_options")]
        con.close()
    return _opts


def connect(path: Path = DB_PATH, readonly: bool = False) -> sqlite3.Connection:
    _check_sqlite()
    if readonly:
        if not Path(path).exists():
            raise RuntimeError(f"no database at {path} — run `reel.py db migrate`")
        uri = f"file:{Path(path).as_posix()}?mode=ro"
    else:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        uri = f"file:{Path(path).as_posix()}"
    con = sqlite3.connect(uri, uri=True, timeout=5.0, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=5000")
    if not readonly:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
    return con


def conn() -> sqlite3.Connection:
    """The calling thread's connection (created on first use, migrated)."""
    c = getattr(_local, "conn", None)
    if c is None:
        c = connect()
        migrate(c)
        _local.conn = c
    return c


def close_thread_conn() -> None:
    c = getattr(_local, "conn", None)
    if c is not None:
        c.close()
        _local.conn = None


# -------- migrations ---------------------------------------------------------


def applied_versions(con: sqlite3.Connection) -> set[int]:
    con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL) STRICT")
    return {r[0] for r in con.execute("SELECT version FROM schema_migrations")}


def migrate(con: sqlite3.Connection) -> list[int]:
    applied = applied_versions(con)
    pending = [m for m in MIGRATIONS if m[0] not in applied]
    if not pending:
        return []
    if applied:
        backup(con)
    for version, name, sql in pending:
        fk_off = sql.startswith(FK_OFF)   # a table rebuild: foreign keys off around it, checked after
        if fk_off:
            con.execute("PRAGMA foreign_keys=OFF")
        try:
            con.executescript(f"BEGIN;\n{sql}\nINSERT INTO schema_migrations(version,name,applied_at) "
                              f"VALUES({version},'{name}','{now_iso()}');\nPRAGMA user_version={version};\nCOMMIT;")
            if fk_off and con.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError(f"migration {version} {name} left foreign-key violations")
        finally:
            if fk_off:
                con.execute("PRAGMA foreign_keys=ON")
    return [m[0] for m in pending]


def schema_ok(con: sqlite3.Connection) -> bool:
    return con.execute("PRAGMA user_version").fetchone()[0] == MIGRATIONS[-1][0]


def backup(con: sqlite3.Connection) -> Path:
    dest_dir = DB_PATH.parent / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"app-{now_iso().replace(':', '')}.db"
    out = sqlite3.connect(dest)
    with out:
        con.backup(out)
    out.close()
    return dest


# -------- helpers ------------------------------------------------------------


@contextmanager
def tx(con: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """A short write transaction. Takes the write lock up front so busy_timeout applies at BEGIN."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")


def q(con: sqlite3.Connection, sql: str, params: Any = (), one: bool = False) -> Any:
    cur = con.execute(sql, params)
    if one:
        r = cur.fetchone()
        return dict(r) if r is not None else None
    return [dict(r) for r in cur.fetchall()]


def upsert(con: sqlite3.Connection, table: str, row: dict[str, Any], key: tuple[str, ...],
           keep: tuple[str, ...] = ()) -> None:
    """INSERT … ON CONFLICT DO UPDATE. Columns in `keep` only overwrite when the new value is not NULL."""
    cols = list(row)
    sets = []
    for c in cols:
        if c in key:
            continue
        if c in keep:
            sets.append(f"{c}=coalesce(excluded.{c},{table}.{c})")
        else:
            sets.append(f"{c}=excluded.{c}")
    sql = (f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)}) "
           f"ON CONFLICT({','.join(key)}) DO UPDATE SET {','.join(sets)}")
    con.execute(sql, [row[c] for c in cols])


def setting(con: sqlite3.Connection, key: str, default: Any = None) -> Any:
    r = con.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def set_setting(con: sqlite3.Connection, key: str, value: Any) -> None:
    with tx(con):
        upsert(con, "settings", {"key": key, "value_json": json.dumps(value), "updated_at": now_iso()}, ("key",))


def jdump(v: Any) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False)


def jload(s: str | None, default: Any = None) -> Any:
    if not s:
        return default
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return default


# -------- query / export (CLI) ----------------------------------------------


def format_rows(rows: list[dict], fmt: str) -> str:
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=1)
    if not rows:
        return ""
    cols = list(rows[0])
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
        return buf.getvalue()
    if fmt == "md":
        out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        for r in rows:
            out.append("| " + " | ".join(str(r[c]).replace("|", "\\|").replace("\n", " ")[:80] if r[c] is not None else "" for c in cols) + " |")
        return "\n".join(out)
    # table
    widths = {c: min(40, max(len(c), *(len(str(r[c])) if r[c] is not None else 0 for r in rows))) for c in cols}
    lines = ["  ".join(c.ljust(widths[c]) for c in cols)]
    for r in rows:
        lines.append("  ".join((str(r[c]) if r[c] is not None else "").replace("\n", " ")[:widths[c]].ljust(widths[c]) for c in cols))
    return "\n".join(lines)


def schema_text(con: sqlite3.Connection) -> str:
    rows = con.execute("SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
                       "ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'view' THEN 1 ELSE 2 END, name").fetchall()
    return "\n\n".join(r["sql"] + ";" for r in rows if r["type"] in ("table", "view"))


def eprint(*a: Any) -> None:
    print(*a, file=sys.stderr, flush=True)
