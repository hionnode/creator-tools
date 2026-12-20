"""Framing: crop geometry per aspect, and the framing plan.

The plan is the contract between the review page and the renderer. Both draw
from the same keyframes, so the crop the user approves is the crop that gets
rendered. Keyframes are in SOURCE pixels and SOURCE seconds:

    plan/framing_plan.json
    {"version": 1, "source": {"w": 1920, "h": 1080},
     "candidates": {"c01": {"mode": "face", "aspect": "9x16", "coverage": 0.92,
                            "crop": {"w": 608, "h": 1080},
                            "keyframes": [{"t": 724.1, "x": 650, "y": 0}, ...]}}}

Face tracking needs mediapipe, which lives in scripts/plan_framing.py as a uv
script. If that fails for any reason the fallback is a centred crop — never
wrong, just sometimes badly composed — and the plan says so in `mode`.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Callable

from .workspace import SCRIPTS_DIR, Workspace, which

ASPECTS = {"9x16": (9, 16), "1x1": (1, 1), "4x5": (4, 5)}
OUTPUT_SIZE = {"9x16": (1080, 1920), "1x1": (1080, 1080), "4x5": (1080, 1350)}


def crop_geometry(src_w: int, src_h: int, aspect: str) -> tuple[int, int, int, int]:
    """Largest box of `aspect` inside the source, centred. Returns (w, h, x, y), all even."""
    aw, ah = ASPECTS.get(aspect, ASPECTS["9x16"])
    target = aw / ah
    if src_w / src_h > target:
        h = src_h // 2 * 2
        w = int(round(h * target)) // 2 * 2
    else:
        w = src_w // 2 * 2
        h = int(round(w / target)) // 2 * 2
    return w, h, (src_w - w) // 2, (src_h - h) // 2


def centre_entry(src_w: int, src_h: int, aspect: str, t: float) -> dict:
    w, h, x, y = crop_geometry(src_w, src_h, aspect)
    return {"mode": "centre", "aspect": aspect, "coverage": 0.0,
            "crop": {"w": w, "h": h}, "keyframes": [{"t": round(t, 3), "x": x, "y": y}]}


def load_plan(ws: Workspace) -> dict:
    return ws.read_json(ws.framing_plan, {"version": 1, "source": None, "candidates": {}})


def source_size(ws: Workspace) -> tuple[int, int]:
    p = ws.stage("download").get("probe") or {}
    return int(p.get("width") or 1920), int(p.get("height") or 1080)


def plan_framing(ws: Workspace, ids: list[str] | None = None, mode: str = "auto",
                 progress: Callable[[str, str], None] | None = None) -> dict:
    """Ensure every (requested) candidate has a framing entry. Tries the face tracker, then centres."""
    say = progress or (lambda step, msg: print(f"[{step}] {msg}", flush=True))
    cands = ws.read_json(ws.candidates, {}).get("candidates", [])
    wanted = [c for c in cands if c.get("status") != "dropped" and (ids is None or c["id"] in ids)]
    if not wanted:
        return load_plan(ws)

    if mode != "centre" and which("uv"):
        cmd = ["uv", "run", "--quiet", str(SCRIPTS_DIR / "plan_framing.py"), "--workspace", str(ws.path)]
        if ids:
            cmd += ["--ids", ",".join(ids)]
        say("framing", f"tracking faces in {len(wanted)} clip(s) (first run installs mediapipe; ~1 min)")
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
            for line in proc.stdout.splitlines():
                if line.strip():
                    say("framing", line.strip())
            if proc.returncode != 0:
                ws.log("errors.log", "plan_framing.py failed:\n" + proc.stderr[-3000:])
                say("framing", "face tracker unavailable — using centred crops (see logs/errors.log)")
        except (subprocess.TimeoutExpired, OSError) as exc:
            ws.log("errors.log", f"plan_framing.py: {exc}")
            say("framing", f"face tracker failed ({type(exc).__name__}) — using centred crops")
    elif mode != "centre":
        say("framing", "uv not found — using centred crops")

    plan = load_plan(ws)
    sw, sh = source_size(ws)
    plan["source"] = {"w": sw, "h": sh}
    entries = plan.setdefault("candidates", {})
    for c in wanted:
        aspect = c.get("aspect") or "9x16"
        entry = entries.get(c["id"])
        if mode == "centre" or not entry or entry.get("aspect") != aspect or not entry.get("keyframes"):
            entries[c["id"]] = centre_entry(sw, sh, aspect, c["in"])
    ws.write_json(ws.framing_plan, plan)
    try:   # mark the text shots (cached per shot, so a re-plan reads only new shots); never blocks the plan
        from .textshots import detect
        detect(ws, [c["id"] for c in wanted], progress=say)
    except Exception as exc:   # noqa: BLE001 — tesseract or ffmpeg trouble must not fail planning
        ws.log("errors.log", f"text shots: {exc}")
        say("text", f"text shots skipped ({type(exc).__name__}) — see logs/errors.log")
    return load_plan(ws)


def x_at(entry: dict, t: float) -> float:
    """Piecewise-linear x at time t; flat outside the keyframe range."""
    kfs = entry.get("keyframes") or []
    if not kfs:
        return 0.0
    if t <= kfs[0]["t"]:
        return kfs[0]["x"]
    for a, b in zip(kfs, kfs[1:]):
        if a["t"] <= t <= b["t"]:
            span = max(b["t"] - a["t"], 1e-6)
            return a["x"] + (b["x"] - a["x"]) * (t - a["t"]) / span
    return kfs[-1]["x"]


# -------- crop motion ----------------------------------------------------------
#
# The planner's keyframes are a piecewise-linear path: a pan starts and stops at full speed. `motion: spring` gives
# the camera mass. Each change of slope in the path starts its own damped spring (the closed-form ramp response R),
# so x(t) = x0 + Σ Δslope_i · R(t − t_i + lag) is a pure function of t: deterministic, seekable, the same on every
# render. `lag` = 2ζ/ω is the spring's steady-state delay behind a ramp; evaluating ahead by it keeps the camera on
# the face instead of trailing it. A keyframe pair closer than CUT_DT is a hard cut (plan_framing holds the old x to
# 20 ms before a shot edge): the path splits into runs there and no spring crosses it. ui/app.js mirrors this.

SPRINGS = {"snappy": (14.0, 0.9), "default": (8.0, 0.92), "heavy": (5.0, 0.98)}   # (ω rad/s, ζ)
CUT_DT = 0.05
MOTION_FPS = 30


def ramp_response(t: float, w: float, z: float) -> float:
    """Response of an underdamped spring (ω, ζ < 1) to a unit ramp starting at 0."""
    if t <= 0:
        return 0.0
    wd = w * math.sqrt(1 - z * z)
    return t - 2 * z / w + math.exp(-z * w * t) * ((2 * z / w) * math.cos(wd * t) + ((2 * z * z - 1) / wd) * math.sin(wd * t))


def motion_runs(kfs: list[dict]) -> list[list[dict]]:
    """Split keyframes at hard cuts."""
    runs: list[list[dict]] = []
    for k in sorted(kfs, key=lambda k: k["t"]):
        if runs and k["t"] - runs[-1][-1]["t"] < CUT_DT and k["x"] != runs[-1][-1]["x"]:
            runs.append([k])
        elif runs:
            runs[-1].append(k)
        else:
            runs.append([k])
    return runs


def spring_run_x(run: list[dict], t: float, preset: str = "default") -> float:
    w, z = SPRINGS.get(preset, SPRINGS["default"])
    u = t + 2 * z / w
    x, prev = float(run[0]["x"]), 0.0
    for a, b in zip(run, run[1:]):
        slope = (b["x"] - a["x"]) / max(b["t"] - a["t"], 1e-6)
        x += (slope - prev) * ramp_response(u - a["t"], w, z)
        prev = slope
    return x - prev * ramp_response(u - run[-1]["t"], w, z)


def spring_x(entry: dict, t: float, preset: str = "default") -> float:
    """x at time t with spring motion; flat before the first keyframe, each run independent."""
    runs = motion_runs(entry.get("keyframes") or [])
    if not runs:
        return 0.0
    if t <= runs[0][0]["t"]:
        return runs[0][0]["x"]
    run = next((r for r, nxt in zip(runs, runs[1:] + [None]) if nxt is None or t < nxt[0]["t"]), runs[-1])
    return spring_run_x(run, t, preset)


def sprung_entry(entry: dict | None, preset: str = "default") -> dict | None:
    """The same entry with its keyframes resampled at MOTION_FPS along the spring path. Everything downstream
    (the crop expression, sendcmd, the exact frame, the HyperFrames compiler) keeps interpolating linearly between
    them, so only this function knows about springs. Samples on a flat (settled) stretch are dropped."""
    kfs = (entry or {}).get("keyframes") or []
    if len(kfs) < 2:
        return entry
    w, z = SPRINGS.get(preset, SPRINGS["default"])
    settle = 2 * z / w + 5 / (z * w)
    runs = motion_runs(kfs)
    y = kfs[0].get("y", 0)
    out: list[dict] = []
    for i, run in enumerate(runs):
        t0 = run[0]["t"]
        end = runs[i + 1][0]["t"] - CUT_DT / 2 if i + 1 < len(runs) else run[-1]["t"] + settle
        times = [t0 + n / MOTION_FPS for n in range(int((end - t0) * MOTION_FPS) + 1) if t0 + n / MOTION_FPS < end]
        pts = [(t, spring_run_x(run, t, preset)) for t in times + [end]]
        keep = [pts[0]]
        for j in range(1, len(pts) - 1):
            xa, xb, xc = keep[-1][1], pts[j][1], pts[j + 1][1]
            if max(abs(xb - xa), abs(xc - xb)) > 0.05:
                keep.append(pts[j])
        keep.append(pts[-1])
        out += [{"t": round(t, 3), "x": round(x, 2), "y": y} for t, x in keep]
    return {**entry, "keyframes": out, "motion": preset}


def motion_entry(entry: dict | None, c: dict) -> dict | None:
    """The entry the renderer and the exact frame draw from: sprung when the clip's rules say so."""
    r = rules_of(c)
    return sprung_entry(entry, r["spring"]) if r["motion"] == "spring" else entry


# -------- framing segments ---------------------------------------------------
#
# A clip's framing is a list of segments over its kept ranges, in source seconds:
#
#   {"t0", "t1", "layout": "single" | "stacked" | "wide",
#    "target": "S0" | "S1" | … | "face" | "custom" | "centre",   # what a single layout frames
#    "x": 0.27 | None,                                             # face centre as a fraction of the width
#    "order": ["S0", "S1"],                                        # stacked, top → bottom
#    "scale": 1.6, "y": 0.58,                                      # single, zoomed — overrides only
#    "bg": "blur" | "black",                                       # wide: what fills around the frame
#    "source": "auto" | "manual"}
#
# Auto segments are rebuilt from three things the planner stores and the rules on the candidate: the shots inside
# the clip with their face "seats" (`entry.shots = [{t0, t1, seats: [x, …]}]`), the learned speaker sides
# (`plan.speaker_sides.sides = {"S0": "L", …}`) and the speaker turns in the words. The reviewer's
# `framing_overrides` (same fields, `source: manual`) are laid on top. ui/app.js mirrors these functions for the live
# preview; the renderer and the exact frame use these.

LAYOUTS = ("single", "stacked", "wide")
WIDE_BG = ("blur", "black")
SCALE_MAX = 3.0
TEXT_RULES = ("zoom", "fit", "off")   # what a text shot becomes (reel/textshots.py marks them)
TEXT_SCALE_MAX = 2.0                   # a 2× Fit on 1080p is a 1.1× upscale; past that small print goes soft
TEXT_MARGIN = 1.15                     # the text block fills at most 1/1.15 of the region
RULES = {"min_turn": 1.5, "reactions": False, "react_min": 0.5, "lead": 0.0, "motion": "linear", "spring": "default",
         "text_shots": "zoom"}


def rules_of(c: dict) -> dict:
    r = {**RULES, **(c.get("framing_rules") or {})}
    r["min_turn"] = min(max(float(r["min_turn"]), 0.3), 6.0)
    r["react_min"] = min(max(float(r["react_min"]), 0.2), r["min_turn"])
    r["lead"] = min(max(float(r["lead"]), -1.0), 1.0)
    r["reactions"] = bool(r["reactions"])
    r["motion"] = r["motion"] if r["motion"] in ("linear", "spring") else "linear"
    r["spring"] = r["spring"] if r["spring"] in SPRINGS else "default"
    r["text_shots"] = r["text_shots"] if r["text_shots"] in TEXT_RULES else "zoom"
    return r


def clip_ranges(c: dict) -> list[tuple[float, float]]:
    s, e = float(c["in"]), float(c["out"])
    out, cur = [], s
    for a, b in sorted((float(a), float(b)) for a, b in (c.get("cuts") or [])):
        if a > cur:
            out.append((cur, min(a, e)))
        cur = max(cur, b)
    if cur < e:
        out.append((cur, e))
    return out or [(s, e)]


def speaker_turns(words: list[dict], t0: float, t1: float, rules: dict) -> list[tuple[float, float, str]]:
    """Turns that move the frame, inside [t0, t1]. A turn shorter than `min_turn` is absorbed by the one before —
    unless `reactions` is on and it lasts at least `react_min`, then the listener gets the frame for it."""
    raw: list[list] = []
    for w in words:
        if w["end"] < t0 or w["start"] > t1 or not w.get("speaker"):
            continue
        if raw and raw[-1][2] == w["speaker"]:
            raw[-1][1] = w["end"]
        else:
            raw.append([w["start"], w["end"], w["speaker"]])
    out: list[list] = []
    for a, b, spk in raw:
        short = b - a < rules["min_turn"]
        keep = not short or (rules["reactions"] and b - a >= rules["react_min"])
        if out and (out[-1][2] == spk or not keep):
            out[-1][1] = max(out[-1][1], b)
            continue
        out.append([a, b, spk])
    return [(a, b, s) for a, b, s in out]


def seat_for(spk: str | None, seats: list[float], sides: dict, fallback: dict) -> float | None:
    if spk and len(seats) >= 2 and sides.get(spk) in ("L", "R"):
        return seats[0] if sides[spk] == "L" else seats[-1]
    if len(seats) == 1:
        return seats[0]
    return fallback.get(spk or "") if fallback else None


def auto_segments(c: dict, entry: dict | None, words: list[dict], plan: dict) -> list[dict]:
    rules = rules_of(c)
    sides = ((plan.get("speaker_sides") or {}).get("sides")) or {}
    fallback = plan.get("speaker_seats") or {}
    shots = (entry or {}).get("shots") or []
    centre = c.get("framing_mode") == "centre" or not entry
    speakerish = bool(sides) and not centre and any(w.get("speaker") for w in words[:2000])
    turns = speaker_turns(words, float(c["in"]), float(c["out"]), rules) if speakerish else []
    lead = rules["lead"]
    segs: list[dict] = []
    for s, e in clip_ranges(c):
        inside = lambda x: s + 0.2 < x < e - 0.2   # noqa: E731 — no sliver at a range edge
        edges = {s, e} | {x for sh in shots for x in (sh["t0"], sh["t1"]) if inside(x)}
        edges |= {a - lead for a, _, _ in turns if inside(a - lead)}
        cuts = sorted(edges)
        for a, b in zip(cuts, cuts[1:]):
            if b - a < 0.04:
                continue
            mid = (a + b) / 2
            shot = next((sh for sh in shots if sh["t0"] <= mid < sh["t1"]), None)
            seats = (shot or {}).get("seats") or []
            text = (shot or {}).get("text") if rules["text_shots"] != "off" and not centre else None
            if text and text.get("box"):
                seg = text_segment(text["box"], rules["text_shots"])
            elif centre:
                seg = {"target": "centre", "x": None}
            elif speakerish:
                spk = turns[0][2] if turns else None   # the first turn owns the start of the clip
                for ta, _, sp in turns:
                    if ta - lead <= mid:
                        spk = sp
                seg = {"target": spk or "face", "x": seat_for(spk, seats, sides, fallback)}
                if seg["x"] is None:
                    seg["target"] = "face"
            else:
                seg = {"target": "face", "x": None}
            seg = {"layout": "single", **seg}
            prev = segs[-1] if segs else None
            if prev and prev["t1"] == a and all(prev.get(k) == seg.get(k) for k in ("target", "x", "layout", "scale", "y")):
                prev["t1"] = b
                continue
            segs.append({"t0": round(a, 3), "t1": round(b, 3), **seg, "source": "auto"})
    return segs


def resolve_segments(c: dict, entry: dict | None, words: list[dict], plan: dict) -> list[dict]:
    """Auto segments with the reviewer's overrides laid on top — what gets rendered."""
    segs = auto_segments(c, entry, words, plan)
    sides = ((plan.get("speaker_sides") or {}).get("sides")) or {}
    fallback = plan.get("speaker_seats") or {}
    for ov in sorted(c.get("framing_overrides") or [], key=lambda o: float(o.get("t0", 0))):
        try:
            a, b = float(ov["t0"]), float(ov["t1"])
        except (KeyError, TypeError, ValueError):
            continue
        if b - a < 0.04:
            continue
        out: list[dict] = []
        for sg in segs:
            if sg["t1"] <= a or sg["t0"] >= b:
                out.append(sg)
                continue
            if sg["t0"] < a:
                out.append({**sg, "t1": a})
            piece = {k: v for k, v in sg.items() if k not in ("scale", "y", "bg", "text")}   # an override owns its zoom
            piece.update({"t0": max(sg["t0"], a), "t1": min(sg["t1"], b), "source": "manual"})
            if ov.get("layout") in LAYOUTS:
                piece["layout"] = ov["layout"]
            if ov.get("target"):
                piece["target"] = str(ov["target"])
                if piece["target"] == "custom":
                    piece["x"] = min(max(float(ov.get("x", 0.5)), 0.0), 1.0)
                elif piece["target"] not in ("face", "centre"):
                    piece["x"] = speaker_x(piece["target"], (piece["t0"] + piece["t1"]) / 2, entry, plan)
            if ov.get("order"):
                piece["order"] = [str(x) for x in ov["order"]][:2]
            piece.update(zoom_fields(ov))
            out.append(piece)
            if sg["t1"] > b:
                out.append({**sg, "t0": b})
        segs = out
    for sg in segs:
        if sg["layout"] == "stacked" and not sg.get("order"):
            ls = sorted(sides, key=lambda k: sides[k]) or ["S0", "S1"]
            sg["order"] = ls[:2]
    return segs


def text_zoom(box: list[float]) -> tuple[float, float, float]:
    """Fit + zoom for a text block (fractions x0 y0 x1 y1): the region of the frame's shape that holds the whole block
    with a margin, as (x, y, scale). ui/app.js textZoom mirrors this."""
    x0, y0, x1, y1 = box
    bw, bh = max(x1 - x0, 1e-3), max(y1 - y0, 1e-3)
    scale = min(1 / (bw * TEXT_MARGIN), 1 / (bh * TEXT_MARGIN), TEXT_SCALE_MAX)
    return round((x0 + x1) / 2, 4), round((y0 + y1) / 2, 4), round(max(scale, 1.0), 2)


def text_segment(box: list[float], rule: str) -> dict:
    """The auto segment of a text shot: Fit, zoomed onto the text block under `zoom`."""
    if rule == "fit":
        return {"layout": "wide", "target": "centre", "x": None, "text": True}
    x, y, s = text_zoom(box)
    seg = {"layout": "wide", "target": "custom", "x": x, "text": True}
    if s > 1.0:
        seg.update({"scale": s, "y": y})
    return seg


def zoom_fields(ov: dict) -> dict:
    """The zoom fields of an override, clamped; absent or neutral values are left out."""
    out: dict = {}
    try:
        s = min(max(float(ov.get("scale", 1.0)), 1.0), SCALE_MAX)
        if s > 1.0:
            out["scale"] = round(s, 3)
            out["y"] = round(min(max(float(ov.get("y", 0.5)), 0.0), 1.0), 4)
    except (TypeError, ValueError):
        pass
    if ov.get("bg") in WIDE_BG and ov["bg"] != "blur":
        out["bg"] = ov["bg"]
    return out


def zoom_box(src_w: int, src_h: int, crop_w: int, crop_h: int, cx: float, scale: float, y_frac: float
             ) -> tuple[int, int, int, int]:
    """The crop of a zoomed single segment: the aspect box `crop_w × crop_h` divided by `scale`, centred on source x
    `cx` (px) and on `y_frac` of the height, kept inside the frame. Returns (w, h, left, top), all even.
    ui/app.js zoomBox mirrors this."""
    w = max(2, int(crop_w / scale) // 2 * 2)
    h = max(2, int(crop_h / scale) // 2 * 2)
    left = int(min(max(cx - w / 2, 0), src_w - w)) // 2 * 2
    top = int(min(max(y_frac * src_h - h / 2, 0), src_h - h)) // 2 * 2
    return w, h, left, top


def speaker_x(spk: str, t: float, entry: dict | None, plan: dict) -> float | None:
    """Where speaker `spk` sits at time t: the seat in the shot under t, else the video-wide seat."""
    sides = ((plan.get("speaker_sides") or {}).get("sides")) or {}
    fallback = plan.get("speaker_seats") or {}
    shot = next((sh for sh in (entry or {}).get("shots") or [] if sh["t0"] <= t < sh["t1"]), None)
    seats = (shot or {}).get("seats") or []
    return seat_for(spk, seats, sides, fallback) if len(seats) >= 2 else fallback.get(spk)


def segment_at(segs: list[dict], t: float) -> dict | None:
    for sg in segs:
        if sg["t0"] <= t < sg["t1"]:
            return sg
    return segs[-1] if segs and t >= segs[-1]["t1"] else (segs[0] if segs else None)


def stacked_seats(sg: dict, entry: dict | None, plan: dict) -> tuple[float, float]:
    """Face x (fractions) for the top and bottom panels of a stacked segment."""
    mid = (sg["t0"] + sg["t1"]) / 2
    top, bottom = [speaker_x(spk, mid, entry, plan) for spk in ((sg.get("order") or ["S0", "S1"]) + ["S1"])[:2]]
    return (top if top is not None else 0.25), (bottom if bottom is not None else 0.75)


def panel_geometry(src_w: int, src_h: int, out_w: int, out_h: int) -> tuple[int, int, int]:
    """Crop (w, h, y) for one half of a stacked layout: the panel's aspect is out_w : out_h/2, at most half the
    source wide (so a split-screen panel never shows the other person), faces sit in the upper-middle."""
    r = out_w / (out_h / 2)
    w = int(min(src_w * 0.5, src_h * r)) // 2 * 2
    h = int(w / r) // 2 * 2
    y = int((src_h - h) * 0.35) // 2 * 2
    return w, h, y


def x_left(x_frac: float, crop_w: int, src_w: int) -> int:
    return int(min(max(x_frac * src_w - crop_w / 2, 0), src_w - crop_w))
