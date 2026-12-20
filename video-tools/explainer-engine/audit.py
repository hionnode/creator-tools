"""audit — timeline audit of a built explainer: motion measured against the cut, itself and the voice.

    python3 $ENGINE/audit.py <project> [--genre explainer] [--dead-beat 2.0] [--scene s03-watering …] [--geometry]

Loads every built scene once through the probe (probe.Session), reads its tweens, and checks them. Writes
<project>/review/timeline-audit.json (the file the render review page's beat strip reads) and prints a summary;
exits 1 when any finding has severity "error".

Codes (times are whole frames at --fps; a tween is "ambient" when it spans ≥ 90 % of its scene, like D.ambient's
drift, and is left out of mid_cut, dead_beat and idle_emphasis):
  overrun             error  a tween ends more than 1 frame after the scene: its end is never seen
  conflict            error  two tweens animate the same property of the same target at overlapping times; the
                             later one wins mid-flight, which reads as a jump
  mid_cut             warn   a tween is still moving at the cut (ends within the last frame, started before it);
                             deliberate for match-cut camera pushes, so it only warns
  flash_before_entry  warn   a tween fades a target in from opacity 0 / hidden, but one frame before it starts the
                             target is already visible (a CSS rule or a missing D.init shows it, then it blinks off)
  dead_beat           warn   the longest stretch with no tween running exceeds --dead-beat seconds
  idle_emphasis       warn   an emphasised phrase has no tween starting within ±0.6 s of when it is spoken

Scene code (always; static; file:line in `target`). A line holding "dk-allow: clock" or "dk-allow: debug" is
skipped for that code:
  wall_clock          warn   the scene's own script reads real time or unseeded randomness (Date.now, performance.now,
                             new Date, Math.random, setTimeout, setInterval, requestAnimationFrame): a render must be a
                             pure function of the timeline's time. Use tl time, Desk.rng(seed), tl.call
  debug_output        warn   console.log/debug/info/trace or `debugger` left in scene code

Geometry (only with --geometry: the probe's screen matrix and boxes, sampled every geometry_step seconds; a
condition must hold on geometry_hold consecutive samples, so entrances and exits that pass through it are not flagged):
  non_finite          error  a visible element's transform holds NaN or ∞ (one sample is enough)
  stuck_at_zero       warn   a visible element whose own transform is singular (scale 0) stays so, and no tween of it
                             runs later (one waiting at 0 for its entrance is fine): hide it instead
  text_small          warn   text whose rendered size (font px × smallest stretch) is under text_min_px
  text_squash         warn   text stretched unevenly: largest / smallest stretch above squash_max
  near_equal_gaps     warn   3+ sibling boxes in a row or column whose gaps differ by more than gap_equal_px but at most
                             gap_near_px (screen px): looks like a mistake; make them equal or clearly different

Words and emphasis:
  words     There are no measured per-word timings in vo/ (timings.json is per line; verify.json is STT text). The
            words come from the composition's SPOKEN map: assemble.phrase_times' estimate (speech between silences,
            spread by characters), the same numbers SAY() gives the scene script. words_source says so.
  emphasis  (1) curly-quoted phrases on SCRIPT.md `**Delivery:**` lines, matched to the scene through `**File:**
            vo/sNN.wav` ↔ timeline.json `vo`; (2) quoted phrases in the STORYBOARD.md frame table's "on screen" cell
            (the frame found by `src: compositions/<id>.html`) that occur in the scene's voice line. A phrase not in
            the voice line is a notice, never a guess. A scene with no voice gets a notice and no emphasis rule.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA_VERSION = 1
# Every threshold the audit reads, in one table; the module names below are views of it, and the output's
# "thresholds" block is written from it.
THRESHOLDS = {
    "dead_beat": {"documentary": 4.0, "explainer": 2.0, "shorts": 0.8, "promo": 0.6},  # s, per genre (qc.py's genres)
    "ambient_share": 0.9,      # share of the scene a tween spans to count as ambient drift
    "emphasis_window": 0.6,    # s either side of an emphasised word
    "geometry_step": 0.5,      # s between geometry samples (--geometry)
    "geometry_hold": 2,        # consecutive samples a geometry condition must hold
    "text_min_px": 14.0,       # rendered text size floor, scene px (1920×1080 stage)
    "squash_max": 1.15,        # largest / smallest stretch allowed on text
    "gap_equal_px": 0.1,       # gaps closer than this are equal
    "gap_near_px": 2.0,        # gaps that differ by more than gap_equal_px and at most this are "almost equal"
    "align_px": 2.0,           # box centres within this share a row (or a column)
}
DEAD_BEAT = THRESHOLDS["dead_beat"]
AMBIENT_SHARE = THRESHOLDS["ambient_share"]
EMPHASIS_WINDOW = THRESHOLDS["emphasis_window"]
SEVERITY = {"overrun": "error", "conflict": "error", "mid_cut": "warn", "flash_before_entry": "warn",
            "dead_beat": "warn", "idle_emphasis": "warn", "wall_clock": "warn", "debug_output": "warn",
            "non_finite": "error", "stuck_at_zero": "warn", "text_small": "warn", "text_squash": "warn",
            "near_equal_gaps": "warn"}
WORDS_SOURCE = "estimated: assemble.phrase_times (speech between silences, spread by characters), as SAY() uses"

# --------------------------------------------------------------------------------------------------- pure: rules


def frame(t: float, fps: int) -> int:
    return round(t * fps)


def is_ambient(tw: dict, duration: float) -> bool:
    return duration > 0 and (tw["end"] - tw["start"]) >= AMBIENT_SHARE * duration


def finding(scene: str, code: str, t: float, detail: str, target: str = "") -> dict:
    return {"scene": scene, "code": code, "severity": SEVERITY[code], "t": round(t, 3), "target": target, "detail": detail}


def sort_findings(fs: list[dict]) -> list[dict]:
    return sorted(fs, key=lambda f: (f["t"], f["code"], f["target"], f["detail"]))


def longest_gap(tweens: list[dict], duration: float) -> tuple[float, float]:
    """(start, end) of the longest stretch of [0, duration] with no tween running (pure)."""
    spans = sorted((max(0.0, w["start"]), min(duration, w["end"])) for w in tweens if w["end"] > w["start"])
    best, cur = (0.0, 0.0), 0.0
    for a, b in spans:
        if a > cur and a - cur > best[1] - best[0]:
            best = (cur, a)
        cur = max(cur, b)
    if duration > cur and duration - cur > best[1] - best[0]:
        best = (cur, duration)
    return (round(best[0], 3), round(best[1], 3))


def fades_in(tw: dict) -> bool:
    f = tw.get("from") or {}
    return (f.get("opacity") == 0 or f.get("autoAlpha") == 0 or f.get("visibility") == "hidden"
            or f.get("display") == "none")


def flash_requests(tweens: list[dict], fps: int = 30) -> list[tuple[float, str]]:
    """(time, target) pairs the probe must read for flash_before_entry: one frame before each fade-in (pure)."""
    out = set()
    for tw in tweens:
        if tw["end"] > tw["start"] and fades_in(tw) and frame(tw["start"], fps) >= 1:
            for tg in tw.get("targets") or [tw["target"]]:
                if not tg.startswith("object#"):
                    out.add((round((frame(tw["start"], fps) - 1) / fps, 3), tg))
    return sorted(out)


def audit(scene_tweens: list[dict], scene_duration: float, words: list[dict], emphasis: list[dict] | None,
          fps: int = 30, *, scene: str = "", dead_beat: float = DEAD_BEAT["explainer"],
          before: dict | None = None) -> list[dict]:
    """Findings for one scene (pure). tweens: [{start, end, target, targets?, props, ease, from?}] in scene-local
    seconds; emphasis: [{phrase, t}] or None to skip that rule; before: {"t.ttt": {target: {opacity, visible}}}
    from the probe at flash_requests' times, or None to skip flash_before_entry. `words` is carried for the caller."""
    fs: list[dict] = []
    D = frame(scene_duration, fps)
    moving = [w for w in scene_tweens if frame(w["end"], fps) > frame(w["start"], fps)]
    for w in moving:
        s, e = frame(w["start"], fps), frame(w["end"], fps)
        what = f"{w['target']} {'/'.join(w['props'])} {w['start']:.2f}–{w['end']:.2f}s"
        if e > D + 1:
            fs.append(finding(scene, "overrun", w["end"], f"{what} ends {(e - D) / fps:.2f}s after the scene "
                              f"({scene_duration:.2f}s): shorten it or start it earlier", w["target"]))
        elif e >= D and s < D and not is_ambient(w, scene_duration):
            fs.append(finding(scene, "mid_cut", w["start"], f"{what} is still moving at the cut ({scene_duration:.2f}s); "
                              "fine for a match-cut push, otherwise land it ≥ 1 frame before", w["target"]))
    # conflict: same target + prop, overlapping frames
    lanes: dict[tuple[str, str], list[dict]] = {}
    for w in moving:
        for tg in w.get("targets") or [w["target"]]:
            for p in w["props"]:
                lanes.setdefault((tg, p), []).append(w)
    for (tg, p), ws in sorted(lanes.items()):
        ws = sorted(ws, key=lambda w: (w["start"], w["end"]))
        for i, a in enumerate(ws):
            for b in ws[i + 1:]:
                if frame(b["start"], fps) >= frame(a["end"], fps):
                    break
                fs.append(finding(scene, "conflict", b["start"], f"{tg} {p}: {a['start']:.2f}–{a['end']:.2f}s and "
                                  f"{b['start']:.2f}–{b['end']:.2f}s overlap; the later tween takes over mid-flight "
                                  "(start it when the first ends, or tween another property)", tg))
    # dead beat: longest stretch with nothing but ambient drift running
    a, b = longest_gap([w for w in moving if not is_ambient(w, scene_duration)], scene_duration)
    if b - a > dead_beat:
        fs.append(finding(scene, "dead_beat", a, f"nothing moves for {b - a:.2f}s ({a:.2f}–{b:.2f}s; limit "
                          f"{dead_beat:.1f}s): add a beat or shorten the hold"))
    # idle emphasis
    if emphasis is not None:
        starts = [frame(w["start"], fps) for w in scene_tweens if not is_ambient(w, scene_duration)]
        win = frame(EMPHASIS_WINDOW, fps)
        for em in emphasis:
            t = frame(em["t"], fps)
            if not any(abs(s - t) <= win for s in starts):
                fs.append(finding(scene, "idle_emphasis", em["t"], f"\"{em['phrase']}\" is spoken at {em['t']:.2f}s "
                                  f"with no tween starting within ±{EMPHASIS_WINDOW}s (word time is estimated)"))
    # flash before entry
    if before is not None:
        for t, tg in flash_requests(scene_tweens, fps):
            st = (before.get(f"{t:.3f}") or {}).get(tg)
            if st and st.get("visible") and st.get("opacity", 0) > 0.01:
                start = (frame(t, fps) + 1) / fps
                fs.append(finding(scene, "flash_before_entry", t, f"{tg} is visible (opacity {st['opacity']:g}) one "
                                  f"frame before its fade-in at {start:.2f}s: hide it at 0 (D.init / D.hideAtStart)", tg))
    return sort_findings(fs)


# --------------------------------------------------------------------------------------------------- pure: scene code

# (code, regex, what, fix) — scene code only; the vendored kit and libraries are never scanned
CODE_RULES = [
    ("wall_clock", r"\bDate\.now\s*\(", "Date.now()", "use the timeline's time"),
    ("wall_clock", r"\bperformance\.now\s*\(", "performance.now()", "use the timeline's time"),
    ("wall_clock", r"\bnew\s+Date\b", "new Date", "use the timeline's time"),
    ("wall_clock", r"\bMath\.random\s*\(", "Math.random()", "use Desk.rng(seed)"),
    ("wall_clock", r"\bset(?:Timeout|Interval)\s*\(", "setTimeout/setInterval", "put it on the timeline (tl.call)"),
    ("wall_clock", r"\brequestAnimationFrame\s*\(", "requestAnimationFrame", "drive it from the timeline"),
    ("debug_output", r"\bconsole\.(?:log|debug|info|trace)\s*\(", "console output", "remove it (or Desk.trace)"),
    ("debug_output", r"\bdebugger\s*;?", "a debugger statement", "remove it"),
]
ALLOW = {"wall_clock": "dk-allow: clock", "debug_output": "dk-allow: debug"}


def _blank_comments(js: str) -> str:
    """JS with /* */ and // comments replaced by spaces, newlines kept (so line numbers hold). Strings are respected
    for the three quote kinds; a regex literal holding // is rare enough in scene code to ignore (pure)."""
    out, i, n = [], 0, len(js)
    while i < n:
        c = js[i]
        if c in "\"'`":
            j = i + 1
            while j < n and js[j] != c:
                j += 2 if js[j] == "\\" else 1
            out.append(js[i:j + 1]); i = j + 1
        elif js.startswith("/*", i):
            j = js.find("*/", i + 2); j = n if j < 0 else j + 2
            out.append(re.sub(r"[^\n]", " ", js[i:j])); i = j
        elif js.startswith("//", i):
            j = js.find("\n", i); j = n if j < 0 else j
            out.append(" " * (j - i)); i = j
        else:
            out.append(c); i += 1
    return "".join(out)


def code_lint(text: str, label: str, scene: str = "") -> list[dict]:
    """wall_clock and debug_output findings for one scene file (pure): only inside <script> blocks, comments ignored,
    one finding per line and code; `target` is "label:line"."""
    lines = text.split("\n")
    fs, seen = [], set()
    for m in re.finditer(r"<script\b[^>]*>(.*?)</script>", text, re.S | re.I):
        body = _blank_comments(m[1])
        base = text.count("\n", 0, m.start(1))
        for k, line in enumerate(body.split("\n")):
            ln = base + k + 1
            for code, rx, what, fix in CODE_RULES:
                if (code, ln) in seen or ALLOW[code] in lines[ln - 1] or not re.search(rx, line):
                    continue
                seen.add((code, ln))
                fs.append(finding(scene, code, 0.0, f"{label}:{ln} uses {what}: {fix} (a render must be a pure "
                                  f"function of the timeline time; mark a deliberate use with \"{ALLOW[code]}\")"
                                  if code == "wall_clock" else f"{label}:{ln} has {what}: {fix}", f"{label}:{ln}"))
    return sort_findings(fs)


# --------------------------------------------------------------------------------------------------- pure: geometry


def geometry_times(duration: float, fps: int = 30, step: float = THRESHOLDS["geometry_step"]) -> list[float]:
    """Sample times for the geometry rules: 0, step, 2·step … up to the last frame (pure)."""
    last = max(0.0, duration - 1 / fps)
    n = int(last / step + 1e-9)
    return [round(i * step, 3) for i in range(n + 1)]


def _held(times: list[str], hits: dict[str, object], hold: int) -> tuple[str, int, object] | None:
    """The first run of ≥ hold consecutive sampled times present in `hits` → (first time, run length, value at the
    first time), or None (pure)."""
    run: list[str] = []
    for t in [*times, None]:
        if t is not None and t in hits:
            run.append(t)
            continue
        if len(run) >= hold:
            return (run[0], len(run), hits[run[0]])
        run = []
    return None


def gap_runs(boxes: list[tuple[str, float, float]], equal: float, near: float) -> list[tuple[list[str], list[float]]]:
    """Runs of 3+ boxes along one axis, given as (name, start, end) sorted by start, whose gaps are almost but not
    exactly equal: max − min gap in (equal, near] (pure). Overlapping neighbours break a run.
    Idea seen in Graphite (MIT/Apache-2.0), its distribution snapper."""
    out, i = [], 0
    gaps = [boxes[k + 1][1] - boxes[k][2] for k in range(len(boxes) - 1)]
    while i < len(gaps):
        j = i
        while j + 1 < len(gaps) and gaps[j + 1] >= 0 and gaps[i] >= 0 and \
                max(gaps[i:j + 2]) - min(gaps[i:j + 2]) <= near:
            j += 1
        run = gaps[i:j + 1]
        if j > i and min(run) >= 0 and max(run) - min(run) > equal:
            out.append(([b[0] for b in boxes[i:j + 2]], [round(g, 3) for g in run]))
        i = j + 1
    return out


def _lines(items: list[tuple[str, list[float]]], axis: str, align: float) -> list[list[tuple[str, float, float]]]:
    """Group boxes into rows (axis "row": by centre y, ordered by left) or columns (by centre x, ordered by top)."""
    ci, si, li = (1, 0, 2) if axis == "row" else (0, 1, 3)
    keyed = sorted(((b[ci] + b[ci + 2] / 2, name, b) for name, b in items), key=lambda r: (r[0], r[1]))
    groups, cur = [], []
    for c, name, b in keyed:
        if cur and c - cur[-1][0] > align:
            groups.append(cur); cur = []
        cur.append((c, name, b))
    if cur:
        groups.append(cur)
    return [sorted(((name, b[si], b[si] + b[li]) for _, name, b in g), key=lambda r: (r[1], r[0])) for g in groups
            if len(g) >= 3]


def geometry_audit(geo: dict, scene: str = "", th: dict = THRESHOLDS, tweens: list[dict] | None = None) -> list[dict]:
    """Findings from the probe's geometry {"t.ttt": {target: record}} (pure): non_finite, stuck_at_zero, text_small,
    text_squash, near_equal_gaps. One finding per (code, target): the first time the condition held. With `tweens`, a
    zero-scale run followed by a tween of the same target that ends after it (a bar or a stamp waiting at 0 for its
    entrance) is not stuck."""
    times = sorted(geo, key=float)
    hold = th["geometry_hold"]
    per: dict[tuple[str, str], dict[str, object]] = {}
    gaps: dict[tuple[str, str, tuple], dict[str, object]] = {}
    fs = []
    for t in times:
        by_parent: dict[str, list[tuple[str, list[float]]]] = {}
        for tg, g in sorted(geo[t].items()):
            if not g.get("visible"):
                continue
            if g.get("degenerate") == "non-finite":
                per.setdefault(("non_finite", tg), {})[t] = g
                continue
            if g.get("degenerate") == "zero":
                if g.get("cause") == "self":
                    per.setdefault(("stuck_at_zero", tg), {})[t] = g
                continue
            if (g.get("opacity") or 0) > 0.01 and g.get("text_px") is not None:
                if g["text_px"] < th["text_min_px"]:
                    per.setdefault(("text_small", tg), {})[t] = g
                if g["s_min"] and g["s_max"] / g["s_min"] > th["squash_max"]:
                    per.setdefault(("text_squash", tg), {})[t] = g
            box = g.get("box") or []
            if len(box) == 4 and all(v is not None for v in box) and box[2] > 0 and box[3] > 0:
                by_parent.setdefault(g.get("parent") or ":scope", []).append((tg, box))
        for parent, items in sorted(by_parent.items()):
            for axis in ("row", "column"):
                for line in _lines(items, axis, th["align_px"]):
                    for names, gs in gap_runs(line, th["gap_equal_px"], th["gap_near_px"]):
                        gaps.setdefault((parent, axis, tuple(names)), {})[t] = gs
    for (code, tg), hits in sorted(per.items()):
        need = 1 if code == "non_finite" else hold
        h = _held(times, hits, need)
        if not h:
            continue
        t0, n, g = h
        last = float(times[times.index(t0) + n - 1])
        if code == "stuck_at_zero" and tweens is not None and any(
                tg in (w.get("targets") or [w["target"]]) and w["end"] > last for w in tweens):
            continue  # it is animated after this point: waiting for its entrance, not stuck
        span = f"{n} samples from {float(t0):.2f}s"
        if code == "non_finite":
            d = f"{tg} has a non-finite transform (matrix {g['m']}) at {float(t0):.2f}s: a NaN/∞ reached a transform"
        elif code == "stuck_at_zero":
            d = (f"{tg} is visible with a zero-scale (singular) transform for {span}: hide it (autoAlpha 0) when it "
                 "is scaled away, or bring it back")
        elif code == "text_small":
            d = (f"{tg} text renders at {g['text_px']:g} px (font {g['font_px']:g} px × stretch {g['s_min']:g}) for "
                 f"{span}; floor {th['text_min_px']:g} px: zoom less or set it larger")
        else:
            d = (f"{tg} text is squashed {g['s_max'] / g['s_min']:.2f}:1 (stretch {g['s_max']:g} × {g['s_min']:g}) "
                 f"for {span}; max {th['squash_max']:g}: scale both axes together")
        fs.append(finding(scene, code, float(t0), d, tg))
    for (parent, axis, names), hits in sorted(gaps.items()):
        h = _held(times, hits, hold)
        if not h:
            continue
        t0, n, gs = h
        fs.append(finding(scene, "near_equal_gaps", float(t0),
                          f"{len(names)} boxes in a {axis} under {parent} have gaps {', '.join(f'{g:g}' for g in gs)} px "
                          f"(differ by {max(gs) - min(gs):.2f} px: more than {th['gap_equal_px']:g}, at most "
                          f"{th['gap_near_px']:g}) for {n} samples: make them equal or clearly different "
                          f"[{', '.join(names)}]", parent))
    return sort_findings(fs)


# --------------------------------------------------------------------------------------------------- pure: words


def words_from_spoken(spoken: dict, vo: float) -> list[dict]:
    """[{w, t}] in scene-local seconds from a composition's SPOKEN map ({text, at: {char offset: clip seconds}})."""
    text, at = spoken.get("text", ""), spoken.get("at", {})
    return [{"w": m[0], "t": round(vo + at[str(m.start())], 3)} for m in re.finditer(r"\S+", text) if str(m.start()) in at]


def phrase_time(phrase: str, spoken: dict, vo: float) -> float | None:
    """The time SAY(phrase) returns in the scene (same search: case-insensitive, latest word start at or before it)."""
    i = spoken.get("text", "").lower().find(phrase.lower())
    if i < 0 or not spoken.get("at"):
        return None
    keys = sorted(int(k) for k in spoken["at"])
    k = keys[0]
    for x in keys:
        if x <= i:
            k = x
    return round(vo + spoken["at"][str(k)], 3)


def clean_phrase(p: str) -> str:
    return p.strip().strip("…").strip(".").strip().rstrip(",;:").strip()


def script_emphasis(md: str) -> dict[str, list[str]]:
    """{"vo/s01.wav": [phrases]} from SCRIPT.md: curly quotes on each line's **Delivery:** entry."""
    out: dict[str, list[str]] = {}
    for block in re.split(r"(?=^## )", md, flags=re.M):
        f = re.search(r"^\*\*File:\*\*\s*(\S+)", block, re.M)
        d = re.search(r"^\*\*Delivery:\*\*(.*)$", block, re.M)
        if f and d:
            ps = [clean_phrase(p) for p in re.findall(r"“([^”]+)”", d[1])]
            if ps:
                out[f[1]] = [p for p in ps if p]
    return out


def storyboard_emphasis(md: str) -> dict[str, list[tuple[float, str]]]:
    """{scene id: [(beat t, phrase)]} from STORYBOARD.md: quoted phrases in each frame table's second cell."""
    out: dict[str, list[tuple[float, str]]] = {}
    for block in re.split(r"(?=^## Frame )", md, flags=re.M):
        m = re.search(r"src: compositions/([\w-]+)\.html", block)
        if not m:
            continue
        for row in re.finditer(r"^\|\s*([\d.]+)\s*\|([^|]*)\|", block, re.M):
            for p in re.findall(r"\"([^\"]+)\"", row[2]):
                if clean_phrase(p):
                    out.setdefault(m[1], []).append((float(row[1]), clean_phrase(p)))
    return out


def scene_emphasis(sid: str, vo_file: str, spoken: dict, vo: float, script: dict, board: dict) -> tuple[list, list]:
    """(emphasis [{phrase, t, source}], notices) for one scene (pure). Storyboard quotes that are not in the voice
    line are on-screen labels, not emphasis, and are dropped silently; a SCRIPT delivery quote not found is a notice."""
    ems, notes, seen = [], [], set()
    for p in script.get(vo_file, []):
        t = phrase_time(p, spoken, vo)
        if t is None:
            notes.append(f"SCRIPT delivery phrase \"{p}\" is not in the voice line; skipped")
        elif p.lower() not in seen:
            seen.add(p.lower())
            ems.append({"phrase": p, "t": t, "source": "SCRIPT.md delivery"})
    for _, p in board.get(sid, []):
        t = phrase_time(p, spoken, vo)
        if t is not None and p.lower() not in seen:
            seen.add(p.lower())
            ems.append({"phrase": p, "t": t, "source": "STORYBOARD.md"})
    return sorted(ems, key=lambda e: (e["t"], e["phrase"])), notes


def summarise(scenes: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for s in scenes:
        for f in s["findings"]:
            counts[f["code"]] = counts.get(f["code"], 0) + 1
    errors = sum(1 for s in scenes for f in s["findings"] if f["severity"] == "error")
    return {"counts": dict(sorted(counts.items())), "errors": errors,
            "warnings": sum(counts.values()) - errors, "scenes": len(scenes)}


# --------------------------------------------------------------------------------------------------- I/O


def run(proj: Path, genre: str = "explainer", dead_beat: float | None = None, only: list[str] | None = None,
        fps: int = 30, geometry: bool = False, settle: str = "sync") -> dict:
    import probe
    from assemble import parse_fragment
    proj = Path(proj).resolve()
    ids = probe.scene_ids(proj)
    for sid in only or []:
        probe.check_scene(proj, sid)
    tl = {s["id"]: s for s in json.loads((proj / "timeline.json").read_text())["scenes"]}
    script = script_emphasis((proj / "SCRIPT.md").read_text()) if (proj / "SCRIPT.md").exists() else {}
    board = storyboard_emphasis((proj / "STORYBOARD.md").read_text()) if (proj / "STORYBOARD.md").exists() else {}
    limit = DEAD_BEAT[genre] if dead_beat is None else dead_beat
    scenes, notices = [], []
    if not (proj / "SCRIPT.md").exists():
        notices.append("no SCRIPT.md: no delivery emphasis")
    with probe.Session(proj, settle) as ses:
        for sid in ids:
            if only and sid not in only:
                continue
            if not (proj / "compositions" / f"{sid}.html").exists():
                notices.append(f"{sid}: not built; skipped")
                continue
            sc = ses.scene(sid)
            meta = sc.meta
            frag = proj / "scenes" / f"{sid}.html"
            ov = parse_fragment(frag.read_text())["overlay"] if frag.exists() else meta["overlay"]
            words = words_from_spoken(meta["spoken"], meta["vo"])
            notes = []
            if meta["spoken"].get("text"):
                ems, notes = scene_emphasis(sid, tl[sid].get("vo", ""), meta["spoken"], meta["vo"], script, board)
            else:
                ems = None
                notes.append("no voice line: idle_emphasis skipped")
            reqs = flash_requests(sc.tweens, fps)
            before = {}
            if reqs:
                targets = sorted({tg for _, tg in reqs})
                known = set(sc.tracked)
                missing = [tg for tg in targets if tg not in known]
                if missing:
                    notes.append(f"flash_before_entry: {len(missing)} target(s) not trackable; skipped")
                before = sc.states(sorted({t for t, _ in reqs}), [tg for tg in targets if tg in known])
            fs = audit(sc.tweens, meta["duration"], words, ems, fps, scene=sid, dead_beat=limit, before=before)
            if frag.exists():
                fs = sort_findings(fs + code_lint(frag.read_text(), f"scenes/{sid}.html", sid))
            if geometry:
                fs = sort_findings(fs + geometry_audit(sc.geometry(geometry_times(meta["duration"], fps)), sid,
                                                      tweens=sc.tweens))
            scenes.append({"id": sid, "start": round(tl[sid]["start"] - ov, 3), "duration": meta["duration"],
                           "overlay": ov,
                           "tweens": [{k: w[k] for k in ("start", "end", "target", "targets", "props", "ease")}
                                      for w in sc.tweens],
                           "words": words, "emphasis": ems or [], "findings": fs, "notices": notes})
    return {"schema_version": SCHEMA_VERSION, "project": proj.name, "fps": fps, "genre": genre,
            "thresholds": {**{k: v for k, v in THRESHOLDS.items() if k != "dead_beat"}, "dead_beat": limit},
            "geometry": geometry,
            "words_source": WORDS_SOURCE, "notices": notices, "scenes": scenes, "summary": summarise(scenes)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--genre", choices=sorted(DEAD_BEAT), default="explainer", help="sets the dead-beat limit")
    ap.add_argument("--dead-beat", type=float, default=None, help="override the genre's dead-beat limit (seconds)")
    ap.add_argument("--scene", action="append", default=[], help="audit only this scene (repeatable)")
    ap.add_argument("--fps", type=int, default=30, choices=[24, 25, 30, 50, 60])
    ap.add_argument("--geometry", action="store_true", help="also run the geometry rules (text size and squash, "
                    "singular transforms, near-equal gaps): one more probe pass per scene")
    ap.add_argument("--settle", choices=["sync", "frame"], default="sync", help="how the probe confirms each seek")
    a = ap.parse_args()
    proj = Path(a.project).resolve()
    r = run(proj, a.genre, a.dead_beat, a.scene, a.fps, a.geometry, a.settle)
    out = proj / "review" / "timeline-audit.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(r, indent=1, ensure_ascii=False))
    for s in r["scenes"]:
        c: dict[str, int] = {}
        for f in s["findings"]:
            c[f["code"]] = c.get(f["code"], 0) + 1
        print(f"{s['id']:20} {len(s['tweens']):4} tweens  " + (", ".join(f"{k} {v}" for k, v in sorted(c.items())) or "clean"))
    for n in r["notices"]:
        print(f"notice: {n}")
    sm = r["summary"]
    print(f"{r['project']}: {sm['scenes']} scenes · {sm['errors']} errors · {sm['warnings']} warnings "
          f"({', '.join(f'{k} {v}' for k, v in sm['counts'].items()) or 'none'}) → {out}")
    sys.exit(1 if sm["errors"] else 0)


if __name__ == "__main__":
    main()
