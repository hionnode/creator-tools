"""The daily speaking session: speak cold, write six lines, speak twice more from keywords, listen back, then practise
one word or sentence that went wrong. Once a week, an unseen topic with no writing shows whether it carries over.

The steps are enforced here, not in the page: a take with too little speech is refused, and a session can't finish
until its last take has been listened to. The server never writes a line for the user.
"""

from __future__ import annotations

import sqlite3
import tempfile
from datetime import date
from pathlib import Path

from . import db
from .service import Conflict, save_take

MIN_SPEECH_S = 15
TAKES = {"core": ("cold", "second", "third"), "unseen": ("unseen",)}
LINES = [
    ("claim", "Claim", "What should they believe or do?"),
    ("proof", "Proof", "What did you see, build or measure?"),
    ("how", "How it works", "What is the one mechanism they need?"),
    ("breaks", "What breaks", "How does it fail, or what would they object to?"),
    ("fix", "The answer", "What fixes it, or where is the objection right?"),
    ("next", "Next step", "What is the one thing to do now?"),
]
MIN_LINES = 3
SESSIONS_PER_TARGET = 5
TARGETS = [
    "Did you say what breaks, and what fixes it?",
    "Did your last sentence finish, or did it trail off?",
    "Could you hear which word mattered most in each sentence?",
    "Did it sound like talking to one person?",
]
CHECKS = [("fix", "I got to the fix or the answer"), ("ending", "My last sentence finished cleanly")]
GAPS = (1, 3, 7)           # days until an item comes back after each pass; one more pass retires it
UNSEEN_EVERY_DAYS = 7
RETAKE_AFTER = 10          # finished sessions before the seven-test assessment is worth repeating
UNSEEN = [
    "A tool you stopped using, and why", "Something that breaks more often than it should",
    "A decision you would make differently now", "Explain how a lift decides where to go",
    "Why people ignore warnings", "The best instruction you were ever given", "How a queue goes wrong",
    "Something cheap that works better than the expensive version", "What makes a good handover",
    "Explain a password manager to someone who distrusts it", "A habit worth keeping", "Why estimates are usually wrong",
    "How to tell a good question from a bad one", "Something everyone in your field gets wrong",
    "Explain backups to a shop owner", "When to say no to a customer", "A small change that saved you time",
    "How you would teach your job in a week", "Why meetings run over", "A rule that outlived its reason",
]


def today_n() -> int:
    return date.today().toordinal()


def speech_seconds(data: bytes, ext: str) -> float:
    """How much speech is in a recording, measured before it is accepted."""
    from . import speech
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / f"in.{ext}"
        src.write_bytes(data)
        ac = speech._acoustics(speech.to_wav(src, Path(d) / "a.wav"))
        return sum(b - a for a, b in speech.speech_runs(ac["it"], ac["iv"]))


# ---------------------------------------------------------------- reading

def _takes(con: sqlite3.Connection, sid: int) -> list[dict]:
    return db.rows(con.execute("SELECT t.id, t.duration_s, t.metrics_json, t.analysis, t.error, t.created_at, s.step "
                               "FROM takes t JOIN session_takes s ON s.take_id=t.id WHERE s.session_id=? ORDER BY t.id", (sid,)))


def _stage(s: dict, steps: set[str]) -> str:
    if s["kind"] == "unseen":
        return "unseen" if "unseen" not in steps else "practise" if s["note"] else "listen"
    if "cold" not in steps:
        return "cold"
    if not s["lines"]:
        return "write"
    for step in ("second", "third"):
        if step not in steps:
            return step
    return "practise" if s["note"] else "listen"


def _full(con: sqlite3.Connection, s: dict) -> dict:
    s["takes"] = _takes(con, s["id"])
    s["stage"] = "done" if s["finished_at"] else _stage(s, {t["step"] for t in s["takes"]})
    s["practised"] = db.rows(con.execute("SELECT i.id, i.text, r.ok FROM item_results r JOIN items i ON i.id=r.item_id "
                                         "WHERE r.session_id=? ORDER BY r.rowid", (s["id"],)))
    return s


def _open(con: sqlite3.Connection) -> dict | None:
    return db.row(con.execute("SELECT * FROM sessions WHERE finished_at IS NULL AND discarded=0 ORDER BY id DESC LIMIT 1").fetchone())


def finished(con: sqlite3.Connection) -> int:
    return con.execute("SELECT COUNT(*) FROM sessions WHERE finished_at IS NOT NULL").fetchone()[0]


def view(con: sqlite3.Connection) -> dict:
    """Everything the daily page draws."""
    s = _open(con)
    done = db.rows(con.execute("SELECT * FROM sessions WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 10"))
    unseen = [x["finished_at"] for x in db.rows(con.execute(
        "SELECT finished_at FROM sessions WHERE kind='unseen' AND finished_at IS NOT NULL ORDER BY id DESC LIMIT 1"))]
    n = finished(con)
    due = []
    if s:
        due = db.rows(con.execute("SELECT id, text, passes FROM items WHERE retired=0 AND due_day<=? AND id NOT IN "
                                  "(SELECT item_id FROM item_results WHERE session_id=?) ORDER BY due_day, id LIMIT 3",
                                  (today_n(), s["id"])))
    return {"session": _full(con, s) if s else None, "due": due, "finished": n, "retake_after": RETAKE_AFTER,
            "history": [_full(con, x) for x in done],
            "done_today": bool(done) and date.fromtimestamp(done[0]["finished_at"]) == date.today(),
            "unseen_due": n > 0 and (not unseen or today_n() - date.fromtimestamp(unseen[0]).toordinal() >= UNSEEN_EVERY_DAYS),
            "lines": [{"key": k, "label": a, "ask": b} for k, a, b in LINES],
            "checks": [{"key": k, "label": a} for k, a in CHECKS], "min_speech_s": MIN_SPEECH_S, "min_lines": MIN_LINES}


# ---------------------------------------------------------------- doing

def _at(con: sqlite3.Connection, sid: int, *stages: str) -> dict:
    s = _open(con)
    if not s or s["id"] != sid or _full(con, s)["stage"] not in stages:
        raise Conflict("this session has moved on; reload the page")
    return s


def start(con: sqlite3.Connection, kind: str, topic: str = "", reader: str = "") -> dict:
    if kind not in TAKES:
        raise ValueError("kind: core | unseen")
    if _open(con):
        raise Conflict("a session is already open; finish or discard it first")
    topic = topic.strip()
    if kind == "unseen":
        used = {r[0] for r in con.execute("SELECT topic FROM sessions WHERE kind='unseen'")}
        left = [t for t in UNSEEN if t not in used] or UNSEEN
        topic = left[0]
    if not topic:
        raise ValueError("name the one thing you'll talk about")
    n = con.execute("SELECT COUNT(*) FROM sessions WHERE kind='core' AND finished_at IS NOT NULL").fetchone()[0]
    target = TARGETS[(n // SESSIONS_PER_TARGET) % len(TARGETS)] if kind == "core" else "How many times did you restart a sentence?"
    con.execute("INSERT INTO sessions(kind, topic, reader, target, started_at) VALUES(?,?,?,?,?)",
                (kind, topic[:200], reader.strip()[:200], target, db.now()))
    return view(con)


def take(con: sqlite3.Connection, sid: int, step: str, data: bytes, ext: str = "webm") -> dict:
    s = _at(con, sid, "cold", "second", "third", "unseen")
    if _full(con, s)["stage"] != step:
        raise Conflict("this session has moved on; reload the page")
    if not data:
        raise ValueError("the recording is empty")
    secs = speech_seconds(data, ext)
    if secs < MIN_SPEECH_S:
        raise Conflict(f"Only {secs:.0f} seconds of speech were heard, so this take doesn't count. Talk for at least {MIN_SPEECH_S}.")
    tid = save_take(con, data, "", ext, review=False)
    con.execute("INSERT INTO session_takes(take_id, session_id, step) VALUES(?,?,?)", (tid, sid, step))
    return view(con)


def write(con: sqlite3.Connection, sid: int, lines: list[dict]) -> dict:
    _at(con, sid, "write")
    known = {k for k, _, _ in LINES}
    out = []
    for x in lines:
        text, word = str(x.get("text") or "").strip(), str(x.get("word") or "").strip()
        if x.get("key") not in known or not text:
            continue
        if not word or len(word.split()) > 3:
            raise ValueError("give each line a keyword of one to three words")
        out.append({"key": x["key"], "text": text[:400], "word": word[:60]})
    if len(out) < MIN_LINES:
        raise ValueError(f"write at least {MIN_LINES} lines")
    con.execute("UPDATE sessions SET lines_json=? WHERE id=?", (db.dumps(out), sid))
    return view(con)


def listen(con: sqlite3.Connection, sid: int, note: str, checks: dict | None = None) -> dict:
    _at(con, sid, "listen")
    if not note.strip():
        raise ValueError("write one line about what you heard")
    c = checks or {}
    kept: dict = {k: bool(c.get(k)) for k, _ in CHECKS}
    if c.get("restarts") not in (None, ""):
        kept["restarts"] = max(0, int(c["restarts"]))
    con.execute("UPDATE sessions SET note=?, checks_json=? WHERE id=?", (note.strip()[:400], db.dumps(kept), sid))
    return view(con)


def practise(con: sqlite3.Connection, sid: int, ok: bool, item: int | None = None, text: str = "") -> dict:
    """Record one try at a word or sentence. A miss brings it back next session; passes space it out, then retire it."""
    _at(con, sid, "practise")
    day = today_n()
    if item is None:
        text = " ".join(text.split())[:300]
        if not text:
            raise ValueError("type the word or sentence first")
        old = con.execute("SELECT id FROM items WHERE text=? COLLATE NOCASE AND retired=0", (text,)).fetchone()
        item = old["id"] if old else con.execute("INSERT INTO items(text, session_id, due_day, created_at) VALUES(?,?,?,?)",
                                                 (text, sid, day, db.now())).lastrowid
    i = con.execute("SELECT * FROM items WHERE id=? AND retired=0", (item,)).fetchone()
    if not i:
        raise KeyError(f"item {item} not found")
    if con.execute("SELECT 1 FROM item_results WHERE session_id=? AND item_id=?", (sid, item)).fetchone():
        raise Conflict("you've already practised that one in this session")
    passes = i["passes"] + 1 if ok else 0
    due = day + GAPS[passes - 1] if ok and passes <= len(GAPS) else day
    con.execute("UPDATE items SET passes=?, due_day=?, retired=? WHERE id=?", (passes, due, int(passes > len(GAPS)), item))
    con.execute("INSERT INTO item_results(session_id, item_id, ok) VALUES(?,?,?)", (sid, item, int(ok)))
    return view(con)


def finish(con: sqlite3.Connection, sid: int) -> dict:
    _at(con, sid, "practise")
    con.execute("UPDATE sessions SET finished_at=? WHERE id=?", (db.now(), sid))
    return view(con)


def discard(con: sqlite3.Connection, sid: int) -> dict:
    """Drop an unfinished session. Its recordings stay in `takes`."""
    con.execute("UPDATE sessions SET discarded=1 WHERE id=? AND finished_at IS NULL", (sid,))
    return view(con)
