# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["numpy>=1.26", "mediapipe>=0.10.14,<0.11"]
# [tool.uv]
# no-build = true   # never compile OpenCV: take the newest version with a ready-made package
# ///
"""Face-tracked crop paths for every candidate — writes plan/framing_plan.json.

Run with `uv run scripts/plan_framing.py --workspace <ws> [--ids c01,c02]`.
uv resolves the inline dependencies above (mediapipe has no wheels past 3.12,
hence the pin). reel/framing.py calls this and falls back to centred crops if
it fails, so a broken install degrades the composition, never the run.

Per candidate: sample the 720p proxy at 4 fps across the clip's kept ranges,
find the most prominent face per frame, smooth the x-path (zero-phase EMA,
deadband, velocity clamp), cut hard at shot boundaries, simplify to keyframes.

Speaker mode (a diarized transcript: words carry `speaker`, two or more of them):
the crop follows whoever is talking instead of the biggest face. Which face is
which speaker is learned once per video from mouth movement — during each
speaker's long turns, the face whose `jawOpen` blendshape moves most is theirs —
and cached in the plan as `speaker_sides` ({"S0": "L", "S1": "R"}, with the
evidence). Per frame: two faces → the one on the current speaker's side; one
face (the editor cut to a single) → that face. Turns shorter than MIN_TURN do
not move the frame; a switch is a hard cut, never a pan across the table.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from reel.framing import crop_geometry, load_plan, source_size  # noqa: E402
from reel.workspace import Workspace, probe_video  # noqa: E402

SAMPLE_WIDTH = 480
SPEAKER_SAMPLE_WIDTH = 960
FPS = 4.0
DEADBAND_FRAC = 0.02
MAX_VELOCITY = 400.0   # source px/s — rejects detector jitter, still follows a walk
EMA_ALPHA = 0.30
RDP_EPSILON = 6.0
MIN_CONF = 0.5
COVERAGE_OK = 0.55
COVERAGE_FLOOR = 0.2
CUT_LEAD = 0.02        # a hard cut = the old x held until 20 ms before the edge, the new x from the edge
MIN_TURN = 1.5         # speaker turns shorter than this (a "yeah", an echo) never move the frame
LEARN_TURN = 6.0       # turns at least this long are used to learn which face is which speaker
LEARN_TURNS = 10       # per speaker
LEARN_MARGIN = 1.25    # the winning side's mouth movement must beat the other side's by this factor

LANDMARKER_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
                  "face_landmarker/float16/1/face_landmarker.task")
LANDMARKER_PATH = REPO / "models" / "face_landmarker.task"

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_detector/"
             "blaze_face_short_range/float16/1/blaze_face_short_range.tflite")
MODEL_PATH = REPO / "models" / "blaze_face_short_range.tflite"


def ensure_model(url: str = MODEL_URL, path: Path = MODEL_PATH) -> Path:
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"downloading {path.name}", flush=True)
    urllib.request.urlretrieve(url, path)
    return path


def sample_frames(video: Path, start: float, end: float, width: int):
    pv = probe_video(video)
    height = int(round(width * pv["height"] / pv["width"] / 2) * 2)
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", str(video), "-t", f"{end - start:.3f}",
           "-vf", f"fps={FPS},scale={width}:{height}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode()[-500:])
    fb = width * height * 3
    n = len(proc.stdout) // fb
    return np.frombuffer(proc.stdout[: n * fb], dtype=np.uint8).reshape(n, height, width, 3)


def make_detector():
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision
    opts = vision.FaceDetectorOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(ensure_model()),
                                           delegate=mp_python.BaseOptions.Delegate.CPU),
        min_detection_confidence=MIN_CONF, running_mode=vision.RunningMode.IMAGE)
    return mp, vision.FaceDetector.create_from_options(opts)


def detect_all(mp, detector, frames) -> list[list[tuple[float, float]]]:
    """Every face per frame as (centre x as a fraction of the width, weight = area × score)."""
    out = []
    for frame in frames:
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame))
        w = frame.shape[1]
        faces = []
        for d in detector.detect(img).detections:
            b = d.bounding_box
            score = d.categories[0].score if d.categories else 0.0
            faces.append(((b.origin_x + b.width / 2) / w, b.width * b.height * score))
        out.append(faces)
    return out


def speaker_turns(words: list[dict]) -> list[tuple[float, float, str]]:
    """Words → (start, end, speaker) turns for framing: a turn shorter than MIN_TURN is absorbed by the one before."""
    turns: list[list] = []
    for w in words:
        spk = w.get("speaker")
        if not spk:
            continue
        if turns and turns[-1][2] == spk:
            turns[-1][1] = w["end"]
        else:
            turns.append([w["start"], w["end"], spk])
    merged: list[list] = []
    for t in turns:
        if merged and (t[1] - t[0] < MIN_TURN or t[2] == merged[-1][2]):
            merged[-1][1] = max(merged[-1][1], t[1])
            continue
        merged.append(t)
    return [(a, b, s) for a, b, s in merged]


def speaker_at(turns, t: float) -> str | None:
    last = None
    for a, b, s in turns:
        if a > t:
            break
        last = s
    return last


def learn_sides(ws: Workspace, words: list[dict], mp) -> dict | None:
    """Which side of a two-up frame each speaker sits on, from mouth movement during their long turns."""
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision
    opts = vision.FaceLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(ensure_model(LANDMARKER_URL, LANDMARKER_PATH)),
                                           delegate=mp_python.BaseOptions.Delegate.CPU),
        output_face_blendshapes=True, num_faces=2, running_mode=vision.RunningMode.IMAGE)
    raw = []
    for w in words:   # un-merged turns: the learner wants clean single-speaker stretches
        if raw and raw[-1][2] == w.get("speaker"):
            raw[-1][1] = w["end"]
        elif w.get("speaker"):
            raw.append([w["start"], w["end"], w["speaker"]])
    evidence: dict[str, dict] = {}
    with vision.FaceLandmarker.create_from_options(opts) as lm:
        for spk in sorted({t[2] for t in raw}):
            long = [t for t in raw if t[2] == spk and t[1] - t[0] >= LEARN_TURN]
            step = max(1, len(long) // LEARN_TURNS)
            motion = {"L": [], "R": []}
            used = 0
            for a, b, _ in long[::step][:LEARN_TURNS]:
                mid = (a + b) / 2
                jaws = {"L": [], "R": []}
                for frame in sample_frames(ws.proxy, mid - 1.5, mid + 1.5, 640):
                    res = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame)))
                    if len(res.face_landmarks) != 2:
                        continue
                    for marks, shapes in zip(res.face_landmarks, res.face_blendshapes):
                        cx = sum(p.x for p in marks) / len(marks)
                        jaw = next((c.score for c in shapes if c.category_name == "jawOpen"), 0.0)
                        jaws["L" if cx < 0.5 else "R"].append(jaw)
                if len(jaws["L"]) >= 6 and len(jaws["R"]) >= 6:
                    used += 1
                    for side in "LR":
                        motion[side].append(float(np.std(jaws[side])))
            if used:
                evidence[spk] = {"turns": used, "L": round(float(np.mean(motion["L"])), 4), "R": round(float(np.mean(motion["R"])), 4)}
    sides = {}
    for spk, ev in evidence.items():
        hi, lo = ("L", "R") if ev["L"] >= ev["R"] else ("R", "L")
        if ev[hi] >= LEARN_MARGIN * max(ev[lo], 1e-4):
            sides[spk] = hi
    if len(sides) < 2 or len(set(sides.values())) < len(sides):
        print(f"speaker sides not learned (evidence {evidence}) — following the biggest face", flush=True)
        return {"sides": {}, "evidence": evidence}
    print(f"speaker sides {sides} (mouth movement {evidence})", flush=True)
    return {"sides": sides, "evidence": evidence}


SEAT_GAP = 0.18       # two face clusters this far apart (fraction of width) in one shot are two seats
SEAT_SHARE = 0.15     # …if each holds at least this share of the shot's detections


def seats(xs: list[float]) -> list[float]:
    """Face x positions seen in one shot → one seat (a single) or two (a two-up / split screen), as medians."""
    if not xs:
        return []
    xs = sorted(xs)
    gaps = [(b - a, i) for i, (a, b) in enumerate(zip(xs, xs[1:]))]
    if gaps:
        gap, i = max(gaps)
        left, right = xs[: i + 1], xs[i + 1:]
        if gap >= SEAT_GAP and min(len(left), len(right)) >= SEAT_SHARE * len(xs):
            return [float(np.median(left)), float(np.median(right))]
    return [float(np.median(xs))]


def shot_seats(faces_per_frame, times, shot_edges, s: float, e: float) -> list[dict]:
    """The shots inside one kept range with their seats — what reel.framing builds segments from."""
    bounds = [s] + sorted(x for x in shot_edges if s < x < e) + [e]
    out = []
    for a, b in zip(bounds, bounds[1:]):
        xs = [f[0] for i, t in enumerate(times) if a <= t < b for f in faces_per_frame[i]]
        out.append({"t0": round(a, 3), "t1": round(b, 3), "seats": [round(x, 4) for x in seats(xs)]})
    return out


def speaker_centres(faces_per_frame, times, turns, sides, shot_edges) -> list[float | None]:
    """Per frame, where to frame. Decided per shot, because a shot's layout does not change: every face seen in the
    shot is clustered into seats; with two seats the current speaker's seat is framed (still, no jitter, and a missed
    detection does not matter), with one seat that face is. A shot with no face at all yields None (held)."""
    bounds = [times[0] - 1] + sorted(shot_edges) + [times[-1] + 1] if times else []
    out: list[float | None] = [None] * len(times)
    for a, b in zip(bounds, bounds[1:]):
        idx = [i for i, t in enumerate(times) if a <= t < b]
        st = seats([f[0] for i in idx for f in faces_per_frame[i]])
        for i in idx:
            if len(st) == 2:
                side = sides.get(speaker_at(turns, times[i]) or "")
                out[i] = st[0] if side == "L" else st[1] if side == "R" else None
            elif st:
                out[i] = st[0]
    return out


def detect(mp, detector, frames) -> list[float | None]:
    out: list[float | None] = []
    for frame in frames:
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame))
        res = detector.detect(img)
        if not res.detections:
            out.append(None)
            continue
        w = frame.shape[1]
        best, bw = None, -1.0
        for d in res.detections:
            b = d.bounding_box
            score = d.categories[0].score if d.categories else 0.0
            weight = b.width * b.height * score
            if weight > bw:
                bw, best = weight, (b.origin_x + b.width / 2) / w
        out.append(best)
    return out


def smooth(values: list[float], alpha: float) -> list[float]:
    if not values:
        return values
    fwd, acc = [], values[0]
    for v in values:
        acc = alpha * v + (1 - alpha) * acc
        fwd.append(acc)
    acc, back = fwd[-1], []
    for v in reversed(fwd):
        acc = alpha * v + (1 - alpha) * acc
        back.append(acc)
    return list(reversed(back))


def rdp(points, eps):
    if len(points) < 3:
        return points
    (t0, x0), (t1, x1) = points[0], points[-1]
    span = (t1 - t0) or 1e-6
    worst, idx = 0.0, 0
    for i, (t, x) in enumerate(points[1:-1], start=1):
        d = abs(x - (x0 + (x1 - x0) * (t - t0) / span))
        if d > worst:
            worst, idx = d, i
    if worst <= eps:
        return [points[0], points[-1]]
    return rdp(points[: idx + 1], eps)[:-1] + rdp(points[idx:], eps)


def build_path(centres, src_w: int, crop_w: int, t0: float, shot_edges: list[float]):
    """x keyframes for one kept range. `shot_edges` are hard cuts: shot boundaries, and speaker switches in speaker mode."""
    seen = [c for c in centres if c is not None]
    coverage = len(seen) / len(centres) if centres else 0.0
    if not seen:
        return [], 0.0
    filled, last = [], seen[0]
    for c in centres:
        if c is not None:
            last = c
        filled.append(last)
    max_x = max(0, src_w - crop_w)
    raw = [min(max(f * src_w - crop_w / 2, 0.0), max_x) for f in filled]
    # Smooth within each shot separately: never pan across a cut.
    times = [t0 + i / FPS for i in range(len(raw))]
    segments: list[tuple[int, int]] = []
    edge_at: dict[int, float] = {}
    start = 0
    for e in sorted(shot_edges):
        i = int(np.ceil((e - t0) * FPS - 1e-6))
        if start < i < len(raw):
            segments.append((start, i))
            edge_at[i] = e
            start = i
    segments.append((start, len(raw)))
    keyframes: list[tuple[float, float]] = []
    deadband = src_w * DEADBAND_FRAC
    max_step = MAX_VELOCITY / FPS
    for a, b in segments:
        sm = smooth(raw[a:b], EMA_ALPHA)
        held, anchor = [], sm[0]
        for x in sm:
            if abs(x - anchor) > deadband:
                anchor = x
            held.append(anchor)
        limited, prev = [], held[0]
        for x in held:
            prev = prev + max(-max_step, min(max_step, x - prev))
            limited.append(prev)
        pts = rdp([(times[a + i], x) for i, x in enumerate(limited)], RDP_EPSILON)
        if a in edge_at and keyframes:
            # hard cut at the edge: hold the old x to just before it, the new x from it
            e = edge_at[a]
            if e - CUT_LEAD > keyframes[-1][0]:
                keyframes.append((e - CUT_LEAD, keyframes[-1][1]))
            if e < pts[0][0]:
                pts = [(e, pts[0][1])] + pts
        keyframes += pts
    return keyframes, coverage


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--ids", help="comma-separated candidate ids (default: all)")
    args = ap.parse_args()

    ws = Workspace(Path(args.workspace))
    cands = ws.read_json(ws.candidates, {}).get("candidates", [])
    only = set(args.ids.split(",")) if args.ids else None
    plan = load_plan(ws)
    sw, sh = source_size(ws)
    plan["source"] = {"w": sw, "h": sh}
    entries = plan.setdefault("candidates", {})
    shots = [s["start"] for s in ws.read_json(ws.analysis / "shots.json", {}).get("shots", [])]
    words = ws.read_json(ws.words, {}).get("words", [])

    mp, detector = make_detector()
    turns, sides = [], {}
    if len({w.get("speaker") for w in words if w.get("speaker")}) >= 2:
        learned = plan.get("speaker_sides") or learn_sides(ws, words, mp)
        plan["speaker_sides"] = learned
        sides = (learned or {}).get("sides") or {}
        turns = speaker_turns(words) if sides else []
    for c in cands:
        if c.get("status") == "dropped" or (only and c["id"] not in only):
            continue
        aspect = c.get("aspect") or "9x16"
        cw, ch, cx, cy = crop_geometry(sw, sh, aspect)
        entry = {"mode": "centre", "aspect": aspect, "coverage": 0.0, "crop": {"w": cw, "h": ch},
                 "keyframes": [{"t": c["in"], "x": cx, "y": cy}]}
        if cw >= sw:
            entries[c["id"]] = entry
            continue
        ranges = kept_ranges(c)
        kfs, covs = [], []
        for s, e in ranges:
            frames = sample_frames(ws.proxy, s, e, SAMPLE_WIDTH)
            if len(frames) == 0:
                continue
            edges = [x for x in shots if s < x < e]
            if sides:
                times = [s + i / FPS for i in range(len(frames))]
                hi = sample_frames(ws.proxy, s, e, SPEAKER_SAMPLE_WIDTH)   # small faces in a wide two-shot
                faces = detect_all(mp, detector, hi)
                entry.setdefault("shots", []).extend(shot_seats(faces, times, edges, s, e))
                centres = speaker_centres(faces, times, turns, sides, edges)
                edges += [a for a, _, _ in turns if s < a < e]
            else:
                bounds = [s] + edges + [e]
                entry.setdefault("shots", []).extend({"t0": round(a, 3), "t1": round(b, 3)} for a, b in zip(bounds, bounds[1:]))
                centres = detect(mp, detector, frames)
            pts, cov = build_path(centres, sw, cw, s, sorted(set(edges)))
            covs.append(cov)
            kfs += [{"t": round(t, 3), "x": int(round(x)), "y": cy} for t, x in pts]
        mean_cov = sum(covs) / len(covs) if covs else 0.0
        if mean_cov >= COVERAGE_FLOOR and kfs:
            entry["mode"] = ("speaker" if sides else "face") if mean_cov >= COVERAGE_OK else "mixed"
            entry["keyframes"] = kfs
            if sides:
                entry["switches"] = sum(1 for a, _, _ in turns if any(r0 < a < r1 for r0, r1 in ranges))
        entry["coverage"] = round(mean_cov, 3)
        entries[c["id"]] = entry
        print(f"{c['id']}: {entry['mode']} coverage {mean_cov:.0%} · {len(entry['keyframes'])} keyframes", flush=True)
    detector.close()
    if sides:   # the video-wide seat per speaker, for shots where only one face (or none) was seen
        per: dict[str, list[float]] = {}
        for en in entries.values():
            for sh in en.get("shots") or []:
                if len(sh.get("seats") or []) == 2:
                    for spk, side in sides.items():
                        per.setdefault(spk, []).append(sh["seats"][0] if side == "L" else sh["seats"][1])
        plan["speaker_seats"] = {k: round(float(np.median(v)), 4) for k, v in per.items()}
    ws.write_json(ws.framing_plan, plan)


def kept_ranges(c: dict) -> list[tuple[float, float]]:
    s, e = float(c["in"]), float(c["out"])
    cuts = sorted((float(a), float(b)) for a, b in (c.get("cuts") or []))
    out, cur = [], s
    for a, b in cuts:
        if a > cur:
            out.append((cur, min(a, e)))
        cur = max(cur, b)
    if cur < e:
        out.append((cur, e))
    return out or [(s, e)]


if __name__ == "__main__":
    main()
