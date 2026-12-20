"""The operations behind the HTTP API and the CLI: attempts, responses, practice docs and takes, and the server
worker's audio analysis."""

from __future__ import annotations

import sqlite3
import traceback
from datetime import date
from pathlib import Path

from . import bank, battery, config, db, jobs, judge
from . import textmetrics as tm


class Conflict(RuntimeError):
    pass


# ---------------------------------------------------------------- attempts

def start_attempt(con: sqlite3.Connection, tool: str) -> dict:
    if tool not in ("writing", "speaking"):
        raise ValueError("tool: writing | speaking")
    cur = db.row(con.execute("SELECT * FROM attempts WHERE tool=? AND status='in_progress' ORDER BY id DESC LIMIT 1",
                             (tool,)).fetchone())
    if cur:
        return attempt_view(con, cur["id"])
    missing = [t for t, n in bank.counts(con).items() if battery.tool_of(t) == tool and n == 0]
    if missing:
        bank.ensure_stock(con, tool)
        raise Conflict(f"the test bank is empty for {', '.join(missing)}. Claude Code has been asked to write new "
                       f"forms; start again once it has")
    note = None
    if tool == "writing":
        note = bank.pick_note(con)
        if not note:
            raise Conflict(f"no usable note in the vault ({bank.vault_path(con) or 'not set'}); "
                           + bank.VAULT_HINT.format(cmd=config.CMD))
    aid = con.execute("INSERT INTO attempts(tool, plan_json, started_at) VALUES(?,?,?)",
                      (tool, "{}", db.now())).lastrowid
    tests = []
    for t in battery.battery(tool):
        if t["id"] == "W6":
            tests.append({"test": "W6", "form": note})
        elif t.get("bank"):
            f = bank.take(con, t["id"], aid)
            tests.append({"test": t["id"], "form_id": f["id"], "form": f["body"]})
        else:
            tests.append({"test": t["id"], "form": {}})
    con.execute("UPDATE attempts SET plan_json=? WHERE id=?", (db.dumps({"tests": tests}), aid))
    bank.ensure_stock(con, tool)                          # top up for the next retake
    return attempt_view(con, aid)


def attempt_view(con: sqlite3.Connection, aid: int) -> dict:
    a = judge.attempt(con, aid)
    for r in a["responses"]:
        if r.get("transcript"):
            r["transcript"] = {"text": r["transcript"].get("text", "")}
        r.pop("audio_path", None)
    tests = []
    for t in battery.battery(a["tool"]):
        plan = next((x for x in a["plan"].get("tests", []) if x["test"] == t["id"]), {})
        form = dict(plan.get("form") or {})
        if a["status"] == "in_progress":                  # the answer key never reaches the page mid-test
            for k in ("errors", "facts", "key_points", "tldr_points", "considerations", "terms"):
                form.pop(k, None)
            if t["id"] == "W3" and "paragraphs" in form:
                form["shuffled"] = _shuffle(len(form["paragraphs"]), aid)
        done_parts = [r["part"] for r in a["responses"] if r["test"] == t["id"]]
        tests.append(dict(t, form=form, done_parts=done_parts))
    a["tests"] = tests
    a["rainbow"] = battery.RAINBOW
    j = con.execute("SELECT id, status FROM jobs WHERE kind IN ('judge_writing','judge_speaking') AND "
                    "json_extract(params_json,'$.attempt')=? ORDER BY id DESC LIMIT 1", (aid,)).fetchone()
    a["judge_job"] = dict(j) if j else None
    return a


def _shuffle(n: int, seed: int) -> list[int]:
    import random
    order = list(range(n))
    rnd = random.Random(seed * 7919)
    while order == list(range(n)):
        rnd.shuffle(order)
    return order


def save_writing(con: sqlite3.Connection, aid: int, test: str, text: str | None, answer: dict | None) -> dict:
    a = judge.attempt(con, aid)
    if a["status"] != "in_progress":
        raise Conflict("this attempt is finished")
    form = judge._form_for(a, test)
    text = (text or "").strip()
    answer = answer or {}
    if test == "W1":
        m = tm.w1(form, text)
    elif test == "W2":
        m = tm.w2(form, text)
    elif test == "W3":
        m = tm.w3(form, answer)
    elif test == "W4":
        m = tm.w4(form, text)
    elif test == "W5":
        m = tm.w5(form, answer)
    elif test == "W6":
        m = tm.w6(form, text, judge.writing_baseline(con, aid))
    else:
        raise ValueError(f"{test} is not a writing test")
    con.execute("INSERT INTO responses(attempt_id, test, part, form_id, text, answer_json, metrics_json, analysis, created_at) "
                "VALUES(?,?,0,?,?,?,?,'done',?) ON CONFLICT(attempt_id, test, part) DO UPDATE SET text=excluded.text, "
                "answer_json=excluded.answer_json, metrics_json=excluded.metrics_json",
                (aid, test, None, text, db.dumps(answer), db.dumps(m), db.now()))
    return m


def save_audio(con: sqlite3.Connection, aid: int, test: str, part: int, data: bytes, ext: str = "webm") -> int:
    a = judge.attempt(con, aid)
    if a["status"] != "in_progress":
        raise Conflict("this attempt is finished")
    if test not in battery.TESTS or battery.tool_of(test) != "speaking":
        raise ValueError(f"{test} is not a speaking test")
    d = config.AUDIO / f"attempt-{aid}"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{test}-{part}.{ext}"
    path.write_bytes(data)
    con.execute("INSERT INTO responses(attempt_id, test, part, audio_path, analysis, created_at) VALUES(?,?,?,?,'pending',?) "
                "ON CONFLICT(attempt_id, test, part) DO UPDATE SET audio_path=excluded.audio_path, analysis='pending', "
                "transcript_json=NULL, metrics_json=NULL, error=NULL", (aid, test, part, str(path), db.now()))
    rid = con.execute("SELECT id FROM responses WHERE attempt_id=? AND test=? AND part=?", (aid, test, part)).fetchone()[0]
    jobs.create(con, "analyse_audio", {"response": rid})
    return rid


def finish(con: sqlite3.Connection, aid: int) -> dict:
    a = judge.attempt(con, aid)
    if a["status"] != "in_progress":
        return attempt_view(con, aid)
    have = {(r["test"], r["part"]) for r in a["responses"]}
    need = [(t["id"], p) for t in battery.battery(a["tool"]) for p in range(t.get("parts", 1))]
    missing = [f"{t}" + (f" part {p + 1}" if p else "") for t, p in need if (t, p) not in have]
    if missing:
        raise Conflict("not answered yet: " + ", ".join(missing))
    con.execute("UPDATE attempts SET status='analysing', finished_at=? WHERE id=?", (db.now(), aid))
    maybe_queue_judge(con, aid)
    return attempt_view(con, aid)


def maybe_queue_judge(con: sqlite3.Connection, aid: int) -> None:
    a = judge.attempt(con, aid)
    if a["status"] != "analysing":
        return
    if any(r["analysis"] in ("pending", "running") for r in a["responses"]):
        return
    con.execute("UPDATE attempts SET status='judging' WHERE id=?", (aid,))
    jobs.create(con, f"judge_{a['tool']}", {"attempt": aid}, dedupe_on=("attempt",))


def discard(con: sqlite3.Connection, aid: int) -> None:
    con.execute("UPDATE attempts SET status='discarded' WHERE id=? AND status='in_progress'", (aid,))


def summary(con: sqlite3.Connection, tool: str) -> dict:
    all_ = db.rows(con.execute("SELECT id, status, profile_json, started_at, finished_at FROM attempts WHERE tool=? "
                               "AND status!='discarded' ORDER BY id", (tool,)))
    done = [a for a in all_ if a["status"] == "done"]
    open_ = [a for a in all_ if a["status"] != "done"]
    history = [{"attempt": a["id"], "date": date.fromtimestamp(a["finished_at"] or a["started_at"]).isoformat(),
                "levels": {d: v["level"] for d, v in a["profile"]["dimensions"].items()}} for a in done]
    latest = done[-1] if done else None
    drills = []
    if latest:
        drills = [dict(r) for r in con.execute("SELECT day, idx, done_at FROM drills WHERE attempt_id=?", (latest["id"],))]
    return {"tool": tool, "battery": battery.battery(tool), "dims": battery.dims(tool), "labels": battery.DIM_LABELS,
            "latest": latest, "open": open_[-1] if open_ else None, "history": history, "drills": drills,
            "next_day": next_day(con, latest) if latest and latest["profile"]["roadmap"].get("days") else None,
            "sessions": con.execute("SELECT COUNT(*) FROM sessions WHERE finished_at IS NOT NULL").fetchone()[0],
            "bank": {t: n for t, n in bank.counts(con).items() if battery.tool_of(t) == tool}}


def set_drill(con: sqlite3.Connection, aid: int, day: int, idx: int, done: bool) -> None:
    con.execute("INSERT INTO drills(attempt_id, day, idx, done_at) VALUES(?,?,?,?) ON CONFLICT(attempt_id, day, idx) "
                "DO UPDATE SET done_at=excluded.done_at", (aid, day, idx, db.now() if done else None))


# ---------------------------------------------------------------- the writing plan

def next_day(con: sqlite3.Connection, a: dict) -> int | None:
    """The first plan day with a step not done. The plan moves when you practise, not with the calendar, so a missed
    day is never skipped. None once all days are done."""
    done = {(r["day"], r["idx"]) for r in con.execute(
        "SELECT day, idx FROM drills WHERE attempt_id=? AND done_at IS NOT NULL", (a["id"],))}
    for i, d in enumerate(a["profile"]["roadmap"]["days"]):
        if any((i, j) not in done for j in range(len(d["steps"]))):
            return i
    return None


# ---------------------------------------------------------------- practice: docs

def doc_save(con: sqlite3.Connection, did: int | None, title: str, body: str, typed: int, pasted: int) -> dict:
    t = db.now()
    if did:
        con.execute("UPDATE docs SET title=?, body=?, typed_chars=typed_chars+?, pasted_chars=pasted_chars+?, updated_at=? "
                    "WHERE id=?", (title, body, max(0, typed), max(0, pasted), t, did))
    else:
        did = con.execute("INSERT INTO docs(title, body, typed_chars, pasted_chars, created_at, updated_at) "
                          "VALUES(?,?,?,?,?,?)", (title, body, max(0, typed), max(0, pasted), t, t)).lastrowid
    return db.row(con.execute("SELECT * FROM docs WHERE id=?", (did,)).fetchone())


def check(text: str, mode: str) -> dict:
    if mode == "technical":
        return tm.technical_flags(text)
    if mode == "correctness":
        return tm.correctness_flags(text)
    return tm.clarity_flags(text)


def request_review(con: sqlite3.Connection, did: int, mode: str) -> dict:
    if mode not in ("technical", "correctness", "clarity"):
        raise ValueError("mode: clarity | correctness | technical")
    d = db.row(con.execute("SELECT * FROM docs WHERE id=?", (did,)).fetchone())
    if not d or len(tm.words(d["body"])) < 20:
        raise Conflict("write at least 20 words first")
    rid = con.execute("INSERT INTO reviews(doc_id, mode, body_snapshot, created_at) VALUES(?,?,?,?)",
                      (did, mode, d["body"], db.now())).lastrowid
    jobs.create(con, "review_doc", {"review": rid})
    return db.row(con.execute("SELECT * FROM reviews WHERE id=?", (rid,)).fetchone())


# ---------------------------------------------------------------- practice: takes

def save_take(con: sqlite3.Connection, data: bytes, script: str, ext: str = "webm", review: bool = True) -> int:
    """Store a recording and queue its measurement. `review` also asks Claude Code for notes once it is transcribed."""
    if not data:
        raise ValueError("the recording is empty")
    tid = con.execute("INSERT INTO takes(script, created_at) VALUES(?,?)", (script, db.now())).lastrowid
    d = config.AUDIO / "takes"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"take-{tid}.{ext}"
    p.write_bytes(data)
    con.execute("UPDATE takes SET audio_path=? WHERE id=?", (str(p), tid))
    jobs.create(con, "analyse_audio", {"take": tid, "review": review})
    return tid


# ---------------------------------------------------------------- the worker's job

def run_analyse(con: sqlite3.Connection, job: dict) -> None:
    from . import speech
    p = job["params"]
    lang = db.setting(con, "speech_language", "en-IN")
    if "take" in p:
        t = db.row(con.execute("SELECT * FROM takes WHERE id=?", (p["take"],)).fetchone())
        try:
            # without a key, a take still gets its pitch and length; the assessment does need the transcript
            r = speech.analyse(Path(t["audio_path"]), lang, want_transcript=bool(config.sarvam_key()))
            con.execute("UPDATE takes SET transcript_json=?, metrics_json=?, duration_s=?, analysis='done' WHERE id=?",
                        (db.dumps(r["transcript"]), db.dumps(r["metrics"]), r["metrics"]["duration_s"], t["id"]))
            if p.get("review", True) and r["transcript"] and r["transcript"].get("text"):
                jobs.create(con, "review_take", {"take": t["id"]})
        except Exception as e:  # noqa: BLE001 — the error is shown on the page
            con.execute("UPDATE takes SET analysis='failed', error=? WHERE id=?", (str(e)[:500], t["id"]))
            raise
        return
    r_ = db.row(con.execute("SELECT * FROM responses WHERE id=?", (p["response"],)).fetchone())
    a = judge.attempt(con, r_["attempt_id"])
    con.execute("UPDATE responses SET analysis='running' WHERE id=?", (r_["id"],))
    try:
        test = r_["test"]
        res = speech.analyse(Path(r_["audio_path"]), lang, want_transcript=test != "S1")
        m, tr = res["metrics"], res["transcript"]
        form = judge._form_for(a, test)
        if test == "S1":
            m["range"] = speech.s1_range(res["_ac"])
        elif test == "S2" and tr:
            ref = battery.RAINBOW if r_["part"] == 0 else form.get("paragraph", "")
            m["wer"] = speech.wer(ref, tr["text"])
        s1 = next((x for x in a["responses"] if x["test"] == "S1" and x.get("metrics")), None)
        if s1 and s1["metrics"].get("range", {}).get("range_st") and m.get("f0_range_st") is not None:
            m["range_used"] = round(m["f0_range_st"] / s1["metrics"]["range"]["range_st"], 2)
        if s1 and s1["metrics"].get("db_mean") and m.get("db_mean") is not None:
            m["db_vs_s1"] = round(m["db_mean"] - s1["metrics"]["db_mean"], 1)
        con.execute("UPDATE responses SET transcript_json=?, metrics_json=?, duration_s=?, analysis='done', error=NULL "
                    "WHERE id=?", (db.dumps(tr) if tr else None, db.dumps(m), m.get("duration_s"), r_["id"]))
    except Exception as e:  # noqa: BLE001
        con.execute("UPDATE responses SET analysis='failed', error=? WHERE id=?", (f"{type(e).__name__}: {e}"[:500], r_["id"]))
        traceback.print_exc()
    maybe_queue_judge(con, r_["attempt_id"])
