"""The test bank: parallel forms for every bank-backed test, written by Claude Code (`bank_fill` jobs) and checked
here before they are stored. A form is served to one attempt only (`used_attempt`), so retakes never repeat.

W6 is not banked: it draws an unpublished note from the user's vault (`vault_path` setting).
"""

from __future__ import annotations

import random
import re
import sqlite3
from pathlib import Path

from . import battery, config, db, jobs
from . import textmetrics as tm

LOW_WATER = 2          # fewer unused forms than this for a test → a bank_fill job is queued
FILL_COUNT = 3         # forms asked for per bank_fill job


def _str(v, lo: int = 1, hi: int = 100000) -> bool:
    return isinstance(v, str) and lo <= len(v.strip()) <= hi


def _wc(s: str) -> int:
    return len(tm.words(s))


def validate(test: str, f: dict) -> list[str]:
    """Why `f` is not a valid form for `test` ([] when it is)."""
    e: list[str] = []
    if not isinstance(f, dict):
        return ["a form must be a JSON object"]
    if test == "W1":
        p = f.get("passage", "")
        if not _str(p) or not 120 <= _wc(p) <= 200:
            e.append(f"passage must be 120–200 words (got {_wc(p) if isinstance(p, str) else 0})")
        errs = f.get("errors") or []
        if len(errs) != 4:
            e.append("errors: exactly 4")
        kinds = [x.get("kind") for x in errs if isinstance(x, dict)]
        if sorted(kinds) != ["grammar", "grammar", "technical", "technical"]:
            e.append("errors: 2 with kind 'grammar' and 2 with kind 'technical'")
        for x in errs:
            if not isinstance(x, dict) or not _str(x.get("wrong")) or not _str(x.get("right")) or not _str(x.get("why")):
                e.append("each error needs wrong, right, why")
                continue
            if isinstance(p, str) and p.count(x["wrong"]) != 1:
                e.append(f"error {x['wrong']!r} must appear exactly once in the passage, verbatim")
            if tm.contains(x["right"], x["wrong"]):
                e.append(f"error {x['wrong']!r}: `right` must not contain `wrong` (a fix would still look unfixed)")
        facts = f.get("facts") or []
        if not 4 <= len(facts) <= 8 or not all(_str(x, 3, 160) for x in facts):
            e.append("facts: 4–8 short strings, each a fact the cut version must keep")
    elif test == "W2":
        for k in ("concept", "reader"):
            if not _str(f.get(k), 3, 80):
                e.append(f"{k}: a short string")
        kp = f.get("key_points") or []
        if not 4 <= len(kp) <= 6 or not all(_str(x, 5, 200) for x in kp):
            e.append("key_points: 4–6 strings")
        t = f.get("terms") or []
        if not 2 <= len(t) <= 8 or not all(_str(x, 2, 40) for x in t):
            e.append("terms: 2–8 jargon terms a beginner would need explained")
    elif test == "W3":
        ps = f.get("paragraphs") or []
        if len(ps) != 6 or not all(_str(x) and 25 <= _wc(x) <= 100 for x in ps):
            e.append("paragraphs: exactly 6, in the TRUE order, each 25–100 words")
        if not _str(f.get("title"), 5, 120):
            e.append("title: a string")
        tp = f.get("tldr_points") or []
        if not 2 <= len(tp) <= 4 or not all(_str(x, 5, 200) for x in tp):
            e.append("tldr_points: 2–4 strings a good TL;DR covers")
    elif test == "W4":
        s = f.get("scenario", "")
        if not _str(s) or not 50 <= _wc(s) <= 170:
            e.append("scenario: 50–170 words")
        ops = f.get("options") or []
        if len(ops) != 2 or not all(isinstance(o, dict) and _str(o.get("name"), 2, 40) and _str(o.get("summary"), 5, 300)
                                    for o in ops):
            e.append("options: exactly 2 objects with a short name and a summary")
        elif isinstance(s, str) and not all(o["name"].lower() in s.lower() for o in ops):
            e.append("each option's name must appear in the scenario")
        c = f.get("considerations") or []
        if not 3 <= len(c) <= 6:
            e.append("considerations: 3–6 strings (trade-offs, risks a good answer names)")
    elif test == "W5":
        if not _str(f.get("topic"), 5, 120) or not _str(f.get("fact"), 10, 300):
            e.append("topic and fact: strings")
    elif test == "S2":
        p = f.get("paragraph", "")
        if not _str(p) or not 80 <= _wc(p) <= 120:
            e.append("paragraph: 80–120 words")
        elif not 8 <= tm.fk_grade(p) <= 14:
            e.append(f"paragraph: readability grade 8–14 (got {tm.fk_grade(p)})")
    elif test == "S3":
        s = f.get("sentence", "")
        n = len(s.split()) if isinstance(s, str) else 0
        if not 6 <= n <= 14:
            e.append("sentence: 6–14 words")
        t = f.get("targets") or []
        if len(t) != 3 or len(set(t)) != 3 or not all(isinstance(i, int) and 0 <= i < n for i in t):
            e.append("targets: 3 distinct word indices (0-based, split on spaces) to stress")
    elif test in ("S4", "S6"):
        if not _str(f.get("prompt"), 10, 200):
            e.append("prompt: 10–200 characters")
    elif test == "S5":
        nodes = f.get("nodes") or []
        ids = {n.get("id") for n in nodes if isinstance(n, dict)}
        if not 3 <= len(nodes) <= 7:
            e.append("nodes: 3–7")
        for n in nodes:
            if not isinstance(n, dict) or not _str(n.get("id"), 1, 20) or not _str(n.get("label"), 1, 30):
                e.append("each node needs id and label (≤30 chars)")
            elif not all(isinstance(n.get(k), (int, float)) and 0 <= n[k] <= 100 for k in ("x", "y")):
                e.append(f"node {n.get('id')}: x and y in 0–100")
        for ed in f.get("edges") or []:
            if not isinstance(ed, dict) or ed.get("from") not in ids or ed.get("to") not in ids:
                e.append("each edge needs from/to naming node ids")
        if not f.get("edges"):
            e.append("edges: at least one")
        kp = f.get("key_points") or []
        if not 5 <= len(kp) <= 7:
            e.append("key_points: 5–7 hidden points a complete explanation covers")
        if not _str(f.get("title"), 3, 60):
            e.append("title: a string")
    elif test == "S7":
        if not _str(f.get("scenario"), 20, 400):
            e.append("scenario: a manager's question with enough context, 20–400 characters")
    else:
        e.append(f"{test} is not a bank-backed test")
    return e


def counts(con: sqlite3.Connection) -> dict:
    out = {}
    for t in battery.WRITING + battery.SPEAKING:
        if t.get("bank"):
            n = con.execute("SELECT COUNT(*) FROM forms WHERE test=? AND used_attempt IS NULL", (t["id"],)).fetchone()[0]
            out[t["id"]] = n
    return out


def add(con: sqlite3.Connection, test: str, form: dict, source: str = "agent") -> int:
    errs = validate(test, form)
    if errs:
        raise ValueError(f"{test}: " + "; ".join(errs))
    return con.execute("INSERT INTO forms(tool, test, body_json, source, created_at) VALUES(?,?,?,?,?)",
                       (battery.tool_of(test), test, db.dumps(form), source, db.now())).lastrowid


def ensure_stock(con: sqlite3.Connection, tool: str | None = None) -> list[int]:
    """Queue a bank_fill job for every bank-backed test below LOW_WATER. Returns the job ids."""
    ids = []
    for test, n in counts(con).items():
        if tool and battery.tool_of(test) != tool:
            continue
        if n < LOW_WATER:
            ids.append(jobs.create(con, "bank_fill", {"test": test, "count": FILL_COUNT}, dedupe_on=("test",)))
    return ids


def take(con: sqlite3.Connection, test: str, attempt_id: int) -> dict | None:
    """Reserve one unused form for an attempt (random among the unused)."""
    rs = db.rows(con.execute("SELECT * FROM forms WHERE test=? AND used_attempt IS NULL", (test,)))
    if not rs:
        return None
    f = random.choice(rs)
    con.execute("UPDATE forms SET used_attempt=? WHERE id=?", (attempt_id, f["id"]))
    return f


# ---------------------------------------------------------------- W6: the vault

def vault_path(con: sqlite3.Connection) -> Path | None:
    """The `vault_path` setting, else `COACH_VAULT`; None when neither is set (W6 then has no notes)."""
    v = db.setting(con, "vault_path", None)
    return Path(v).expanduser() if v else config.vault_default()


VAULT_HINT = "set COACH_VAULT=<dir> in .env, or run `{cmd} config set vault_path <dir>`"


DEFAULT_INCLUDE = ["."]      # the whole vault; narrow it with `config set vault_include a,b,c`


SKIP_NAME = re.compile(r"answers?|exercises?|template|index|readme|todo|dashboard|checklist|quiz|flashcards?|glossary|"
                       r"changelog|security|license", re.I)
SKIP_DIRS = {"node_modules", "vendor", "data", "dist", "build", "site-packages", "venv", "take-home"}
MIN_PROSE = 0.35


def prose_share(text: str) -> float:
    """Share of words that sit in plain paragraphs (not tables, quotes, lists, headings, code or form blanks)."""
    total = prose = 0
    in_code = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        n = len(s.split())
        total += n
        if in_code or not s or s[0] in "|>#-*+_" or re.match(r"\d+[.)] ", s):
            continue
        prose += n
    return prose / total if total else 0.0


def vault_notes(con: sqlite3.Connection) -> list[Path]:
    """Notes W6 may draw from: markdown files under the `vault_include` folders (your own notes, not clipped docs or
    chat logs), 120–4,000 words, mostly prose (≥ 35% of words in paragraphs — the vault is list-heavy), not worksheets or indexes, no symlinks
    or dot-folders."""
    root = vault_path(con)
    if root is None or not root.is_dir():
        return []
    out = []
    for inc in db.setting(con, "vault_include", DEFAULT_INCLUDE):
        base = root / inc
        if not base.is_dir():
            continue
        for p in base.rglob("*.md"):
            rel = p.relative_to(root)
            if p.is_symlink() or not p.is_file() or any(x.startswith(".") for x in rel.parts):
                continue
            if any(SKIP_NAME.search(x) for x in rel.parts) or SKIP_DIRS & set(rel.parts[:-1]):
                continue
            try:
                text = p.read_text(errors="ignore")
            except OSError:
                continue
            if 120 <= _wc(text) <= 4000 and prose_share(text) >= MIN_PROSE:
                out.append(p)
    return sorted(out)


def pick_note(con: sqlite3.Connection) -> dict | None:
    used = set(db.setting(con, "vault_used", []))
    root = vault_path(con)
    notes = [p for p in vault_notes(con) if str(p.relative_to(root)) not in used]
    if not notes:
        return None
    p = random.choice(notes)
    rel = str(p.relative_to(root))
    db.set_setting(con, "vault_used", sorted(used | {rel}))
    text = p.read_text(errors="ignore")
    text = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.S)
    return {"path": rel, "note": text[:6000]}
