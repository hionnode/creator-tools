#!/usr/bin/env python3
"""A content calendar for reels you make yourself. Standard library only; everything stays in ./data.

  ./reels types [--no-camera] [--max-minutes N]     the reel types, with the time each one takes
  ./reels setup --file profile.json                 check and save your setup (the discover skill writes this file)
  ./reels profile                                   show your setup
  ./reels add "<idea>" --type ID [--who W] [--claim C] [--proof P] [--angle A] [--minutes N]
  ./reels next                                      the one thing to do now, with everything saved about that reel
  ./reels write ID --lines "..." "..."              save the lines the person wrote (or --file lines.txt)
  ./reels script ID                                 print those lines, one per line
  ./reels clips ID FILE...                          remember where the filmed clips are
  ./reels todo ID "<one small step>"                what they said they'd do next; cleared when the reel moves on
  ./reels plan [--week YYYY-MM-DD]                  put waiting ideas on posting days, within your hours
  ./reels work [--week YYYY-MM-DD]                  what to write, film and edit that week, grouped so you set up once
  ./reels list [--all]
  ./reels status ID written|filmed|edited           move a reel along
  ./reels card ID                                   what to get ready, and what to check before posting
  ./reels posted ID --url LINK [--took MINUTES]     your own times replace the estimates after three of a type
  ./reels move ID YYYY-MM-DD  ·  ./reels unplan ID  ·  ./reels drop ID
  ./reels show                                      write data/calendar.html and open it
  ./reels export                                    write data/calendar.ics

It never posts, and it never makes up an idea: a day with no idea stays empty.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
import tempfile
import webbrowser
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("REELS_DATA") or ROOT / "data")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
PLATFORMS = ["instagram", "youtube", "linkedin", "x"]
STAGES = ["idea", "written", "filmed", "edited", "posted"]
ANGLES = ["opinion", "how-to", "list", "answer", "story", "mistake"]
FIRST_GAP = 2         # days between planning and posting the very first reel, so nobody starts with a deadline today
MOST_WEEKS = 4        # a reel too long for one week is spread over up to this many
POSTING = 15          # minutes to write the caption, check it and post
BEGINNER = 1.5        # everything takes longer at first...
BEGINNER_REELS = 8    # ...until this many are posted
OWN_TIMES = 3         # reels of one type with a logged time before your own median replaces the estimate
CHECKS = ["The first line says the point", "Captions are on, and you read every word of them", "No words or faces near the top, bottom or side edges",
          "It's under three minutes", "You have the right to the music and to every clip", "Everyone in it said yes",
          "Paid or AI-altered? Use the platform's label"]
LEFT = {"idea": ("prep", "film", "edit"), "written": ("film", "edit"), "filmed": ("edit",), "edited": (), "posted": ()}


class Bad(ValueError):
    """Something the person can fix. Shown as one line, without a traceback."""


# ------------------------------------------------------------ files

def types() -> dict[str, dict]:
    f = Path(os.environ.get("REELS_TYPES") or ROOT / "types.json")
    return {t["id"]: t for t in json.loads(f.read_text(encoding="utf-8"))["types"]}


def _read(name: str, default):
    f = DATA / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default


def _write(name: str, text: str) -> Path:
    """Write beside the target, then swap, so a crash never leaves half a file."""
    DATA.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, DATA / name)
    return DATA / name


def load() -> list[dict]:
    return _read("reels.json", [])


def save(reels: list[dict]) -> None:
    _write("reels.json", json.dumps(reels, ensure_ascii=False, indent=1))


def profile() -> dict:
    p = _read("profile.json", None)
    if not p:
        raise Bad("no setup yet. In Claude Code say \"set me up\", or run ./reels setup --file profile.json")
    return p


# ------------------------------------------------------------ rules

def check_profile(p: dict) -> list[str]:
    e = []
    unknown = set(p) - {"goal", "audience", "platforms", "minutes_per_week", "post_days", "on_camera", "own_voice", "topics", "off_limits"}
    if unknown:
        e.append(f"not a setting: {', '.join(sorted(unknown))}")
    for k in ("goal", "audience"):
        if k in p or k == "audience":
            if not isinstance(p.get(k), str) or not p[k].strip():
                e.append(f"{k}: one plain sentence")
    pl = p.get("platforms", PLATFORMS)
    if not isinstance(pl, list) or not pl or not set(pl) <= set(PLATFORMS):
        e.append(f"platforms: one or more of {', '.join(PLATFORMS)}")
    m = p.get("minutes_per_week", 60)
    if not isinstance(m, int) or isinstance(m, bool) or not 30 <= m <= 2400:
        e.append("minutes_per_week: a whole number from 30 to 2400")
    d = p.get("post_days", ["mon"])
    if not isinstance(d, list) or not d or len(set(d)) != len(d) or not set(d) <= set(DAYS):
        e.append(f"post_days: one or more of {', '.join(DAYS)}, each once")
    for k in ("on_camera", "own_voice"):
        if not isinstance(p.get(k), bool):
            e.append(f"{k}: true or false")
    for k in ("topics", "off_limits"):
        if not isinstance(p.get(k, []), list) or not all(isinstance(x, str) for x in p.get(k, [])):
            e.append(f"{k}: a list of short phrases")
    return e


def allowed(t: dict, p: dict) -> bool:
    return (p["on_camera"] or not t["on_camera"]) and (p["own_voice"] or not t["voice"])


def pace(reels: list[dict], T: dict) -> dict[str, float]:
    """How long each type really takes, against its estimate: your own median once there is enough, else a beginner's margin."""
    slow = BEGINNER if sum(r["stage"] == "posted" for r in reels) < BEGINNER_REELS else 1
    out = {}
    for k, t in T.items():
        took = [r["took"] for r in reels if r["type"] == k and r.get("took")]
        out[k] = median(took) / (sum(t["minutes"].values()) + POSTING) if len(took) >= OWN_TIMES else slow
    return out


def minutes(r: dict, T: dict, speed: dict[str, float], steps: tuple | None = None) -> int:
    """Minutes still to do, for all remaining steps or just the ones named."""
    if r["stage"] == "posted":
        return 0
    t = {**T[r["type"]]["minutes"], "post": POSTING}
    left = [k for k in (*LEFT[r["stage"]], "post") if steps is None or k in steps]
    return round(sum(t[k] for k in left) * (r["minutes"] / sum(t.values()) if r.get("minutes") else speed[r["type"]]))


def monday(text: str | None, today: date) -> date:
    d = parse_day(text) if text else today
    return d - timedelta(days=d.weekday())


def parse_day(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise Bad(f"{text!r} is not a date like 2026-12-31") from None


def find(reels: list[dict], rid: int) -> dict:
    r = next((r for r in reels if r["id"] == rid), None)
    if not r:
        raise Bad(f"no reel {rid}; see ./reels list")
    return r


def in_week(reels: list[dict], start: date) -> list[dict]:
    days = {(start + timedelta(days=i)).isoformat() for i in range(7)}
    return sorted((r for r in reels if r.get("day") in days), key=lambda r: (r["day"], r["id"]))


def weeks(r: dict) -> int:
    return r.get("weeks") or 1


def working_on(reels: list[dict], start: date) -> list[dict]:
    """Reels to work on that week: posted in it, or later when the work is spread over several weeks."""
    return sorted((r for r in reels if r.get("day") and 0 <= (monday(r["day"], start) - start).days // 7 < weeks(r)),
                  key=lambda r: (r["day"], r["id"]))


def week_to_plan(reels: list[dict], p: dict, today: date) -> date:
    """This week, or the next one when every posting day in it has gone."""
    start = monday(None, today)
    return start if any(start + timedelta(days=DAYS.index(d)) >= soonest(reels, today) for d in p["post_days"]) else start + timedelta(days=7)


def soonest(reels: list[dict], today: date) -> date:
    return today if any(r["stage"] == "posted" for r in reels) else today + timedelta(days=FIRST_GAP)


def plan(reels: list[dict], p: dict, T: dict, start: date, today: date) -> dict:
    """Place waiting ideas, oldest first, on free posting days. Stops at the weekly hours; reports what it left."""
    there, speed = in_week(reels, start), pace(reels, T)
    busy = working_on(reels, start)
    used, budget = sum(round(minutes(r, T, speed) / weeks(r)) for r in busy), p["minutes_per_week"]
    taken = {r["day"] for r in there}
    free = [d for i in range(7) if DAYS[i] in p["post_days"]
            for d in [start + timedelta(days=i)] if d >= soonest(reels, today) and d.isoformat() not in taken]
    placed, too_long, not_for_you = [], [], []
    for r in [r for r in reels if not r.get("day") and r["stage"] != "posted"]:
        if not allowed(T[r["type"]], p):
            not_for_you.append(r)
        elif not free:
            break
        elif used + minutes(r, T, speed) > budget:
            n = -(-minutes(r, T, speed) // budget)
            later = [start + timedelta(days=7 * i) for i in range(n)]
            if n > 1 and not busy and not placed and n <= MOST_WEEKS and not any(working_on(reels, w) for w in later):
                # one reel that needs more than a week's time: work on it for n weeks, and nothing else
                r["day"] = min(later[-1] + timedelta(days=DAYS.index(d)) for d in p["post_days"]).isoformat()
                r["weeks"] = n
                used = round(minutes(r, T, speed) / n)
                placed.append(r)
                break
            too_long.append(r)
        else:
            r["day"] = free.pop(0).isoformat()
            used += minutes(r, T, speed)
            placed.append(r)
    return {"placed": placed, "empty": [d.isoformat() for d in free], "too_long": too_long,
            "not_for_you": not_for_you, "used": used}


def work(reels: list[dict], T: dict, speed: dict[str, float]) -> list[tuple[str, str, list[dict], int]]:
    """(step, setup, reels, minutes): reels that share a setup come together, so you set up once."""
    out = []
    for step in ("prep", "film", "edit"):
        groups: dict[str, list[dict]] = {}
        for r in reels:
            if step in LEFT[r["stage"]]:
                groups.setdefault(T[r["type"]]["setup"] if step == "film" else "", []).append(r)
        for setup, rs in groups.items():
            mins = sum(minutes(r, T, speed, (step,)) for r in rs)
            out.append((step, setup, rs, mins))
    return out


# ------------------------------------------------------------ output

def due(r: dict, today: date) -> str:
    if not r.get("day"):
        return "no day chosen"
    n = (date.fromisoformat(r["day"]) - today).days
    when = "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days" if n > 1 else "a day that has passed; move it, no harm done"
    return f"{date.fromisoformat(r['day']):%A %d %B}, {when}"


def up_next(reels: list[dict], T: dict, today: date) -> str:
    """One reel, one step. The reel with the nearest day, else the one that has waited longest."""
    todo = sorted((r for r in reels if r["stage"] != "posted"), key=lambda r: (r.get("day") or "9999", r["id"]))
    if not todo:
        return "Nothing started.\nNext: ask what they fixed, finished or got asked about this week."
    r, n = todo[0], len(todo) - 1
    step = {"idea": f"write it: {'finish the lines' if r.get('lines') else 'four lines, in their own words'}",
            "written": "say it out loud three times, then film it", "filmed": "edit it", "edited": "check it and post it"}[r["stage"]]
    out = [f"Reel {r['id']}: {r['idea']}", f"Post day: {due(r, today)}", f"Stage: {r['stage']} · {T[r['type']]['name']}"]
    out += [f"{k.title()}: {r[k]}" for k in ("who", "claim", "proof") if r.get(k)]
    if r.get("lines"):
        out += ["Their lines:"] + [f"  {x}" for x in r["lines"]]
    if r.get("clips"):
        out += ["Clips:"] + [f"  {x}{'' if Path(x).exists() else '  (not there any more)'}" for x in r["clips"]]
    if r.get("todo"):
        out.append(f"They said they'd do this first: {r['todo']}")
    out.append(f"Next: {step}")
    if n:
        out.append(f"({n} more after this one. Don't bring them up unless asked.)")
    return "\n".join(out)


def line(r: dict, T: dict) -> str:
    return f"{r['id']:>3}  {r.get('day') or 'waiting   '}  {r['stage']:<7}  {T[r['type']]['name']:<26}  {r['idea']}"


def page(reels: list[dict], T: dict, today: date) -> str:
    e = html.escape
    days = [date.fromisoformat(r["day"]) for r in reels if r.get("day")]
    first = min(days + [today])
    last = max(days + [today + timedelta(days=27)])
    d = first - timedelta(days=first.weekday())
    rows = []
    while d <= last:
        cells = []
        for i in range(7):
            x = d + timedelta(days=i)
            rs = "".join(f'<p class="{r["stage"]}"><b>{e(r["idea"])}</b><br>{e(T[r["type"]]["name"])}, {r["stage"]}</p>'
                         for r in reels if r.get("day") == x.isoformat())
            now = ' class="now"' if x == today else ""
            cells.append(f"<td{now}><time>{x.day} {x:%b}</time>{rs}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
        d += timedelta(days=7)
    waiting = "".join(f"<li>{e(r['idea'])} ({e(T[r['type']]['name'])})</li>" for r in reels if not r.get("day")) or "<li>None</li>"
    heads = "".join(f"<th scope=col>{x.title()}</th>" for x in DAYS)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Reel calendar</title><style>
:root{{color-scheme:light dark;--bg:light-dark(#fff,#191919);--ink:light-dark(#1d1d1d,#eee);--line:light-dark(#ccc,#444);--go:light-dark(#0a5f48,#7ad3b4)}}
body{{font:15px/1.4 system-ui,sans-serif;margin:24px;background:var(--bg);color:var(--ink)}}
.wrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;min-width:800px;table-layout:fixed}}
td{{border:1px solid var(--line);height:96px;vertical-align:top;padding:8px;overflow-wrap:anywhere}}th{{text-align:left;padding:8px}}
p{{margin:8px 0 0;border-left:4px solid var(--line);padding-left:8px}}p.posted{{border-color:var(--go)}}
.now{{outline:3px solid var(--go);outline-offset:-3px}}</style>
<h1>Reel calendar</h1><div class="wrap"><table><thead><tr>{heads}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>
<h2>Waiting for a day</h2><ul>{waiting}</ul></html>"""


def ics(reels: list[dict], T: dict, now: datetime) -> str:
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    def fold(s: str) -> str:
        """Calendar files allow 75 bytes a line; a longer one continues after a space."""
        out, cur = [], ""
        for c in s:
            if len((cur + c).encode()) > 74:
                out.append(cur)
                cur = " "
            cur += c
        return "\r\n".join(out + [cur])

    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//creator-tools//reels//EN"]
    for r in reels:
        if r.get("day"):
            d = date.fromisoformat(r["day"])
            L += ["BEGIN:VEVENT", f"UID:reel-{r['id']}@creator-tools", f"DTSTAMP:{now:%Y%m%dT%H%M%SZ}",
                  f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{esc('Post: ' + r['idea'])}", f"DESCRIPTION:{esc(T[r['type']]['name'] + ', ' + r['stage'])}", "END:VEVENT"]
    return "\r\n".join(fold(x) for x in L + ["END:VCALENDAR"]) + "\r\n"


# ------------------------------------------------------------ commands

def run(argv: list[str], today: date | None = None) -> int:
    ap = argparse.ArgumentParser(prog="./reels", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("types"); c.add_argument("--no-camera", action="store_true"); c.add_argument("--max-minutes", type=int)
    c = s.add_parser("setup"); c.add_argument("--file", required=True)
    s.add_parser("profile")
    c = s.add_parser("add"); c.add_argument("idea"); c.add_argument("--type", required=True); c.add_argument("--minutes", type=int); c.add_argument("--angle", choices=ANGLES)
    for k in ("who", "claim", "proof"):
        c.add_argument(f"--{k}", default="")
    for k in ("plan", "work"):
        s.add_parser(k).add_argument("--week")
    s.add_parser("next")
    c = s.add_parser("write"); c.add_argument("id", type=int); c = c.add_mutually_exclusive_group(required=True)
    c.add_argument("--lines", nargs="+"); c.add_argument("--file")
    s.add_parser("script").add_argument("id", type=int)
    c = s.add_parser("clips"); c.add_argument("id", type=int); c.add_argument("files", nargs="+")
    c = s.add_parser("todo"); c.add_argument("id", type=int); c.add_argument("step")
    s.add_parser("list").add_argument("--all", action="store_true")
    c = s.add_parser("status"); c.add_argument("id", type=int); c.add_argument("stage", choices=STAGES[:-1])
    c = s.add_parser("posted"); c.add_argument("id", type=int); c.add_argument("--url", required=True); c.add_argument("--took", type=int)
    c = s.add_parser("move"); c.add_argument("id", type=int); c.add_argument("day")
    for k in ("card", "unplan", "drop"):
        s.add_parser(k).add_argument("id", type=int)
    s.add_parser("show").add_argument("--no-open", action="store_true")
    s.add_parser("export")
    a = ap.parse_args(argv)
    today = today or date.today()
    T, reels = types(), load()

    if a.cmd == "types":
        speed = pace(reels, T)
        for t in T.values():
            m = round((sum(t["minutes"].values()) + POSTING) * speed[t["id"]])
            if not (a.no_camera and t["on_camera"]) and not (a.max_minutes and m > a.max_minutes):
                print(f"{t['id']:<18} about {m:>3} min  {t['good_for']}")
    elif a.cmd == "setup":
        try:
            p = json.loads(Path(a.file).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as x:
            raise Bad(f"can't read {a.file}: {x}") from None
        errs = check_profile(p) if isinstance(p, dict) else ["the file must hold one JSON object"]
        if errs:
            raise Bad("setup not saved:\n  " + "\n  ".join(errs))
        _write("profile.json", json.dumps(p, ensure_ascii=False, indent=1))
        fit = [t for t in T.values() if allowed(t, p)]
        speed = pace(reels, T)
        need = len(p.get("post_days", []))
        quick = min(round((sum(t["minutes"].values()) + POSTING) * speed[t["id"]]) for t in fit) if fit else 0
        print(f"Saved. {len(fit)} of {len(T)} reel types fit your setup.")
        if fit and need > 1 and quick * need > p.get("minutes_per_week", 2400):
            print(f"{need} posting days won't fit: even the quickest type takes about {quick} minutes, and you have {p['minutes_per_week']} a week.")
    elif a.cmd == "profile":
        print(json.dumps(profile(), ensure_ascii=False, indent=1))
    elif a.cmd == "add":
        if a.type not in T:
            raise Bad(f"no type {a.type!r}; one of: {', '.join(T)}")
        if not a.idea.strip():
            raise Bad("the idea is empty")
        if a.minutes is not None and not 5 <= a.minutes <= 2400:
            raise Bad("--minutes: from 5 to 2400")
        r = {"id": max([x["id"] for x in reels], default=0) + 1, "idea": a.idea.strip(), "type": a.type, "angle": a.angle, "who": a.who,
             "claim": a.claim, "proof": a.proof, "minutes": a.minutes, "day": None, "stage": "idea", "url": None}
        save(reels + [r])
        print(line(r, T))
        if not a.proof:
            print("     No proof yet. What did you see, build or measure?")
    elif a.cmd == "plan":
        p = profile()
        for k, ask in (("minutes_per_week", "how much time they have in a week"), ("post_days", "which days they can post")):
            if k not in p:
                raise Bad(f"to plan a week, ask {ask} and add {k} to the setup. For one reel, ./reels move ID YYYY-MM-DD is enough")
        start = monday(a.week, today) if a.week else week_to_plan(reels, p, today)
        if not a.week and start > today:
            print("No posting day is left this week, so this is next week's plan.")
        got = plan(reels, p, T, start, today)
        save(reels)
        for r in got["placed"]:
            print(line(r, T))
            if weeks(r) > 1:
                print(f"     Longer than one week's time, so the work is spread over {weeks(r)} weeks.")
        print(f"Week of {start}: about {got['used']} of your {p['minutes_per_week']} minutes.")
        if got["empty"]:
            print(f"Empty days: {', '.join(got['empty'])}. Add an idea, or leave them empty.")
        for r in got["too_long"]:
            print(f"Didn't fit your time: {r['id']} {r['idea']} (about {minutes(r, T, pace(reels, T))} min)")
        for r in got["not_for_you"]:
            print(f"Doesn't fit your setup: {r['id']} {r['idea']} ({T[r['type']]['name']})")
    elif a.cmd == "work":
        start = monday(a.week, today)
        while not a.week and not any(LEFT[r["stage"]] for r in working_on(reels, start)) and any((r.get("day") or "") >= (start + timedelta(days=7)).isoformat() for r in reels):
            start += timedelta(days=7)
        if start > today:
            print(f"Week of {start}:")
        rows = work(working_on(reels, start), T, pace(reels, T))
        for step, setup, rs, m in rows:
            print(f"{step.title()}{', ' + setup if setup else ''}: about {m} min")
            for r in rs:
                print(f"  {r['id']} {r['idea']} (post {r['day']})")
        if not rows:
            print("Nothing to make this week.")
    elif a.cmd == "next":
        print(up_next(reels, T, today))
    elif a.cmd == "list":
        rs = [r for r in reels if a.all or r["stage"] != "posted"]
        print("\n".join(line(r, T) for r in sorted(rs, key=lambda r: (r.get("day") or "9999", r["id"]))) or "No reels yet.")
    elif a.cmd in ("show", "export"):
        if a.cmd == "show":
            f = _write("calendar.html", page(reels, T, today))
            if not a.no_open:
                webbrowser.open(f.as_uri())
        else:
            f = _write("calendar.ics", ics(reels, T, datetime.now(timezone.utc)))
        print(f)
    else:
        r = find(reels, a.id)
        if r["stage"] == "posted" and a.cmd not in ("drop", "card", "script"):
            raise Bad(f"reel {r['id']} is already posted")
        if a.cmd == "card":
            t = T[r["type"]]
            print(f"{line(r, T)}\nFor: {r['who'] or '?'}\nClaim: {r['claim'] or '?'}\nProof: {r['proof'] or '?'}")
            for k in ("lines", "clips"):
                if r.get(k):
                    print(f"{k.title()}:\n  " + "\n  ".join(r[k]))
            print(f"Get ready: {t['prepare']}.\nGoes wrong when: {t['fails_when']}.\nUsual length: {t['seconds']} seconds.\nBefore you post:")
            print("\n".join(f"  [ ] {c}" for c in CHECKS))
            return 0
        if a.cmd == "script":
            if not r.get("lines"):
                raise Bad(f"reel {r['id']} has no lines yet")
            print("\n".join(r["lines"]))
            return 0
        if a.cmd in ("status", "posted"):
            r.pop("todo", None)
        if a.cmd == "status":
            r["stage"] = a.stage
        elif a.cmd == "write":
            try:
                text = Path(a.file).read_text(encoding="utf-8").splitlines() if a.file else a.lines
            except OSError as x:
                raise Bad(f"can't read {a.file}: {x}") from None
            r["lines"] = [x.strip() for x in text if x.strip()]
            if not r["lines"]:
                raise Bad("there are no lines to save")
            if r["stage"] == "idea":
                r["stage"] = "written"
                r.pop("todo", None)
        elif a.cmd == "clips":
            found = [Path(x).expanduser().resolve() for x in a.files]
            gone = [str(x) for x in found if not x.is_file()]
            if gone:
                raise Bad("no file at " + ", ".join(gone))
            r["clips"] = list(dict.fromkeys([*r.get("clips", []), *map(str, found)]))
            if r["stage"] in ("idea", "written"):
                r["stage"] = "filmed"
                r.pop("todo", None)
        elif a.cmd == "todo":
            r["todo"] = a.step.strip()
        elif a.cmd == "posted":
            if not a.url.startswith(("https://", "http://")):
                raise Bad("--url: paste the full link to the post")
            if a.took is not None and not 5 <= a.took <= 2400:
                raise Bad("--took: minutes from 5 to 2400")
            r.update(stage="posted", url=a.url, took=a.took, day=r["day"] or today.isoformat())
        elif a.cmd == "move":
            r["day"] = parse_day(a.day).isoformat()
            r.pop("weeks", None)
        elif a.cmd == "unplan":
            r["day"] = None
            r.pop("weeks", None)
        if a.cmd == "drop":
            reels.remove(r)
        save(reels)
        print(f"Dropped: {r['idea']}" if a.cmd == "drop" else line(r, T))
    return 0


def main() -> int:
    try:
        return run(sys.argv[1:])
    except Bad as e:
        print(f"reels: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
