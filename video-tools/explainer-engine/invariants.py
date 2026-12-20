#!/usr/bin/env python3
"""invariants — one checker for a project's structure: a list of plain-language violations, empty when consistent.

    python3 $ENGINE/invariants.py <project> [--structure] [--json]
    (xv build runs it before assembling, then again on the built files)

What must hold (each failure is one line naming the scene or file and the fix):
  scenes.json      a list of scenes with unique ids; each is voiced ({"vo": …}) or fixed ({"fixed": seconds > 0})
  timeline.json    the same ids in the same order as scenes.json; durations > 0; each scene starts where the one
                   before it ends; total = the last scene's end; v1 timelines (current timeline.py) also keep
                   every start on the frame grid and start_frame / frames equal to start / duration in frames;
                   a fixed scene lasts its `fixed` seconds, rounded up to whole frames
  scenes/<id>.html every timeline scene has its fragment
Derived files, checked against a fresh recompute from timeline.json (skipped with --structure, i.e. before a build):
  timeline.js      holds the same data as timeline.json (compared as parsed JSON, so key order does not matter)
  index.html       one slot per scene, in order, with the timeline's start and duration (widened by the fragment's
                   `<!-- overlay: s -->`, as assemble.py writes it); no slot for a scene the timeline no longer has;
                   compositions/<id>.html for every slot
Notes are not violations: a v0 timeline (the first format) is read as it is (migrate.LEGACY), so its starts may sit off
the frame grid; the note says how to snap them.

Output (schema_version 1): {schema_version, project, checked: {...counts}, violations: [str], notes: [str]}.
Pure core (`check_data`) on parsed data; `check` reads the files. Exit 1 when there are violations.
Idea seen in Graphite (MIT/Apache-2.0): one validator returning every broken invariant, run after every step,
with caches compared against a fresh computation.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import migrate  # noqa: E402

SCHEMA_VERSION = 1
FPS = 30
EPS = 2.5e-6     # a v1 timeline rounds start and duration to 6 places each, so start + duration can miss the next start by 1e-6 + float noise (27.833334 vs 27.833333)
EPS_V0 = 1.5e-3  # v0 timelines rounded to 3 places
OVERLAY = re.compile(r"<!-- overlay: ([\d.]+) -->")  # assemble.parse_fragment's marker
SLOT = re.compile(r'<div id="(?P<id>[\w-]+)-slot" data-composition-id="(?P=id)"[^>]*?data-start="(?P<start>-?[\d.]+)"'
                  r'[^>]*?data-duration="(?P<dur>[\d.]+)"')


def frames_up(seconds: float, fps: int = FPS) -> int:
    """Whole frames covering `seconds` (timeline.to_frames, restated so this module reads no other step)."""
    return math.ceil(seconds * fps - 1e-9)


def _ids(items: list[dict], what: str, out: list[str]) -> list[str]:
    ids = []
    for i, s in enumerate(items):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"]:
            out.append(f"{what}: item {i} has no id (fix: give every scene an \"id\")")
            continue
        ids.append(s["id"])
    for sid, n in sorted(Counter(ids).items()):
        if n > 1:
            out.append(f"{what}: scene {sid} is listed {n} times (fix: ids must be unique)")
    return ids


def check_data(scenes: list | None, timeline: dict | None, fragments: set[str] | None = None,
               timeline_js: str | None = None, index_html: str | None = None,
               compositions: set[str] | None = None, overlays: dict[str, float] | None = None) -> dict:
    """The pure checker. Pass None for what a project does not have; `fragments` / `compositions` are the scene ids
    with a scenes/<id>.html / compositions/<id>.html file; `overlays` the scenes whose fragment widens its slot
    (seconds each side). Returns {violations, notes, checked}."""
    v, notes, checked = [], [], Counter()
    if scenes is None:
        v.append("no scenes.json (fix: ./xv new NN writes one)")
        return {"violations": v, "notes": notes, "checked": dict(checked)}
    if not isinstance(scenes, list):
        v.append("scenes.json is not a list of scenes (fix: [{\"id\": …, \"vo\": …} | {\"id\": …, \"fixed\": s}, …])")
        return {"violations": v, "notes": notes, "checked": dict(checked)}
    sids = _ids(scenes, "scenes.json", v)
    by_id = {s["id"]: s for s in scenes if isinstance(s, dict) and "id" in s}
    for s in scenes:
        if not isinstance(s, dict) or "id" not in s:
            continue
        checked["scenes"] += 1
        if "fixed" in s:
            if not isinstance(s["fixed"], (int, float)) or isinstance(s["fixed"], bool) or s["fixed"] <= 0:
                v.append(f"scenes.json: {s['id']}: fixed {s['fixed']!r} must be seconds > 0 (fix: e.g. \"fixed\": 1.8)")
        elif not s.get("vo"):
            v.append(f"scenes.json: {s['id']}: neither voiced (\"vo\") nor fixed (\"fixed\") (fix: add \"vo\": \"s01\" or \"fixed\": 1.8)")
    if timeline is None:
        notes.append("no timeline.json yet (./xv voice NN writes it); timeline checks skipped")
        return {"violations": v, "notes": notes, "checked": dict(checked)}
    tv = migrate.version(timeline)
    fps = timeline.get("fps", FPS)
    rows = timeline.get("scenes")
    if not isinstance(rows, list) or not rows:
        v.append("timeline.json has no scenes (fix: ./xv voice NN, or timeline.py)")
        return {"violations": v, "notes": notes, "checked": dict(checked)}
    tids = _ids(rows, "timeline.json", v)
    missing, extra = [i for i in sids if i not in tids], [i for i in tids if i not in sids]
    if missing:
        v.append(f"timeline.json lacks {', '.join(missing)} from scenes.json (fix: re-run timeline.py / ./xv voice NN)")
    if extra:
        v.append(f"timeline.json has {', '.join(extra)}, which scenes.json does not (fix: re-run timeline.py)")
    if not missing and not extra and sids != tids:
        v.append("timeline.json lists the scenes in another order than scenes.json (fix: re-run timeline.py)")
    eps = EPS if tv >= 1 else EPS_V0
    end, off_grid = 0.0, []
    for r in rows:
        if not isinstance(r, dict) or "id" not in r:
            continue
        sid = r["id"]
        checked["timeline_rows"] += 1
        try:
            start, dur = float(r["start"]), float(r["duration"])
        except (KeyError, TypeError, ValueError):
            v.append(f"timeline.json: {sid}: start and duration must be numbers (fix: re-run timeline.py)")
            continue
        if not (math.isfinite(start) and math.isfinite(dur)):
            v.append(f"timeline.json: {sid}: start {start} / duration {dur} is not finite (fix: re-run timeline.py)")
            continue
        if dur <= 0:
            v.append(f"timeline.json: {sid}: duration {dur} must be > 0 (fix: re-run timeline.py; check its voice clip)")
        if abs(start - end) > eps:
            v.append(f"timeline.json: {sid} starts at {start}, but the scene before ends at {round(end, 6)} "
                     "(fix: re-run timeline.py; scenes are back to back)")
        for name, t in (("start", start), ("duration", dur)):
            if abs(t * fps - round(t * fps)) > 1e-6 * max(1.0, t * fps):
                if tv >= 1:
                    v.append(f"timeline.json: {sid}: {name} {t} is off the {fps} fps frame grid (fix: re-run timeline.py)")
                elif name == "start":
                    off_grid.append(sid)
        if tv >= 1:
            if r.get("start_frame") != round(start * fps) or r.get("frames") != round(dur * fps):
                v.append(f"timeline.json: {sid}: start_frame/frames {r.get('start_frame')}/{r.get('frames')} disagree "
                         f"with start/duration {start}/{dur} (fix: re-run timeline.py)")
        sc = by_id.get(sid)
        if sc and "fixed" in sc and isinstance(sc["fixed"], (int, float)) and sc["fixed"] > 0:
            want = frames_up(sc["fixed"], fps) / fps
            if abs(dur - want) > (eps if tv >= 1 else 1 / fps):
                v.append(f"timeline.json: {sid}: duration {dur}, but scenes.json fixes it at {sc['fixed']} s "
                         "(fix: re-run timeline.py)")
        end = start + dur
    total = timeline.get("total")
    if not isinstance(total, (int, float)) or abs(total - end) > eps:
        v.append(f"timeline.json: total {total!r} ≠ the last scene's end {round(end, 6)} (fix: re-run timeline.py)")
    if tv >= 1 and timeline.get("frames") is not None and timeline["frames"] != round(end * fps):
        v.append(f"timeline.json: frames {timeline['frames']} ≠ {round(end * fps)} (fix: re-run timeline.py)")
    if off_grid:
        notes.append(f"legacy v0 timeline: {len(off_grid)} scene start(s) off the {fps} fps grid "
                     f"({', '.join(off_grid[:4])}{' …' if len(off_grid) > 4 else ''}); re-running timeline.py snaps them "
                     "but moves the cuts, so re-check the video after")
    if fragments is not None:
        for sid in tids:
            checked["fragments"] += 1
            if sid not in fragments:
                v.append(f"scenes/{sid}.html is missing (fix: write the scene fragment, or drop {sid} from scenes.json)")
    # ---- derived files against a fresh recompute
    if timeline_js is not None:
        checked["derived"] += 1
        m = re.fullmatch(r"\s*window\.TIMELINE\s*=\s*(.*?);?\s*", timeline_js, re.S)
        try:
            data = json.loads(m[1]) if m else None
        except json.JSONDecodeError:
            data = None
        if data is None:
            v.append("timeline.js is not `window.TIMELINE = {…};` (fix: re-run timeline.py)")
        elif data != timeline:
            diff = migrate.field_changes(timeline, data)
            v.append(f"timeline.js disagrees with timeline.json ({len(diff)} field(s), first: {diff[0]}) "
                     "(fix: re-run timeline.py)")
    if index_html is not None:
        checked["derived"] += 1
        slots = [(m["id"], float(m["start"]), float(m["dur"])) for m in SLOT.finditer(index_html)]
        sl = {s[0]: s for s in slots}
        ov = overlays or {}
        want = [(r["id"], float(r["start"]) - ov.get(r["id"], 0.0), float(r["duration"]) + 2 * ov.get(r["id"], 0.0))
                for r in rows if isinstance(r, dict) and "id" in r]
        stale = [i for i, _, _ in want if i not in sl]
        gone = [i for i, _, _ in slots if i not in {w[0] for w in want}]
        if stale:
            v.append(f"index.html has no slot for {', '.join(stale)} (fix: ./xv build NN)")
        if gone:
            v.append(f"index.html still has {', '.join(gone)}, which the timeline no longer has (fix: ./xv build NN)")
        for sid, start, dur in want:
            if sid in sl and (abs(sl[sid][1] - start) > 1.5e-3 or abs(sl[sid][2] - dur) > 1.5e-3):
                v.append(f"index.html: {sid} slot at {sl[sid][1]}+{sl[sid][2]}, timeline says {start}+{dur} "
                         "(fix: ./xv build NN)")
        if not stale and not gone and [s[0] for s in slots] != [w[0] for w in want]:
            v.append("index.html orders the slots unlike timeline.json (fix: ./xv build NN)")
        if compositions is not None:
            for sid, _, _ in slots:
                if sid not in compositions:
                    v.append(f"index.html has a slot for {sid} but no compositions/{sid}.html (fix: ./xv build NN)")
    return {"violations": v, "notes": notes, "checked": dict(sorted(checked.items()))}


def _read_json(p: Path, kind: str | None = None):
    if not p.exists():
        return None
    try:
        return migrate.load(p, kind)[0] if kind else json.loads(p.read_text())
    except (json.JSONDecodeError, migrate.MigrateError) as e:
        raise SystemExit(f"error: {p}: {e}\n  fix: rebuild it with the step that writes it")


def check(proj: Path, derived: bool = True) -> dict:
    """Read a project folder and run check_data. `derived=False` skips timeline.js / index.html (before a build)."""
    proj = Path(proj)
    frag = {f.stem for f in (proj / "scenes").glob("*.html")} if (proj / "scenes").is_dir() else set()
    ovs = {}
    for f in sorted((proj / "scenes").glob("*.html")) if (proj / "scenes").is_dir() else []:
        m = OVERLAY.search(f.read_text())
        if m:
            ovs[f.stem] = float(m[1])
    comps = {f.stem for f in (proj / "compositions").glob("*.html")} if (proj / "compositions").is_dir() else set()
    res = check_data(_read_json(proj / "scenes.json"), _read_json(proj / "timeline.json", "timeline"), frag,
                     (proj / "timeline.js").read_text() if derived and (proj / "timeline.js").exists() else None,
                     (proj / "index.html").read_text() if derived and (proj / "index.html").exists() else None,
                     comps if derived else None, ovs)
    return {"schema_version": SCHEMA_VERSION, "project": proj.name, **res}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="a project's structural invariants: plain-language violations")
    ap.add_argument("project")
    ap.add_argument("--structure", action="store_true", help="skip the derived files (timeline.js, index.html)")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    a = ap.parse_args(argv)
    p = Path(a.project)
    if not p.is_dir():
        print(f"error: no project folder {a.project}\n  fix: pass the folder that holds scenes.json", file=sys.stderr)
        return 2
    r = check(p, derived=not a.structure)
    if a.json:
        print(json.dumps(r, indent=1, sort_keys=True))
    else:
        for x in r["violations"]:
            print(f"  violation: {x}")
        for x in r["notes"]:
            print(f"  note: {x}")
        print(f"{r['project']}: {len(r['violations'])} violation(s)")
    return 1 if r["violations"] else 0


if __name__ == "__main__":
    sys.exit(main())
