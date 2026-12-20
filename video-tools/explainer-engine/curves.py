"""curves — a scene's animated properties sampled on every frame, with speed spikes flagged.

    python3 $ENGINE/curves.py <project> <scene> [--prop x|y|scale|opacity|rotation|all] [--target SEL …] [--fps 30]

Probes the scene (probe.py) at every frame from 0 to its duration and writes, in <project>/review/:
  curves-<scene>.csv          frame, t, target, x, y, scale, opacity, visible, rotation (one row per frame × target)
  curves-<scene>-<prop>.svg   one plot per property: a line per target that changes, spikes as red dots
  curves-<scene>.json         {schema_version, project, scene, fps, props, targets, spikes: […]}

A spike is a frame whose speed (|value change| since the previous frame) is more than 3× both neighbours' speeds
and above an absolute floor (2 px for x/y, 0.02 for scale/opacity, 2° for rotation), while the value was already
moving: a one-frame lurch, the curve form of qc.py's pop test (pop_ratio 3.0). A start from rest (a snappy ease-out)
is not a spike, and neither is a jump on a frame where the target is invisible (a set that moves a hidden cursor).
Exit 1 when there are spikes.

Kinks (reported in the JSON's "kinks" and printed; they do not change the exit code): at each key join, a
frame where one tween of a target's property ends and the next tween of the same property starts, the one-sided
velocities (the frame before vs the frame after) are compared. A join is a kink when the velocity jump is above the
property's floor and more than kink_ratio × the smaller speed (same direction: the faster side is over kink_ratio × the
slower; a reversal always counts): motion that jerks at a key. Joins inside one tween (D.keys' interior keys, GSAP
keyframes) are not seen here; tests/test_kit_props.py covers D.keys itself.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA_VERSION = 1
PROPS = ["x", "y", "scale", "opacity", "rotation"]
from qc import COMMON as _QC  # noqa: E402  the one table: the spike ratio is qc's pop ratio, not a copy

RATIO = _QC["pop_ratio"]
KINK_RATIO = 3.0  # a join whose faster side is over 3× its slower side (or that reverses) is a kink
# tween property names → the probe state they move
PROP_OF = {"x": "x", "y": "y", "scale": "scale", "scaleX": "scale", "scaleY": "scale", "opacity": "opacity",
           "autoAlpha": "opacity", "rotation": "rotation"}
FLOOR = {"x": 2.0, "y": 2.0, "scale": 0.02, "opacity": 0.02, "rotation": 2.0}
COLORS = ["#1f6feb", "#d97706", "#059669", "#7c3aed", "#db2777", "#0891b2", "#65a30d", "#b45309", "#4b5563"]

# --------------------------------------------------------------------------------------------------- pure


def spikes(values: list[float], floor: float, ratio: float = RATIO, visible: list[bool] | None = None) -> list[dict]:
    """Frames i whose speed |v[i] − v[i−1]| exceeds ratio × both neighbouring speeds and the floor, while the value
    was already moving (previous speed > 0): a lurch inside a motion (pure). A start from rest is an ease choice,
    not a lurch, and is not flagged; nor is a jump where the target is invisible on either frame (`visible`).
    The first and last speeds have one neighbour and are never flagged."""
    sp = [abs(values[i] - values[i - 1]) for i in range(1, len(values))]  # sp[j] = speed arriving at frame j+1
    out = []
    for j in range(1, len(sp) - 1):
        i = j + 1
        if visible is not None and not (visible[i] and visible[i - 1]):
            continue
        if sp[j - 1] > 1e-6 and sp[j] > floor and sp[j] > ratio * sp[j - 1] and sp[j] > ratio * sp[j + 1]:
            out.append({"frame": i, "speed": round(sp[j], 3), "prev": round(sp[j - 1], 3), "next": round(sp[j + 1], 3)})
    return out


def frame_times(duration: float, fps: int) -> list[float]:
    return [round(i / fps, 3) for i in range(int(round(duration * fps)) + 1)]


def series(states: dict, times: list[float], target: str, prop: str) -> list:
    return [states[f"{t:.3f}"][target][prop] for t in times]


def find_spikes(states: dict, times: list[float], targets: list[str], props: list[str], fps: int) -> list[dict]:
    out = []
    for tg in targets:
        vis = series(states, times, tg, "visible")
        for p in props:
            for s in spikes(series(states, times, tg, p), FLOOR[p], RATIO, vis):
                out.append({"target": tg, "prop": p, "t": round(s["frame"] / fps, 3), **s})
    return sorted(out, key=lambda s: (s["frame"], s["target"], s["prop"]))


def joins(tweens: list[dict], fps: int) -> list[tuple[int, str, str]]:
    """(frame, target, prop) of every key join (pure): for each target and probe property, two moving tweens where the
    later starts on the frame the earlier ends. Sorted, without duplicates."""
    lanes: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for w in tweens:
        s, e = round(w["start"] * fps), round(w["end"] * fps)
        if e <= s:
            continue  # a set is a cut, not a join
        for tg in w.get("targets") or [w["target"]]:
            for p in {PROP_OF[k] for k in w["props"] if k in PROP_OF}:
                lanes.setdefault((tg, p), []).append((s, e))
    out = set()
    for (tg, p), spans in lanes.items():
        ends = {e for _, e in spans}
        for s, _ in spans:
            if s in ends:
                out.add((s, tg, p))
    return sorted(out)


def kink_at(values: list[float], k: int, floor: float, ratio: float = KINK_RATIO) -> dict | None:
    """The velocity jump at frame k from one-sided differences (pure): before = v[k] − v[k−1], after = v[k+1] − v[k].
    A kink when |after − before| > floor and either the direction reverses or the jump is > (ratio − 1) × the smaller
    speed. None when k has no neighbour on a side.
    Idea seen in Graphite (MIT/Apache-2.0), its spline slope test."""
    if k < 1 or k + 1 >= len(values):
        return None
    before, after = values[k] - values[k - 1], values[k + 1] - values[k]
    jump = abs(after - before)
    reversal = before * after < 0
    if jump > floor and (reversal or jump > (ratio - 1) * min(abs(before), abs(after))):
        return {"frame": k, "before": round(before, 3), "after": round(after, 3), "jump": round(jump, 3)}
    return None


def find_kinks(states: dict, times: list[float], tweens: list[dict], props: list[str], fps: int,
               ratio: float = KINK_RATIO) -> list[dict]:
    """Kinks at the key joins of the given props, for targets that have states and are visible on all three frames."""
    out = []
    for k, tg, p in joins(tweens, fps):
        if p not in props or k + 1 >= len(times) or tg not in states[f"{times[0]:.3f}"]:
            continue
        if k < 1 or not all(series(states, times[k - 1:k + 2], tg, "visible")):
            continue
        hit = kink_at(series(states, times, tg, p), k, FLOOR[p], ratio)
        if hit:
            out.append({"target": tg, "prop": p, "t": round(k / fps, 3), **hit})
    return sorted(out, key=lambda s: (s["frame"], s["target"], s["prop"]))


def to_csv(states: dict, times: list[float], targets: list[str]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["frame", "t", "target", *PROPS[:4], "visible", "rotation"])
    for i, t in enumerate(times):
        for tg in targets:
            s = states[f"{t:.3f}"][tg]
            w.writerow([i, f"{t:.3f}", tg, *(f"{s[p]:g}" for p in ("x", "y", "scale", "opacity")), int(s["visible"]),
                        f"{s['rotation']:g}"])
    return buf.getvalue()


def svg_plot(title: str, times: list[float], lines: dict[str, list[float]], marks: list[tuple[float, float]]) -> str:
    """A self-contained SVG line plot (pure, fixed layout): one polyline per target, red dots at `marks` (t, v)."""
    W, H, L, R, T, B = 960, 300, 60, 20, 30, 40
    vals = [v for vs in lines.values() for v in vs] or [0.0]
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    t1 = times[-1] if times and times[-1] > 0 else 1.0
    X = lambda t: L + (W - L - R) * t / t1
    Y = lambda v: T + (H - T - B) * (1 - (v - lo) / (hi - lo))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H + 16 * len(lines)}" '
           f'font-family="monospace" font-size="11">',
           f'<rect width="100%" height="100%" fill="#ffffff"/>',
           f'<text x="{L}" y="18" font-size="13">{esc(title)}</text>',
           f'<line x1="{L}" y1="{H - B}" x2="{W - R}" y2="{H - B}" stroke="#999"/>',
           f'<line x1="{L}" y1="{T}" x2="{L}" y2="{H - B}" stroke="#999"/>',
           f'<text x="{L - 6}" y="{T + 4}" text-anchor="end">{hi:g}</text>',
           f'<text x="{L - 6}" y="{H - B}" text-anchor="end">{lo:g}</text>']
    for s in range(int(t1) + 1):
        out.append(f'<line x1="{X(s):.1f}" y1="{H - B}" x2="{X(s):.1f}" y2="{H - B + 4}" stroke="#999"/>'
                   f'<text x="{X(s):.1f}" y="{H - B + 16}" text-anchor="middle">{s}s</text>')
    for k, (name, vs) in enumerate(lines.items()):
        c = COLORS[k % len(COLORS)]
        pts = " ".join(f"{X(t):.1f},{Y(v):.1f}" for t, v in zip(times, vs))
        out.append(f'<polyline fill="none" stroke="{c}" stroke-width="1.5" points="{pts}"/>')
        out.append(f'<text x="{L}" y="{H + 12 + 16 * k}" fill="{c}">— {esc(name)}</text>')
    for t, v in marks:
        out.append(f'<circle cx="{X(t):.1f}" cy="{Y(v):.1f}" r="4" fill="none" stroke="#dc2626" stroke-width="2"/>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# --------------------------------------------------------------------------------------------------- I/O


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("scene")
    ap.add_argument("--prop", choices=[*PROPS, "all"], default="all")
    ap.add_argument("--target", action="append", default=[], help="a tracked element or selector (repeatable; "
                    "default: every tracked element)")
    ap.add_argument("--fps", type=int, default=30, choices=[24, 25, 30, 50, 60])
    a = ap.parse_args()
    import probe
    proj = Path(a.project).resolve()
    props = PROPS if a.prop == "all" else [a.prop]
    with probe.Session(proj) as ses:
        sc = ses.scene(a.scene)
        times = frame_times(sc.meta["duration"], a.fps)
        states = sc.states(times, a.target)
    targets = list(next(iter(states.values())).keys())
    found = find_spikes(states, times, targets, props, a.fps)
    kinks = find_kinks(states, times, sc.tweens, props, a.fps)
    out = proj / "review"
    out.mkdir(exist_ok=True)
    (out / f"curves-{a.scene}.csv").write_text(to_csv(states, times, targets))
    written = []
    for p in props:
        lines = {tg: series(states, times, tg, p) for tg in targets}
        lines = {tg: vs for tg, vs in lines.items() if max(vs) - min(vs) > 1e-9}  # only what moves
        marks = [(s["t"], states[f"{s['t']:.3f}"][s["target"]][p]) for s in found if s["prop"] == p]
        f = out / f"curves-{a.scene}-{p}.svg"
        f.write_text(svg_plot(f"{proj.name} · {a.scene} · {p} per frame ({a.fps} fps)", times, lines, marks))
        written.append(f.name)
    (out / f"curves-{a.scene}.json").write_text(json.dumps(
        {"schema_version": SCHEMA_VERSION, "project": proj.name, "scene": a.scene, "fps": a.fps, "props": props,
         "targets": targets, "frames": len(times), "thresholds": {"ratio": RATIO, "floor": FLOOR, "kink_ratio": KINK_RATIO}, "spikes": found, "kinks": kinks},
        indent=1))
    for s in found:
        print(f"spike {a.scene} @ {s['t']:.3f}s (frame {s['frame']}) {s['target']} {s['prop']}: "
              f"{s['speed']:g}/frame vs {s['prev']:g} before, {s['next']:g} after")
    for s in kinks:
        print(f"kink {a.scene} @ {s['t']:.3f}s (frame {s['frame']}) {s['target']} {s['prop']}: "
              f"{s['before']:g}/frame before the key, {s['after']:g} after")
    print(f"{a.scene}: {len(times)} frames × {len(targets)} targets · {len(found)} spikes · {len(kinks)} kinks → "
          f"{out / f'curves-{a.scene}.csv'} + {len(written)} SVG")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
