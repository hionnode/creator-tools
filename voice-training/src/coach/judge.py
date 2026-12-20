"""What Claude Code reads (`pack`) and what it may write back (`save`) for every agent job.

The validators are the contract: a profile level needs evidence, every evidence quote must be text the user actually
wrote or said, roadmaps focus on the weakest skills, reviews flag and explain but never rewrite, and every bank form
passes `bank.validate`. `save` rejects with reasons; the agent fixes and saves again.
"""

from __future__ import annotations

import json
import re
import sqlite3
import statistics
from datetime import date, timedelta

from . import bank, battery, config, db, jobs
from . import textmetrics as tm

RETAKE_WEEKS = 6
ESTIMATED = ("fluency", "variety")     # speaking skills that lean on estimated word times
REWRITE_KEYS = {"rewrite", "rewritten", "suggestion", "suggested", "replacement", "replace_with", "fixed", "better"}


class Invalid(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


def _rubric(name: str) -> str:
    p = config.RUBRICS / f"{name}.md"
    return p.read_text() if p.exists() else f"(rubric {name}.md missing)"


# ---------------------------------------------------------------- loading

def attempt(con: sqlite3.Connection, aid: int) -> dict:
    a = db.row(con.execute("SELECT * FROM attempts WHERE id=?", (aid,)).fetchone())
    if not a:
        raise KeyError(f"attempt {aid} not found")
    a["responses"] = db.rows(con.execute("SELECT * FROM responses WHERE attempt_id=? ORDER BY test, part", (aid,)))
    return a


def response_text(r: dict) -> str:
    """Everything the user produced for one response, as one searchable string."""
    if r.get("transcript"):
        return r["transcript"].get("text") or ""
    parts = [r.get("text") or ""]
    ans = r.get("answer") or {}
    parts.append(ans.get("tldr") or "")
    parts += ans.get("hooks") or []
    return "\n".join(p for p in parts if p)


def writing_baseline(con: sqlite3.Connection, before_attempt: int | None = None) -> dict:
    """The user's own earlier typed writing: finished attempts' answers plus practice docs they typed (≥90% typed)."""
    texts = []
    q = "SELECT r.* FROM responses r JOIN attempts a ON a.id=r.attempt_id WHERE a.tool='writing' AND a.status='done'"
    args: tuple = ()
    if before_attempt:
        q += " AND a.id < ?"
        args = (before_attempt,)
    for r in db.rows(con.execute(q, args)):
        texts.append(response_text(r))
    for d in db.rows(con.execute("SELECT * FROM docs")):
        tot = d["typed_chars"] + d["pasted_chars"]
        if tot and d["typed_chars"] / tot >= 0.9:
            texts.append(d["body"])
    return tm.style_profile("\n\n".join(texts))


# ---------------------------------------------------------------- pack

def pack(con: sqlite3.Connection, job: dict) -> str:
    k, p = job["kind"], job["params"]
    head = f"# Job {job['id']} · {k}\n\nWhen done: write the JSON envelope to a file, then\n`{config.CMD} save {job['id']} --file <path> --model <your model id>`\n\n"
    if k == "bank_fill":
        return head + _pack_bank(con, p)
    if k in ("judge_writing", "judge_speaking"):
        return head + _pack_attempt(con, p["attempt"])
    if k == "review_take":
        return head + _pack_take(con, p["take"])
    if k == "review_doc":
        return head + _pack_doc(con, p["review"])
    raise ValueError(f"unknown job kind {k}")


def _pack_bank(con, p) -> str:
    test = p["test"]
    t = battery.TESTS[test]
    existing = db.rows(con.execute("SELECT body_json FROM forms WHERE test=?", (test,)))
    seen = []
    for f in existing:
        b = f["body"]
        seen.append(b.get("concept") or b.get("title") or b.get("topic") or b.get("prompt") or b.get("sentence")
                    or (b.get("scenario") or b.get("passage") or b.get("paragraph") or "")[:90])
    out = [f"Write **{p.get('count', bank.FILL_COUNT)} new forms** for test **{test} · {t['name']}** ({t['what']}).",
           "", "Envelope: `{\"forms\": [ {...}, {...} ]}` — every form must pass the schema below or none are stored.",
           "", "## Already in the bank (do not repeat these topics)", ""]
    out += [f"- {s}" for s in seen] or ["- (none yet)"]
    out += ["", "## Rules and schema", "", _rubric("bank")]
    return "\n".join(out)


def _form_for(a: dict, test: str) -> dict:
    for t in a["plan"]["tests"]:
        if t["test"] == test:
            return t.get("form") or {}
    return {}


def _pack_attempt(con, aid: int) -> str:
    a = attempt(con, aid)
    tool = a["tool"]
    out = [f"Judge **{tool} attempt {aid}** (started {date.fromtimestamp(a['started_at'])}). "
           f"Dimensions: {', '.join(battery.dims(tool))}.", ""]
    prev = db.row(con.execute("SELECT * FROM attempts WHERE tool=? AND status='done' AND id<? ORDER BY id DESC LIMIT 1",
                              (tool, aid)).fetchone())
    if prev and prev.get("profile"):
        lv = {d: v["level"] for d, v in prev["profile"]["dimensions"].items()}
        out += [f"Previous attempt {prev['id']} levels (context only; judge this attempt on its own evidence): "
                f"{json.dumps(lv)}", ""]
    for t in battery.battery(tool):
        rs = [r for r in a["responses"] if r["test"] == t["id"]]
        form = _form_for(a, t["id"])
        out += [f"## {t['id']} · {t['name']}", f"_{t['what']}_ · feeds: {', '.join(t['skills'])}", ""]
        if form:
            out += ["**Test material (hidden answer key included):**", "```json", json.dumps(form, ensure_ascii=False, indent=1)[:5000], "```", ""]
        if not rs:
            out += ["(no response)", ""]
            continue
        for r in rs:
            label = f"part {r['part']}" if len(rs) > 1 else "response"
            if tool == "writing":
                out += [f"**The user's {label}:**", "```text", response_text(r) or "(empty)", "```"]
                if r.get("answer") and r["answer"].get("order") is not None:
                    out += [f"Paragraph order given (true indices): {r['answer']['order']}"]
            else:
                tr = r.get("transcript") or {}
                out += [f"**Transcript, {label}** (Sarvam verbatim; fillers kept; word times estimated):", "```text",
                        tr.get("text") or "(no transcript)", "```"]
                if tr.get("chunks"):
                    out += ["Chunks: " + " | ".join(f"[{c['start']:.1f}s] {c['text'][:80]}" for c in tr["chunks"][:12])]
            if r.get("metrics"):
                m = {k: v for k, v in r["metrics"].items() if k not in ("pace_timeline", "fold")}
                out += ["**Measured:** `" + json.dumps(m, ensure_ascii=False) + "`"]
            if r.get("error"):
                out += [f"**Analysis error:** {r['error']}"]
            out += [""]
    out += ["## Rubric", "", _rubric(tool)]
    return "\n".join(out)


def _pack_take(con, tid: int) -> str:
    t = db.row(con.execute("SELECT * FROM takes WHERE id=?", (tid,)).fetchone())
    tr = t.get("transcript") or {}
    words = tr.get("words") or []
    lines = []
    for run in sorted({w["run"] for w in words}):
        ws = [w for w in words if w["run"] == run]
        lines.append(f"[{ws[0]['start']:.1f}s] " + " ".join(w["w"] for w in ws))
    m = {k: v for k, v in (t.get("metrics") or {}).items() if k != "pace_timeline"}
    hist = db.rows(con.execute("SELECT metrics_json FROM takes WHERE id<? AND analysis='done' ORDER BY id DESC LIMIT 12", (tid,)))
    trend = [{"wpm": h["metrics"].get("wpm"), "fillers_per_100": h["metrics"].get("fillers_per_100"),
              "f0_sd_st": h["metrics"].get("f0_sd_st")} for h in hist if h.get("metrics")]
    return "\n".join([f"Review **practice take {tid}** ({t['duration_s'] or 0:.0f} s).", "",
                      "**Script they were reading (may be empty for free talk):**", "```text", t.get("script") or "(free talk)", "```",
                      "**Transcript by speech run** (time = run start, from the audio):", "```text", *lines, "```",
                      "**Measured:** `" + json.dumps(m, ensure_ascii=False) + "`",
                      "**Earlier takes (newest first):** `" + json.dumps(trend) + "`", "", _rubric("reviews")])


def _pack_doc(con, rid: int) -> str:
    r = db.row(con.execute("SELECT * FROM reviews WHERE id=?", (rid,)).fetchone())
    det = tm.technical_flags(r["body_snapshot"]) if r["mode"] == "technical" else tm.correctness_flags(r["body_snapshot"])
    return "\n".join([f"Review **doc {r['doc_id']}** in **{r['mode']}** mode (review {rid}).", "",
                      "**The text (flag only spans that appear verbatim here):**", "```text", r["body_snapshot"], "```",
                      "**Already flagged by the deterministic checks (don't repeat these):** `"
                      + json.dumps([{'quote': f['quote'], 'rule': f['rule']} for f in det['flags']], ensure_ascii=False) + "`",
                      "", _rubric("reviews")])


# ---------------------------------------------------------------- save

def save(con: sqlite3.Connection, job: dict, env: dict, model: str) -> dict:
    if job["status"] in ("done", "failed"):
        raise Invalid([f"job {job['id']} is already {job['status']}"])
    k, p = job["kind"], job["params"]
    if not isinstance(env, dict):
        raise Invalid(["the envelope must be a JSON object"])
    if k == "bank_fill":
        res = _save_bank(con, p, env)
    elif k in ("judge_writing", "judge_speaking"):
        res = _save_attempt(con, p["attempt"], env, model)
    elif k == "review_take":
        res = _save_take(con, p["take"], env)
    elif k == "review_doc":
        res = _save_doc(con, p["review"], env)
    else:
        raise Invalid([f"unknown job kind {k}"])
    jobs.done(con, job["id"], res)
    return res


def _save_bank(con, p, env) -> dict:
    forms = env.get("forms")
    if not isinstance(forms, list) or not forms:
        raise Invalid(["forms: a non-empty list"])
    errs = []
    for i, f in enumerate(forms):
        errs += [f"form {i}: {e}" for e in bank.validate(p["test"], f)]
    if errs:
        raise Invalid(errs)
    ids = [bank.add(con, p["test"], f) for f in forms]
    return {"test": p["test"], "added": ids}


def _check_quote(errs: list[str], where: str, quote, haystacks: list[str]) -> None:
    if not isinstance(quote, str) or not 3 <= len(quote.strip()) <= 300:
        errs.append(f"{where}: quote must be 3–300 characters")
        return
    if not any(tm.contains(h, quote) for h in haystacks):
        errs.append(f"{where}: quote {quote[:60]!r} is not in what the user wrote/said for that test — copy it exactly")


def _save_attempt(con, aid: int, env: dict, model: str) -> dict:
    a = attempt(con, aid)
    tool = a["tool"]
    dims = battery.dims(tool)
    errs: list[str] = []
    by_test: dict[str, list[str]] = {}
    for r in a["responses"]:
        by_test.setdefault(r["test"], []).append(response_text(r))
    if tool == "writing":                      # W1's evidence may quote the original passage (a fact that was lost)
        f = _form_for(a, "W1")
        if f.get("passage"):
            by_test.setdefault("W1", []).append(f["passage"])
    h = env.get("headline")
    if not isinstance(h, str) or not 10 <= len(h) <= 140:
        errs.append("headline: 10–140 characters, one sentence, plain words")
    D = env.get("dimensions")
    if not isinstance(D, dict) or set(D) != set(dims):
        errs.append(f"dimensions: exactly {dims}")
        raise Invalid(errs)
    for d in dims:
        v = D[d]
        if not isinstance(v, dict):
            errs.append(f"{d}: an object")
            continue
        lv = v.get("level")
        if not isinstance(lv, int) or not 1 <= lv <= 4:
            errs.append(f"{d}.level: an integer 1–4")
        sp = v.get("spread")
        if sp is not None:
            if not (isinstance(sp, list) and len(sp) == 3 and all(isinstance(x, int) and 1 <= x <= 4 for x in sp)):
                errs.append(f"{d}.spread: three integer levels from three independent judge passes")
            elif isinstance(lv, int) and lv != int(statistics.median(sp)):
                errs.append(f"{d}.level must be the median of spread {sp}")
        for key, hi in (("value", 40), ("band", 60)):
            if not isinstance(v.get(key), str) or not 1 <= len(v[key]) <= hi:
                errs.append(f"{d}.{key}: a string of at most {hi} characters")
        ev = v.get("evidence")
        if not isinstance(ev, list) or not 1 <= len(ev) <= 3:
            errs.append(f"{d}.evidence: 1–3 items")
            continue
        for i, e in enumerate(ev):
            if not isinstance(e, dict) or e.get("test") not in by_test:
                errs.append(f"{d}.evidence[{i}].test: one of {sorted(by_test)}")
                continue
            _check_quote(errs, f"{d}.evidence[{i}]", e.get("quote"), by_test[e["test"]])
            if not isinstance(e.get("note"), str) or not 5 <= len(e["note"]) <= 240:
                errs.append(f"{d}.evidence[{i}].note: 5–240 characters")
    if tool == "speaking":
        for d in ESTIMATED:
            if isinstance(D.get(d), dict) and not D[d].get("provisional"):
                errs.append(f"{d}.provisional: must be true; its word times are estimated")
    focus = env.get("focus")
    levels = {d: D[d].get("level") for d in dims if isinstance(D.get(d), dict) and isinstance(D[d].get("level"), int)}
    eligible = {d: lv for d, lv in levels.items() if not D[d].get("provisional")}
    if not isinstance(focus, list) or len(focus) != 2 or len(set(focus)) != 2 or not set(focus) <= set(dims):
        errs.append("focus: exactly 2 distinct dimensions")
    elif len(eligible) >= 2:
        cutoff = sorted(eligible.values())[1]
        for f in focus:
            if f not in eligible:
                errs.append(f"focus: {f} is provisional and can't be a focus")
            elif eligible[f] > cutoff:
                errs.append(f"focus: {f} (level {eligible[f]}) is not among the two weakest (cut-off level {cutoff})")
    R = env.get("roadmap")
    if not isinstance(R, dict):
        errs.append("roadmap: an object")
    else:
        for key, hi in (("why", 400), ("not_the_goal", 300)):
            if not isinstance(R.get(key), str) or not 10 <= len(R[key]) <= hi:
                errs.append(f"roadmap.{key}: 10–{hi} characters")
        nx = R.get("next")
        if not isinstance(nx, list) or len(nx) > 2 or not set(nx) <= set(dims):
            errs.append("roadmap.next: up to 2 dimensions that come after this plan")
        days = R.get("days")
        if tool == "speaking":                 # practice is the daily session (session.py), so there is no day plan
            if days is not None:
                errs.append("roadmap.days: leave it out for speaking")
        elif not isinstance(days, list) or len(days) != 14:
            errs.append("roadmap.days: exactly 14 days")
        else:
            for i, dd in enumerate(days):
                if not isinstance(dd, dict):
                    errs.append(f"roadmap.days[{i}]: an object")
                    continue
                if dd.get("focus") not in (list(focus or []) + ["light"]):
                    errs.append(f"roadmap.days[{i}].focus: one of the focus dimensions or 'light'")
                if not isinstance(dd.get("title"), str) or not 3 <= len(dd["title"]) <= 60:
                    errs.append(f"roadmap.days[{i}].title: 3–60 characters")
                steps = dd.get("steps")
                if not isinstance(steps, list) or not 1 <= len(steps) <= 3:
                    errs.append(f"roadmap.days[{i}].steps: 1–3 steps")
                    continue
                for j, s in enumerate(steps):
                    if not isinstance(s, dict) or not isinstance(s.get("text"), str) or not 10 <= len(s["text"]) <= 220:
                        errs.append(f"roadmap.days[{i}].steps[{j}].text: 10–220 characters")
                    if not isinstance(s.get("minutes"), int) or not 1 <= s["minutes"] <= 10:
                        errs.append(f"roadmap.days[{i}].steps[{j}].minutes: 1–10")
                total = sum(s.get("minutes", 0) for s in steps if isinstance(s, dict) and isinstance(s.get("minutes"), int))
                if total > 15:
                    errs.append(f"roadmap.days[{i}]: {total} min is too long (15 max)")
    if errs:
        raise Invalid(errs)
    finished = a["finished_at"] or db.now()
    start = date.fromtimestamp(finished) + timedelta(days=1)
    profile = dict(env, judged_by=model, plan_start=start.isoformat(),
                   retake_on=(date.fromtimestamp(finished) + timedelta(weeks=RETAKE_WEEKS)).isoformat())
    con.execute("UPDATE attempts SET status='done', profile_json=?, judge_model=? WHERE id=?",
                (db.dumps(profile), model, aid))
    return {"attempt": aid, "levels": {d: D[d]["level"] for d in dims}, "focus": focus}


def _no_rewrites(errs: list[str], where: str, obj: dict, source: str) -> None:
    bad = REWRITE_KEYS & set(obj)
    if bad:
        errs.append(f"{where}: no rewrite fields ({sorted(bad)}). Point at the problem and explain; the user writes the fix")
    note = obj.get("note") or ""
    for q in re.findall(r"[“\"]([^”\"]{40,})[”\"]", note):
        if len(q.split()) > 8 and not tm.contains(source, q):
            errs.append(f"{where}: the note quotes new wording ({q[:50]!r}…). That's a rewrite; describe the fix instead")


def _save_take(con, tid: int, env: dict) -> dict:
    t = db.row(con.execute("SELECT * FROM takes WHERE id=?", (tid,)).fetchone())
    tr = t.get("transcript") or {}
    text = tr.get("text") or ""
    dur = float(t.get("duration_s") or 0)
    errs: list[str] = []
    notes = env.get("notes")
    if not isinstance(notes, list) or len(notes) != 3:
        errs.append("notes: exactly 3")
        notes = []
    kinds = []
    for i, n in enumerate(notes):
        if not isinstance(n, dict):
            errs.append(f"notes[{i}]: an object")
            continue
        if not isinstance(n.get("t"), (int, float)) or not 0 <= n["t"] <= dur + 1:
            errs.append(f"notes[{i}].t: seconds within the take (0–{dur:.0f})")
        _check_quote(errs, f"notes[{i}]", n.get("quote"), [text])
        if not isinstance(n.get("note"), str) or not 10 <= len(n["note"]) <= 280:
            errs.append(f"notes[{i}].note: 10–280 characters")
        if n.get("kind") not in ("fix", "keep"):
            errs.append(f"notes[{i}].kind: 'fix' or 'keep'")
        kinds.append(n.get("kind"))
        _no_rewrites(errs, f"notes[{i}]", n, text)
    if notes and "keep" not in kinds:
        errs.append("notes: at least one 'keep' — say what worked, too")
    dr = env.get("drills")
    if not isinstance(dr, list) or not 1 <= len(dr) <= 3 or not all(
            isinstance(x, dict) and isinstance(x.get("text"), str) and 10 <= len(x["text"]) <= 200
            and isinstance(x.get("minutes"), int) and 1 <= x["minutes"] <= 5 for x in dr):
        errs.append("drills: 1–3 items {text (10–200 chars), minutes 1–5}")
    if errs:
        raise Invalid(errs)
    review = {"notes": notes, "drills": dr, "summary": env.get("summary") or ""}
    con.execute("UPDATE takes SET review_json=? WHERE id=?", (db.dumps(review), tid))
    return {"take": tid}


def _save_doc(con, rid: int, env: dict) -> dict:
    r = db.row(con.execute("SELECT * FROM reviews WHERE id=?", (rid,)).fetchone())
    src = r["body_snapshot"]
    errs: list[str] = []
    flags = env.get("flags")
    if not isinstance(flags, list) or len(flags) > 12:
        errs.append("flags: a list of at most 12")
        flags = []
    for i, f in enumerate(flags):
        if not isinstance(f, dict):
            errs.append(f"flags[{i}]: an object")
            continue
        q = f.get("quote")
        if not isinstance(q, str) or not q.strip() or q not in src:
            errs.append(f"flags[{i}].quote: must appear verbatim (exact characters) in the text")
        if f.get("severity") not in ("violation", "nit", "note"):
            errs.append(f"flags[{i}].severity: violation | nit | note")
        if not isinstance(f.get("rule"), str) or not 3 <= len(f["rule"]) <= 80:
            errs.append(f"flags[{i}].rule: the rule's name, 3–80 characters")
        n = f.get("note")
        if not isinstance(n, str) or not 10 <= len(n) <= 400 or len(n.split()) > 60:
            errs.append(f"flags[{i}].note: 10–400 characters, at most 60 words")
        _no_rewrites(errs, f"flags[{i}]", f, src)
    if errs:
        raise Invalid(errs)
    out = []
    for f in flags:
        s = src.find(f["quote"])
        out.append({"kind": "claude", "start": s, "end": s + len(f["quote"]), "quote": f["quote"], "rule": f["rule"],
                    "severity": f["severity"], "note": f["note"]})
    con.execute("UPDATE reviews SET result_json=?, status='done' WHERE id=?",
                (db.dumps({"flags": out, "summary": env.get("summary") or ""}), rid))
    return {"review": rid, "flags": len(out)}
