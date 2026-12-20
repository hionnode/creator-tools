"""seams — measure every scene boundary of a render and compare it with the storyboard's `transition_in` (backlog #6).

    python3 $ENGINE/seams.py <project> [--video final.mp4] [--json] [--out DIR]

Each scene start in timeline.json after the first (`start_frame`, or `start` seconds rounded up onto the render's frame
grid for older timelines) is a cut at frame b. The render is decoded once to a 320×180 grey copy for b-PRE … b+POST
(ffmpeg select), and each step k (frame b+k-1 → b+k) is measured:
  cells     mean |Δluma| in an 8×3 grid (top/middle/bottom bands × 8 columns; the burned-in caption box is masked)
  changed   share of pixels that change by ≥ 8 (qc.py's still_max)
plus, at the cut, the step of the 8×8-block-blurred picture (coarse0: a reframe of the same page moves detail but hardly
the blurred picture) and each frame's flatness near the cut (share of pixels within ±8 of its median; 1.0 = empty).

Transitions in our compositions are split across the cut (the outgoing scene wipes or pushes in, the incoming one
fades in or pulls back), so each side is judged on its own: the outgoing half (the 10 steps before the cut) and the
incoming half (the first burst of change after it) get a shape: still · dissolve · wipe · motion. `classify` turns the
cut step, the motion through the cut and the two halves into one of CLASSES (see MEANING). The declared words map to a
class through VOCAB, and `promise_kept` asks whether the render shows what they promise. Findings (all warnings):
  seam_mismatch  the declared transition is not seen (e.g. a band wipe cut off half-way, a crossfade between identical
                 pages, a "paper wipe" that renders as a fade)
  seam_jump      declared carry/match/continuous/none, but the carried page is reframed at the cut (detail steps, the
                 blurred picture does not) or the cut step far exceeds the motion around it
  seam_blank     an empty (near-paper or near-black) frame within ±2 frames of the cut that the words do not promise
  unmapped       declared words VOCAB does not know (never a mismatch)
THRESHOLDS come from a calibration on 19 finished videos.

Writes <out>/seams.json (schema_version 1, sorted keys) and seams.md with --out; `qc.py` runs it as its seams section.
Stdlib + ffmpeg. Everything but probe_fps/grab/measure/run is pure and unit-tested on synthetic frames and profiles
(tests/test_seams.py).
"""
from __future__ import annotations

import argparse
import json
import math
import operator
import re
import subprocess
import sys
from pathlib import Path

SCHEMA_VERSION = 1
W, H = 320, 180            # the grey copy (as qc.py's motion measure)
COLS, ROWS = 8, 3          # cells: ROWS bands (top/middle/bottom) × COLS columns
PRE, POST = 15, 40         # frames measured before / after the first frame of the new scene (a typical crossfade
                           # starts up to ~0.5 s into the new scene and runs ~0.6 s; a band wipe ends ~5 frames early)
BLANK_SPAN = 2             # frames either side of the cut checked for emptiness
# The caption box burned in by finish.py (bottom centre, MarginL/R 300 of 1920, two 46-px lines over MarginV 64).
CAPTION_BOX = (0.15, 0.78, 0.85, 1.0)  # x0, y0, x1, y1 as fractions of the frame

CLASSES = ("cut", "dissolve", "wipe", "push", "carry", "none")
MEANING = {
    "cut": "one sharp step at the cut, the neighbouring frames quiet, most pixels change",
    "dissolve": "a soft change spread over several frames on one side of the cut, every pixel moving one way",
    "wipe": "on one side of the cut a large change sweeps across the frame: columns (or bands) change in order",
    "push": "motion: the camera zooms, pushes or slides through the cut, or one half moves a lot without fading",
    "carry": "a small step: most of the frame persists across the cut",
    "none": "no visible boundary",
}
HALF_SHAPES = ("still", "dissolve", "wipe", "motion")

# Declared words → class. Only the words before the first "(", ";", ":" or " — " are read (the rest is detail, e.g.
# "content cross-dissolve (sidebar and header hold)"). First match wins, so the specific phrases come first.
VOCAB = [
    (r"\bmatch cut\b", "cut"),
    (r"\bmatch\b|morph|\bcontinu|\bin place\b|shared element|\bfolds? into\b|\bholds?\b", "carry"),
    (r"^none\b|^no transition\b", "none"),
    (r"cross-?fade|cross-?dissolve|\bdissolves?\b|\bfade|\bdip\b|\bdims?\b", "dissolve"),
    (r"\bwipes?\b", "wipe"),
    (r"\bzoom|\bpush|\bslides?\b|\bpull back|\bwhip|fast-forward", "push"),
    (r"^(hard )?cut\b|\bcut from\b|\bcut to\b", "cut"),
]
# Words that promise an empty ground at the cut (a fade from paper, a dip), so an empty frame there is expected.
# "crossfade"/"cross-dissolve" go straight from A to B and do not.
BLANK_OK = r"paper|black|\bdip\b|through|(?<!cross)(?<!cross-)\bfade"
UNDECLARED = ("", "—", "-", "?", "TODO")

THRESHOLDS = {  # calibrated on 19 finished videos; re-check them if you change the kit's transitions
    "noise": 0.3,           # mean |Δ| of a quiet step (encoder noise reads 0.0–0.1 on our renders)
    "through": 2.5,         # motion through the cut: the busiest step just before (k −3…−1) AND just after (+2…+4)
    "cut_min": 4.0,         # a cut step is at least this (mean |Δ|) ...
    "cut_ratio": 2.5,       # ... and this many times its busiest neighbour (k −3…+3 but 0)
    "carry_changed": 0.15,  # at most this share of pixels changes at the cut for the frame to persist
    "head": 10,             # frames of each half that are judged (the 1/3 s nearest the cut)
    "still_path": 1.0,      # a half whose summed step energy is below this is still
    "burst_min": 0.15,      # the incoming burst: steps ≥ this (a slow fade starts at 0.1–0.3) ...
    "burst_gap": 3,         # ... with gaps of at most this many frames, from the cut on ...
    "burst_max": 30,        # ... at most this many frames long
    "wipe_order": 0.8,      # a wipe orders its columns (or bands) in time at least this well (|Pearson r|) ...
    "wipe_span": 2.0,       # ... over at least this many frames ...
    "wipe_net": 8.0,        # ... and changes the picture a lot (mean |Δ| pixel by pixel, first → last frame)
    "straight": 0.6,        # net / path: a dissolve or a wipe moves every cell one way; motion wanders
    "dissolve_path": 1.5,   # a dissolve changes something (straight, not ordered: every cell fades together)
    "push_path": 10.0,      # a moving half (not straight) with this much energy is a push even without through-motion
    "push_peak": 8.0,       # a declared push is also kept by a half with a step this big (a fast zoom reads as straight)
    "jump_min": 0.5,        # a cut step at least this (a clean handoff reads 0.0–0.2), and at least this above the
                            # steps around it (inside motion a reframe is not seen) ...
    "reframe_ratio": 0.75,  # ... whose blurred (8×8 block) step is below this share of it is a reframe of the same page
    "jump_excess": 4.0,     # declared carry: the cut step exceeds its busiest neighbour by this much → the carry jumped
    "flat": 0.995,          # a frame this flat (share of pixels within ±8 of its median) is empty
}


class SeamError(Exception):
    """Bad input, with a fix."""


# ---------------------------------------------------------------------------------------------------- pure: inputs

def boundaries(timeline: dict, fps: float | None = None) -> list[dict]:
    """The first frame of every scene after the first. New timelines carry `start_frame` + `fps`; older ones
    only `start` in seconds, where the renderer shows the scene from the first frame at or after `start`."""
    scenes = timeline.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise SeamError("timeline.json has no scenes; run `python3 $ENGINE/timeline.py <project>` first")
    fps = float(timeline.get("fps") or fps or 0)
    if fps <= 0:
        raise SeamError("no frame rate: timeline.json has no `fps` and none was given (pass the render's fps)")
    out = []
    for i, s in enumerate(scenes):
        if "start_frame" in s:
            f = int(s["start_frame"])
        elif "start" in s:
            f = math.ceil(float(s["start"]) * fps - 1e-6)
        else:
            raise SeamError(f"timeline.json scene {i} ({s.get('id', '?')}) has neither start_frame nor start")
        if i:
            out.append({"index": i, "scene": s.get("id", f"scene-{i}"), "frame": f, "t": round(f / fps, 3)})
    return out


def parse_storyboard(text: str) -> list[dict]:
    """Every frame block with a `- transition_in:` line: {title, src (scene id or None), transition}."""
    heads = [m.start() for m in re.finditer(r"^#{2,3} ", text, re.M)] + [len(text)]
    out = []
    for s, e in zip(heads, heads[1:]):
        block = text[s:e]
        m = re.search(r"^- transition_in:\s*(.*)$", block, re.M)
        if not m:
            continue
        src = re.search(r"src:\s*compositions/([\w.-]+?)\.html", block)
        out.append({"title": block.splitlines()[0].lstrip("# ").strip(), "src": src[1] if src else None,
                    "transition": m[1].strip()})
    return out


def declared_for(scenes: list[str], frames: list[dict]) -> tuple[dict, list[str]]:
    """Scene id → declared words. By `src: compositions/<id>.html` when every frame has one, else by order."""
    warn = []
    if frames and all(f["src"] for f in frames):
        by = {f["src"]: f["transition"] for f in frames}
        miss = [s for s in scenes if s not in by]
        if miss:
            warn.append(f"no storyboard frame for {', '.join(miss)} (add `- src: compositions/<id>.html`)")
        return by, warn
    if len(frames) != len(scenes):
        warn.append(f"storyboard has {len(frames)} frames with transition_in but the timeline has {len(scenes)} scenes; "
                    "matched by order, which may be wrong (add `- src: compositions/<id>.html` to each frame)")
    return {s: f["transition"] for s, f in zip(scenes, frames)}, warn


def declared_class(words: str | None) -> dict:
    """Map a storyboard's transition words to a class: {class, blank_ok, rule}. class is "undeclared" or "unmapped"
    when the words say nothing or nothing VOCAB knows."""
    w = (words or "").strip()
    if w in UNDECLARED:
        return {"class": "undeclared", "blank_ok": False, "match": False, "rule": None}
    head = re.split(r"\s*[(;:]|\s+[—–]\s+|\s+--\s+", w.lower(), maxsplit=1)[0].strip()
    blank_ok, match = bool(re.search(BLANK_OK, head)), bool(re.search(r"\bmatch\b", head))
    for rule, cls in VOCAB:
        if re.search(rule, head):
            return {"class": cls, "blank_ok": blank_ok, "match": match, "rule": rule}
    return {"class": "unmapped", "blank_ok": blank_ok, "match": match, "rule": None}


# ---------------------------------------------------------------------------------------------------- pure: pixels

def _cell_layout(w: int = W, h: int = H) -> list[list[tuple[int, int, int]]]:
    """Per row y: [(x0, x1, cell)] runs, with the caption box left out."""
    x0, y0, x1, y1 = (round(CAPTION_BOX[0] * w), round(CAPTION_BOX[1] * h), round(CAPTION_BOX[2] * w), round(CAPTION_BOX[3] * h))
    cw, rh = w / COLS, h / ROWS
    rows = []
    for y in range(h):
        r = min(ROWS - 1, int(y / rh))
        runs = []
        for c in range(COLS):
            a, b = round(c * cw), round((c + 1) * cw)
            if y0 <= y < y1:
                for p, q in ((a, min(b, x0)), (max(a, x1), b)):
                    if q > p:
                        runs.append((p, q, r * COLS + c))
            else:
                runs.append((a, b, r * COLS + c))
        rows.append(runs)
    return rows


_LAYOUT: dict = {}


_STILL = bytes(1 if v >= 8 else 0 for v in range(256))  # translate table: 1 where |Δ| ≥ qc.py's still_max


def cell_diff(a: bytes, b: bytes, w: int = W, h: int = H) -> tuple[list[float], float]:
    """Mean |Δ| per cell (row-major, ROWS×COLS) and the share of pixels changing by ≥ 8, caption box masked."""
    if len(a) != w * h or len(b) != w * h:
        raise SeamError(f"frame size {len(a)}/{len(b)} bytes, expected {w}×{h}")
    lay = _LAYOUT.setdefault((w, h), _cell_layout(w, h))
    d = bytes(map(abs, map(operator.sub, a, b)))
    sums, counts, changed, n = [0] * (ROWS * COLS), [0] * (ROWS * COLS), 0, 0
    for y, runs in enumerate(lay):
        o = y * w
        for x0, x1, c in runs:
            seg = d[o + x0:o + x1]
            sums[c] += sum(seg)
            counts[c] += len(seg)
            changed += sum(seg.translate(_STILL))
            n += len(seg)
    return [round(s / k, 3) if k else 0.0 for s, k in zip(sums, counts)], round(changed / n, 4)


def frame_stats(a: bytes, tol: int = 8) -> dict:
    """Mean luma and flatness (share of pixels within ±tol of the median): 1.0 is an empty frame."""
    hist = [0] * 256
    for v in a:
        hist[v] += 1
    half, acc, med = len(a) / 2, 0, 0
    for v, n in enumerate(hist):
        acc += n
        if acc >= half:
            med = v
            break
    near = sum(hist[max(0, med - tol):min(255, med + tol) + 1])
    return {"mean": round(sum(v * n for v, n in enumerate(hist)) / len(a), 1), "median": med, "flat": round(near / len(a), 4)}


def block_means(a: bytes, w: int = W, h: int = H, n: int = 8) -> list[float]:
    """Mean luma of n×n blocks above the caption box: the picture with its detail blurred away."""
    y1 = int(CAPTION_BOX[1] * h) // n * n
    return [sum(sum(a[(by + y) * w + bx:(by + y) * w + bx + n]) for y in range(n)) / (n * n)
            for by in range(0, y1, n) for bx in range(0, w - n + 1, n)]


def coarse_step(a: bytes, b: bytes, w: int = W, h: int = H) -> float:
    """Mean |Δ| of the 8×8 block means. A reframe (the same page a few px off or 2 % zoomed) moves detail but hardly
    changes the blurred picture; new content changes both."""
    A, B = block_means(a, w, h), block_means(b, w, h)
    return round(sum(abs(x - y) for x, y in zip(A, B)) / len(A), 3) if A else 0.0


def profile(frames: dict[int, bytes], b: int, pre: int = PRE, post: int = POST, w: int = W, h: int = H) -> dict:
    """The measured profile around the cut at frame b from grey frames {index: bytes}. Needs b-1 and b; the window is
    b-pre … b+post, clipped where the film starts or ends (or frames are missing)."""
    if b - 1 not in frames or b not in frames:
        raise SeamError(f"frames {b - 1} and {b} are needed for the cut at {b} (the render is shorter than the timeline?)")
    lo = b - 1
    while lo - 1 in frames and lo - 1 >= b - pre:
        lo -= 1
    hi = b
    while hi + 1 in frames and hi + 1 <= b + post:
        hi += 1
    steps = []
    for k in range(lo - b + 1, hi - b + 1):
        cells, ch = cell_diff(frames[b + k - 1], frames[b + k], w, h)
        steps.append({"k": k, "cells": cells, "changed": ch})
    # pixel-level net change per cell: each outgoing frame against the last outgoing frame (b-1), each incoming frame
    # against the first incoming frame (b); a half's net is then the last entry, a burst's net the entry at its end
    net = {str(k): cell_diff(frames[b + k], frames[b - 1] if k < 0 else frames[b], w, h)[0]
           for k in range(lo - b, hi - b + 1) if k not in (-1, 0)}
    return {"b": b, "steps": steps, "net": net, "coarse0": coarse_step(frames[b - 1], frames[b], w, h),
            "frames": {str(k): frame_stats(frames[b + k]) for k in range(-BLANK_SPAN, BLANK_SPAN + 1) if lo <= b + k <= hi}}


def windows(cuts: list[int], pre: int = PRE, post: int = POST) -> list[tuple[int, int, int]]:
    """(cut, pre, post) per cut, clipped so a window never reaches into the neighbouring cut (a scene shorter than
    POST frames would otherwise put the next cut inside this one's incoming half). The first scene starts at frame 0."""
    cuts = sorted(cuts)
    out = []
    for i, b in enumerate(cuts):
        prev = cuts[i - 1] if i else 0
        nxt = cuts[i + 1] if i + 1 < len(cuts) else None
        out.append((b, max(1, min(pre, b - prev)), post if nxt is None else max(1, min(post, nxt - b - 1))))
    return out


def _mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def _pearson(xs, ys) -> float:
    if len(xs) < 3:
        return 0.0
    mx, my = _mean(xs), _mean(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy) if sx and sy else 0.0


def half_shape(p: dict, ks: list[int], th: dict = THRESHOLDS) -> dict:
    """Shape of the steps ks (one side of the cut): still · dissolve · wipe · motion, with the numbers.
    path = summed step energy; net = mean |Δ| (pixel by pixel, per cell) between the frames at the two ends;
    order = how well the columns (or the bands) change one after another (energy-weighted time, Pearson r)."""
    by = {s["k"]: s for s in p["steps"]}
    ks = [k for k in ks if k in by]
    E = {k: _mean(by[k]["cells"]) for k in ks}
    path, peak = sum(E.values()), max(E.values(), default=0.0)
    out = {"from": ks[0] if ks else None, "to": ks[-1] if ks else None, "path": round(path, 2), "peak": round(peak, 2),
           "net": 0.0, "straight": 0.0, "col_order": 0.0, "col_span": 0.0, "row_order": 0.0, "row_span": 0.0}
    if not ks or path < th["still_path"] or peak < th["noise"]:
        return {**out, "shape": "still"}
    # net: first → last frame of the steps, measured pixel by pixel against the frame next to the cut
    end = str(ks[0] - 1) if ks[-1] < 0 else str(ks[-1])
    net = _mean(p["net"].get(end, [0.0]))

    def order(groups):
        ts, idx = [], []
        for i, cells in enumerate(groups):
            en = {k: _mean([by[k]["cells"][c] for c in cells]) for k in ks}
            tot = sum(en.values())
            if tot >= th["still_path"] / 2:
                ts.append(sum(k * v for k, v in en.items()) / tot)
                idx.append(i)
        return round(_pearson(idx, ts), 3), round(max(ts) - min(ts), 2) if ts else 0.0
    cr, cs = order([[r * COLS + c for r in range(ROWS)] for c in range(COLS)])
    rr, rs = order([[r * COLS + c for c in range(COLS)] for r in range(ROWS)])
    out.update(net=round(net, 2), straight=round(net / path, 3), col_order=cr, col_span=cs, row_order=rr, row_span=rs)
    ordered = (abs(cr) >= th["wipe_order"] and cs >= th["wipe_span"]) or (abs(rr) >= th["wipe_order"] and rs >= th["wipe_span"])
    if ordered and net >= th["wipe_net"] and out["straight"] >= th["straight"]:
        shape = "wipe"
    elif out["straight"] >= th["straight"] and path >= th["dissolve_path"]:
        shape = "dissolve"
    else:
        shape = "motion"
    return {**out, "shape": shape}


def burst(p: dict, th: dict = THRESHOLDS) -> list[int]:
    """The incoming scene's first burst of change: steps ≥ burst_min from k=1 on, gaps ≤ burst_gap, at most burst_max long.
    (A crossfade in the new scene starts late, so the fixed window would mix it with the scene's own animation.)"""
    E = {s["k"]: _mean(s["cells"]) for s in p["steps"] if s["k"] >= 1}
    start = next((k for k in sorted(E) if E[k] >= th["burst_min"]), None)
    if start is None:
        return []
    ks, gap = [], 0
    for k in range(start, start + th["burst_max"]):
        if k not in E:
            break
        if E[k] >= th["burst_min"]:
            ks, gap = list(range(start, k + 1)), 0
        else:
            gap += 1
            if gap > th["burst_gap"]:
                break
    return ks


def features(p: dict, th: dict = THRESHOLDS) -> dict:
    """The numbers that decide the class, all from the profile. E[k] = mean of the cells at step k (frame b+k-1 → b+k)."""
    E = {s["k"]: _mean(s["cells"]) for s in p["steps"]}
    ch = {s["k"]: s["changed"] for s in p["steps"]}
    before = max((E.get(k, 0.0) for k in (-3, -2, -1)), default=0.0)
    after = max((E.get(k, 0.0) for k in (2, 3, 4)), default=0.0)
    step0 = E.get(0, 0.0)
    nb = max((E.get(k, 0.0) for k in (-3, -2, -1, 1, 2, 3)), default=0.0)
    ks = sorted(E)
    # each half is judged on the `head` frames nearest the cut (the incoming one from its first burst): later frames
    # belong to the scene's own animation (a camera move 0.25 s into the scene would hide a crossfade)
    out_half = half_shape(p, [k for k in ks if k <= -1][-th["head"]:], th)
    in_half = half_shape(p, burst(p, th)[:th["head"]], th)
    coarse = p.get("coarse0", step0)
    reframed = step0 >= th["jump_min"] and coarse < th["reframe_ratio"] * step0
    return {
        "step0": round(step0, 3), "changed0": ch.get(0, 0.0), "neighbour": round(nb, 3),
        "coarse0": coarse, "reframed": reframed,
        "excess": round(step0 - nb, 3), "through": round(min(before, after), 3),
        "out": out_half, "in": in_half,
        "flat_at_cut": max((v["flat"] for v in p["frames"].values()), default=0.0),
    }


def classify(f: dict, th: dict = THRESHOLDS) -> tuple[str, str]:
    """(class, why) from features. Pure, and an ordered table: push → cut → wipe → dissolve → push → none → carry."""
    o, i = f["out"], f["in"]
    if f["through"] >= th["through"]:
        return "push", f"motion through the cut ({f['through']} on both sides)"
    if f["step0"] >= th["cut_min"] and f["step0"] >= th["cut_ratio"] * f["neighbour"] and f["changed0"] > th["carry_changed"] \
            and not f["reframed"]:
        return "cut", f"one step of {f['step0']} (≥ {th['cut_ratio']}× its neighbours, {f['changed0']:.0%} of pixels)"
    for side, h in (("outgoing", o), ("incoming", i)):
        if h["shape"] == "wipe":
            return "wipe", f"the {side} half sweeps (order {h['col_order'] if abs(h['col_order']) >= abs(h['row_order']) else h['row_order']}, net {h['net']})"
    for side, h in (("incoming", i), ("outgoing", o)):
        if h["shape"] == "dissolve":
            return "dissolve", f"the {side} half changes softly ({h['to'] - h['from'] + 1} frames, peak {h['peak']}, net/path {h['straight']})"
    for side, h in (("outgoing", o), ("incoming", i)):
        if h["shape"] == "motion" and h["path"] >= th["push_path"]:
            return "push", f"the {side} half moves (path {h['path']}, net/path {h['straight']})"
    if f["step0"] < th["noise"] and o["shape"] == i["shape"] == "still":
        return "none", "nothing changes at the cut"
    return "carry", f"a step of {f['step0']} with {f['changed0']:.0%} of pixels changing; the frame persists"


def promise_kept(declared: str, measured: str, f: dict, th: dict = THRESHOLDS, match: bool = False) -> bool:
    """Does the render show what the storyboard promised? Transitions here are split across the cut (the outgoing
    scene wipes or pushes, the incoming one fades in), so the promise is checked on the half that should carry it."""
    halves = (f["out"]["shape"], f["in"]["shape"])
    if declared in ("carry", "none"):     # the frame persists across the cut; things may still move or fade in after
        return measured != "cut"
    if declared == "cut":                 # a cut, also a cut on motion; a match cut may keep so much of the frame (or
        return measured in ("cut", "push") or (match and measured != "none")  # hide in a fade) that it reads otherwise
    if declared == "dissolve":
        return "dissolve" in halves and f["through"] < th["through"]
    if declared == "wipe":
        return "wipe" in halves
    if declared == "push":
        return measured == "push" or any((h["shape"] == "motion" and h["path"] >= th["push_path"]) or
                                         (h["shape"] != "still" and h["peak"] >= th["push_peak"]) for h in (f["out"], f["in"]))
    return True


def findings(b: dict, decl: dict, measured: str, f: dict, th: dict = THRESHOLDS) -> list[dict]:
    """Rule findings for one boundary. b: {scene, frame, t}; decl: declared_class(...) + {"words"}."""
    out = []
    base = {"scene": b["scene"], "t": b["t"], "frame": b["frame"], "declared": decl.get("words"), "measured": measured}
    dc = decl["class"]
    if dc == "unmapped":
        out.append({**base, "rule": "unmapped", "detail": f"declared \"{decl.get('words')}\" matches no VOCAB rule; "
                    "use a known word first (cut, crossfade, fade, wipe, zoom, push, slide, match, continuous, none) "
                    "or add a rule to seams.VOCAB"})
    elif dc in CLASSES and not promise_kept(dc, measured, f, th, decl.get("match", False)):
        out.append({**base, "rule": "seam_mismatch", "detail": f"declared {dc}, measured {measured}: step {f['step0']} "
                    f"at the cut ({f['changed0']:.0%} of pixels), outgoing half {f['out']['shape']}, incoming half "
                    f"{f['in']['shape']}, through-motion {f['through']}"})
    if dc in ("carry", "none") and f["reframed"] and f["excess"] >= th["jump_min"] and f["through"] < th["through"]:
        out.append({**base, "rule": "seam_jump", "detail": f"declared {dc}, but the carried page is reframed at the cut: "
                    f"step {f['step0']} in detail, only {f['coarse0']} in the blurred picture (the same page, moved or "
                    "zoomed); end the outgoing camera exactly where the incoming one starts"})
    elif dc in ("carry", "none") and f["excess"] >= th["jump_excess"]:
        out.append({**base, "rule": "seam_jump", "detail": f"declared {dc}, but the cut step {f['step0']} exceeds the "
                    f"motion around it ({f['neighbour']}) by {f['excess']} (≥ {th['jump_excess']}; {f['changed0']:.0%} "
                    "of pixels change, no small shift explains it): the carried frame jumped"})
    if f["flat_at_cut"] >= th["flat"] and not decl.get("blank_ok"):
        out.append({**base, "rule": "seam_blank", "detail": f"an empty frame within ±{BLANK_SPAN} frames of the cut "
                    f"(flatness {f['flat_at_cut']}); the declared \"{decl.get('words') or '—'}\" does not pass through "
                    "paper (say \"fade through paper\" if it should)"})
    return out


def check(timeline: dict, storyboard_text: str | None, profiles: dict[int, dict], fps: float | None = None,
          th: dict = THRESHOLDS) -> dict:
    """The whole report from plain data. profiles: boundary frame → profile(...)."""
    bs = boundaries(timeline, fps)
    sb_frames = parse_storyboard(storyboard_text) if storyboard_text else []
    ids = [s.get("id", f"scene-{i}") for i, s in enumerate(timeline["scenes"])]
    if sb_frames:
        words, warn = declared_for(ids, sb_frames)
    else:
        words, warn = {}, ["no STORYBOARD.md frames with transition_in: measured classes only, no findings"]
    rows, found = [], []
    for b in bs:
        if b["frame"] not in profiles:
            warn.append(f"{b['scene']} at {b['t']} s: not measured (the render ends before frame {b['frame']})")
            continue
        f = features(profiles[b["frame"]], th)
        cls, why = classify(f, th)
        d = {**declared_class(words.get(b["scene"])), "words": words.get(b["scene"])}
        fs = findings(b, d, cls, f, th) if sb_frames else []
        found += fs
        rows.append({**b, "declared": d["words"], "declared_class": d["class"], "measured": cls, "why": why,
                     "kept": promise_kept(d["class"], cls, f, th, d["match"]) if d["class"] in CLASSES else None,
                     "features": f, "findings": [x["rule"] for x in fs]})
    # the handoff step: the cut step where nothing moves through the cut (a zoom's step is motion, not a handoff)
    steps = sorted(r["features"]["step0"] for r in rows if r["features"]["through"] < th["through"])
    counts: dict = {}
    for x in found:
        counts[x["rule"]] = counts.get(x["rule"], 0) + 1
    return {"schema_version": SCHEMA_VERSION, "thresholds": dict(th), "window": {"pre": PRE, "post": POST},
            "handoff_step_median": round(steps[len(steps) // 2], 3) if steps else None,
            "boundaries": rows, "findings": found, "counts": dict(sorted(counts.items())), "warnings": warn}


def to_markdown(r: dict, name: str = "") -> list[str]:
    kept = [b for b in r["boundaries"] if b["kept"] is not None]
    lines = [f"# Seams{' · ' + name if name else ''}", "",
             f"{sum(1 for b in kept if b['kept'])}/{len(kept)} boundaries show their declared transition. "
             f"Median handoff step (cuts with no motion through them): {r['handoff_step_median']} "
             "(a clean handoff reads 0.0–0.2).", "",
             "| t | scene | declared | → class | measured | shows it | findings |", "|---|---|---|---|---|---|---|"]
    for b in r["boundaries"]:
        ok = "—" if b["kept"] is None else "yes" if b["kept"] else "no"
        lines.append(f"| {b['t']:.2f} s | {b['scene']} | {b['declared'] or '—'} | {b['declared_class']} | {b['measured']} "
                     f"| {ok} | {', '.join(b['findings']) or '—'} |")
    if r["findings"]:
        lines += ["", "## Findings (warnings)", ""]
        lines += [f"- **{x['rule']}** {x['scene']} at {x['t']:.2f} s (frame {x['frame']}): {x['detail']}" for x in r["findings"]]
    if r["warnings"]:
        lines += ["", *[f"> {w}" for w in r["warnings"]]]
    lines += ["", "Classes: " + "; ".join(f"**{k}** {v}" for k, v in MEANING.items()) + "."]
    return lines + [""]


# ---------------------------------------------------------------------------------------------------- I/O (ffmpeg)

def probe_fps(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                          "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    if out.returncode or "/" not in out.stdout:
        raise SeamError(f"ffprobe could not read {video}: {out.stderr.strip()[-200:]} (is it a video? is ffmpeg installed?)")
    num, den = out.stdout.strip().split("/")
    return float(num) / float(den)


def ranges(frames: list[int]) -> list[tuple[int, int]]:
    """Sorted frame indices as inclusive (first, last) runs."""
    out: list[list[int]] = []
    for n in sorted(set(frames)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return [(a, b) for a, b in out]


def grab(video: Path, wanted: list[int], w: int = W, h: int = H) -> dict[int, bytes]:
    """The listed frames (by index) as w×h grey bytes, in one decode pass (ffmpeg select over the runs)."""
    runs = ranges([n for n in wanted if n >= 0])
    if not runs:
        return {}
    sel = "+".join(f"between(n\\,{a}\\,{b})" for a, b in runs)
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"select='{sel}',scale={w}:{h}:flags=area,format=gray",
                        "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True)
    if p.returncode:
        raise SeamError(f"ffmpeg failed on {video}: {p.stderr.decode(errors='replace').strip()[-300:]} "
                        "(is ffmpeg ≥ 5.1 installed? is the file a video?)")
    n = w * h
    order = [f for a, b in runs for f in range(a, b + 1)]
    return dict(zip(order, (p.stdout[j * n:(j + 1) * n] for j in range(len(p.stdout) // n))))  # past the end: absent


def measure(video: Path, timeline: dict, fps: float) -> dict[int, dict]:
    ws = windows([b["frame"] for b in boundaries(timeline, fps)])
    frames = grab(video, [f for b, pre, post in ws for f in range(b - pre, b + post + 1)])
    return {b: profile(frames, b, pre, post) for b, pre, post in ws if b in frames and b - 1 in frames}


def run(project: Path, video: Path | None = None) -> dict:
    """Measure and check one project; raises SeamError with a fix on bad input."""
    tl_path = project / "timeline.json"
    if not tl_path.exists():
        raise SeamError(f"{project.name}: no timeline.json (run `python3 $ENGINE/timeline.py {project}`)")
    if video is None:
        video = next((project / n for n in ("final.mp4", "preview.mp4") if (project / n).exists()), None)
    if video is None or not video.exists():
        raise SeamError(f"{project.name}: no render yet (final.mp4 / preview.mp4)")
    timeline = json.loads(tl_path.read_text())
    fps = probe_fps(video)
    if timeline.get("fps") and abs(float(timeline["fps"]) - fps) > 1e-3:
        raise SeamError(f"timeline.json says {timeline['fps']} fps but {video.name} is {fps:g} fps; re-render or rerun timeline.py")
    sb = project / "STORYBOARD.md"
    r = check(timeline, sb.read_text() if sb.exists() else None, measure(video, timeline, fps), fps)
    r["video"] = video.name
    r["fps"] = round(fps, 3)
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", help="a project folder with timeline.json and a render")
    ap.add_argument("--video", default="", help="video inside the project (default final.mp4, else preview.mp4)")
    ap.add_argument("--out", default="", help="write seams.json and seams.md into this folder")
    ap.add_argument("--json", action="store_true", help="print the JSON report instead of the table")
    a = ap.parse_args(argv)
    proj = Path(a.project).resolve()
    try:
        r = run(proj, proj / a.video if a.video else None)
    except SeamError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    md = to_markdown(r, proj.name)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "seams.json").write_text(json.dumps(r, indent=1, sort_keys=True))
        (out / "seams.md").write_text("\n".join(md))
    print(json.dumps(r, indent=1, sort_keys=True) if a.json else "\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
