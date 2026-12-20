"""Approval gates — you approve each step of a longer agent run (an explainer video, say) on the page.

    gate open   the agent registers a step: title, summary, artifacts
    the page    shows the pending gate; you click Approve or Request changes (with a note)
    decide      stores the decision, queues an `explainer_gate` agent job (the hand-off), appends gates.jsonl
    gate wait   the agent blocks on the decision; exit 0 approved · 2 changes · 3 cancelled · 4 timeout

The `gates` table is the record; the `jobs` table stays the only coordination.
An artifact is a registered absolute file path; the server serves only those, by index — never a path
from a request. Opening a gate for a run+step that already has one pending cancels the older one.
"""

from __future__ import annotations

import difflib
import json
import sqlite3
import sys
import time
import traceback
from pathlib import Path
from urllib.parse import quote

from . import db
from . import jobs as J
from .workspace import now_iso

SCHEMA_VERSION = 1
STEPS = ("setup", "research", "script", "storyboard", "screens", "voice", "build", "draft", "qc", "critic", "final", "other")
STATUSES = ("pending", "approved", "changes", "cancelled")
DECISIONS = ("approved", "changes")
JOB_KIND = "explainer_gate"
WAIT_POLL_S = 2.0
EXIT = {"approved": 0, "changes": 2, "cancelled": 3, "timeout": 4}

# extension → how the page previews it
KINDS: dict[str, tuple[str, ...]] = {
    "image": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif"),
    "video": (".mp4", ".mov", ".webm", ".m4v", ".mkv"),
    "audio": (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".opus"),
    "text": (".txt", ".log", ".srt", ".vtt", ".csv", ".tsv", ".toml", ".yaml", ".yml", ".py", ".js", ".css"),
    "json": (".json", ".jsonl"),
    "markdown": (".md", ".markdown"),
    "html": (".html", ".htm"),
    "pdf": (".pdf",),
}
# what the artifact route answers with when mimetypes guesses badly (text kinds are shown as text, never run)
CONTENT_TYPES = {"text": "text/plain; charset=utf-8", "json": "application/json; charset=utf-8",
                 "markdown": "text/plain; charset=utf-8", "html": "text/html; charset=utf-8", "pdf": "application/pdf"}


class GateError(ValueError):
    """A refused request, with the fix in the message."""


class NotPending(RuntimeError):
    """decide() on a gate that is already approved, changed or cancelled (the server's 409)."""


def kind_of(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    return next((k for k, exts in KINDS.items() if ext in exts), "other")


def check_step(step: str) -> str:
    """The step, or GateError naming the closest one."""
    if step in STEPS:
        return step
    near = difflib.get_close_matches(str(step), STEPS, n=1, cutoff=0.5)
    hint = f"did you mean {near[0]!r}? " if near else ""
    raise GateError(f"unknown step {step!r}; {hint}one of {', '.join(STEPS)}")


def check_decision(decision: str, note: str) -> None:
    if decision not in DECISIONS:
        raise GateError(f"decision must be one of {', '.join(DECISIONS)}, not {decision!r}")
    if decision == "changes" and not (note or "").strip():
        raise GateError("a request for changes needs a note saying what to change")


def resolve_artifacts(pairs: list[str]) -> list[dict]:
    """`LABEL=PATH` strings → [{label, path (absolute, resolved), kind}]. Every path must be an existing file."""
    out = []
    for raw in pairs:
        label, sep, path = raw.partition("=")
        if not sep or not label.strip() or not path.strip():
            raise GateError(f"--artifact takes LABEL=PATH, got {raw!r} (e.g. --artifact 'Storyboard=out/board.png')")
        p = Path(path.strip()).expanduser().resolve()
        if p.is_dir():
            raise GateError(f"artifact {label!r}: {p} is a folder; register the files in it one by one")
        if not p.is_file():
            raise GateError(f"artifact {label!r}: no file at {p} — check the path (relative paths resolve from the current directory)")
        out.append({"label": label.strip(), "path": str(p), "kind": kind_of(p)})
    return out


def page_url(run: str, port: int = 8765) -> str:
    return f"http://127.0.0.1:{port}/#/explainers/{quote(run, safe='')}"


# -------- reads ----------------------------------------------------------------


def _hydrate(r: dict) -> dict:
    r["artifacts"] = db.jload(r.pop("artifacts_json"), [])
    return r


def get(con: sqlite3.Connection, gid: int) -> dict | None:
    r = db.q(con, "SELECT * FROM gates WHERE id=?", (gid,), one=True)
    return _hydrate(r) if r else None


def list_gates(con: sqlite3.Connection, run: str | None = None, limit: int = 200) -> list[dict]:
    """Newest first; one run's when `run` is given."""
    sql, args = "SELECT * FROM gates", []
    if run:
        sql += " WHERE run=?"; args.append(run)
    return [_hydrate(r) for r in db.q(con, sql + " ORDER BY id DESC LIMIT ?", args + [limit])]


def runs_summary(con: sqlite3.Connection) -> list[dict]:
    """Every run, most recently touched first, with each step's latest status in STEPS order."""
    rows = db.q(con, "SELECT id, run, step, status, created_at, decided_at FROM gates ORDER BY id DESC")
    runs: dict[str, dict] = {}
    for r in rows:
        x = runs.setdefault(r["run"], {"run": r["run"], "updated_at": r["decided_at"] or r["created_at"], "pending": 0, "steps": {}})
        if r["step"] not in x["steps"]:
            x["steps"][r["step"]] = {"step": r["step"], "status": r["status"], "gate": r["id"]}
            x["pending"] += r["status"] == "pending"
        x["updated_at"] = max(x["updated_at"], r["decided_at"] or r["created_at"])
    out = []
    for x in runs.values():
        x["steps"] = sorted(x["steps"].values(), key=lambda s: STEPS.index(s["step"]) if s["step"] in STEPS else len(STEPS))
        out.append(x)
    return sorted(out, key=lambda x: x["updated_at"], reverse=True)


def pending_count(con: sqlite3.Connection) -> int:
    return db.q(con, "SELECT count(*) n FROM gates WHERE status='pending'", one=True)["n"]


def artifact_path(gate: dict, i: int) -> Path | None:
    """Artifact `i` of the gate, only if it is still the very file that was registered (no symlink swapped in)."""
    arts = gate.get("artifacts") or []
    if not 0 <= i < len(arts):
        return None
    p = Path(arts[i]["path"])
    if not p.is_absolute() or p.resolve() != p or not p.is_file():
        return None
    return p


# -------- writes ---------------------------------------------------------------


def open_gate(con: sqlite3.Connection, run: str, step: str, title: str, summary: str = "",
              artifacts: list[dict] | None = None, run_dir: str = "") -> dict:
    """Insert a pending gate; a pending one for the same run+step is cancelled in the same transaction."""
    check_step(step)
    if not run.strip() or not title.strip():
        raise GateError("--run and --title must not be empty")
    if run_dir:
        d = Path(run_dir).expanduser().resolve()
        if not d.is_dir():
            raise GateError(f"--run-dir {d} is not a folder")
        run_dir = str(d)
    now = now_iso()
    with db.tx(con):
        con.execute("UPDATE gates SET status='cancelled', decided_at=? WHERE run=? AND step=? AND status='pending'", (now, run, step))
        gid = con.execute("INSERT INTO gates (run,step,title,summary,artifacts_json,run_dir,status,note,created_at) "
                          "VALUES (?,?,?,?,?,?,'pending','',?)",
                          (run, step, title, summary or "", json.dumps(artifacts or [], ensure_ascii=False), run_dir or "", now)).lastrowid
    return get(con, gid)


def decide(con: sqlite3.Connection, gid: int, decision: str, note: str = "") -> dict:
    """Record the decision and queue the agent's `explainer_gate` hand-off. NotPending unless pending."""
    check_decision(decision, note)
    note = (note or "").strip()
    g = get(con, gid)
    if not g:
        raise LookupError(f"no gate {gid}")
    now = now_iso()
    with db.tx(con):
        n = con.execute("UPDATE gates SET status=?, note=?, decided_at=? WHERE id=? AND status='pending'",
                        (decision, note, now, gid)).rowcount
        if not n:
            raise NotPending(f"gate {gid} is {g['status']}, not pending")
    job = J.enqueue(con, JOB_KIND, "none", g["run"], {"event": "gate", "gate": gid, "run": g["run"], "step": g["step"],
                                                       "decision": decision, "note": note}, dedupe=False)
    with db.tx(con):
        con.execute("UPDATE gates SET job_id=? WHERE id=?", (job["id"], gid))
    g = get(con, gid)
    append_log(g)
    return g


def log_line(g: dict) -> dict:
    return {"schema_version": SCHEMA_VERSION, "gate": g["id"], "run": g["run"], "step": g["step"], "title": g["title"],
            "status": g["status"], "note": g["note"], "created_at": g["created_at"], "decided_at": g["decided_at"],
            "artifacts": g["artifacts"]}


def append_log(g: dict) -> str | None:
    """One JSON line in <run_dir>/gates.jsonl. A failed write is logged, never raised: the decision stands."""
    if not g.get("run_dir"):
        return None
    path = Path(g["run_dir"]) / "gates.jsonl"
    try:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(log_line(g), ensure_ascii=False, sort_keys=True) + "\n")
        return str(path)
    except OSError:
        print(f"[gates] could not append {path}", file=sys.stderr, flush=True)
        traceback.print_exc()
        return None


def wait(gid: int, timeout_s: float, poll: float = WAIT_POLL_S) -> dict:
    """Block until the gate is decided or cancelled. On a decision its hand-off job is marked done."""
    deadline = time.time() + timeout_s
    con = db.connect()
    db.migrate(con)
    try:
        while True:
            g = get(con, gid)
            if not g:
                raise LookupError(f"no gate {gid}")
            if g["status"] != "pending":
                if g["job_id"]:
                    j = J.get(con, g["job_id"])
                    if j and j["status"] in ("queued", "running"):
                        J.finish(con, g["job_id"], {"by": "gate wait"})
                return g
            left = deadline - time.time()
            if left <= 0:
                return {**g, "status": "timeout"}
            time.sleep(min(poll, left))
    finally:
        con.close()


def wait_line(g: dict) -> dict:
    return {"schema_version": SCHEMA_VERSION, "gate": g["id"], "run": g["run"], "step": g["step"], "status": g["status"],
            "note": g["note"], "decided_at": g["decided_at"]}
