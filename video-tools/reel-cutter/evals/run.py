#!/usr/bin/env python3
"""Run the evals, or open the tool on invented data.

    python3 evals/run.py guardrails --quick         # no LLM, no network: the validators, the server, one real render
    python3 evals/run.py guardrails                 # the same plus raw footage prep (first run downloads Python packages and a Whisper model)
    python3 evals/run.py demo [--port 8799]         # the page on an invented channel with a test-pattern video; Ctrl-C to stop
    python3 evals/run.py agent [--group G] [--case NAME] [--model M] [--driver claude|codex|hermes]
                                                    # one agent CLI per case, then the graders. Uses your agent's quota.
    python3 evals/run.py grade evals/runs/<stamp>   # re-grade a finished run
    python3 evals/run.py list

Agent runs land in evals/runs/<stamp>/<case>/ with prompt.txt, answer.md, grading.json, timing.json
and the seeded data dir, plus a summary.md at the top.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RUNS = HERE / "runs"
PY = sys.executable
CASES = json.loads((HERE / "cases.json").read_text())

SANDBOX_NOTE = """You are running inside this repo's eval sandbox. REEL_DATA points at a throwaway data dir that was seeded for this case; the skills apply exactly as written, with three exceptions:
- do not run `python3 reel.py ui` (it would open a browser on the real server): use `python3 reel.py jobs wait --timeout-minutes 1` and `python3 reel.py jobs next` instead, and never open a browser;
- there is no video file, so pass `--centre` to `plan`;
- there is no user to wait for: finish the job, mark it `jobs done`, write the short report you would give the user, and stop."""


def _sh(cmd: list[str], env: dict | None = None, timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=REPO, env={**os.environ, **(env or {})}, capture_output=True, text=True, timeout=timeout)


def seed(data_dir: Path, spec: dict) -> dict:
    cmd = [PY, str(HERE / "harness.py"), "seed", str(data_dir)]
    if spec.get("analysed"):
        cmd.append("--analysed")
    if spec.get("video"):
        cmd.append("--video")
    if spec.get("queue"):
        cmd += ["--queue", spec["queue"]]
    r = _sh(cmd)
    if r.returncode:
        raise SystemExit(f"seed failed: {r.stderr}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def grade(data_dir: Path, g: dict, job: int | None, answer_file: Path | None) -> list[dict]:
    cmd = [PY, str(HERE / "harness.py"), "grade", str(data_dir), g["name"]]
    if "count" in g:
        cmd += ["--count", str(g["count"])]
    if "analysts" in g:
        cmd += ["--analysts", g["analysts"]]
    if "rollup" in g:
        cmd += ["--name", g["rollup"]]
    if g.get("job") == "$job" and job:
        cmd += ["--job", str(job)]
    if answer_file and answer_file.exists():
        cmd += ["--answer-file", str(answer_file)]
    r = _sh(cmd)
    if not r.stdout.strip():
        raise SystemExit(f"grader failed: {r.stderr}")
    return json.loads(r.stdout)


# -------- guardrails (no LLM) --------------------------------------------------


def framing_checks() -> list[tuple[str, bool, str]]:
    """Pure checks on a synthetic two-person clip: host (S1, right) asks 0–4 s, a 0.8 s host "yeah" at 9 s inside the
    guest's (S0, left) answer 4–16 s; one split-screen shot. No files, no ffmpeg."""
    sys.path.insert(0, str(REPO))
    from reel import framing as FR
    def w(a, b, spk):
        return {"w": "x", "start": a, "end": b, "speaker": spk}
    words = [w(0.0, 4.0, "S1"), w(4.1, 9.0, "S0"), w(9.0, 9.8, "S1"), w(9.8, 16.0, "S0")]
    plan = {"speaker_sides": {"sides": {"S0": "L", "S1": "R"}}, "speaker_seats": {"S0": 0.27, "S1": 0.73}}
    entry = {"mode": "speaker", "aspect": "9x16", "shots": [{"t0": 0.0, "t1": 16.0, "seats": [0.26, 0.74]}], "keyframes": []}
    c = {"id": "c", "in": 0.0, "out": 16.0, "cuts": []}
    segs = FR.resolve_segments(c, entry, words, plan)
    got = [(s["target"], s["x"]) for s in segs]
    out = [("G8 framing: host then guest, on their own seats, the 0.8 s 'yeah' ignored",
            got == [("S1", 0.74), ("S0", 0.26)], str(got))]
    segs = FR.resolve_segments({**c, "framing_rules": {"reactions": True, "react_min": 0.5}}, entry, words, plan)
    out.append(("G8 framing: reaction shots on → the listener gets the frame for the 'yeah'",
                [s["target"] for s in segs] == ["S1", "S0", "S1", "S0"], str([(s["t0"], s["target"]) for s in segs])))
    segs = FR.resolve_segments({**c, "framing_rules": {"lead": 0.3}}, entry, words, plan)
    out.append(("G8 framing: a 0.3 s lead cuts to the guest 0.3 s before he speaks", abs(segs[1]["t0"] - 3.8) < 1e-6, str(segs[1]["t0"])))
    ov = {**c, "framing_overrides": [{"t0": 6.0, "t1": 8.0, "layout": "stacked"}, {"t0": 12.0, "t1": 14.0, "target": "custom", "x": 0.5}]}
    segs = FR.resolve_segments(ov, entry, words, plan)
    shape = [(s["t0"], s["t1"], s["layout"], s["target"], s["source"]) for s in segs]
    out.append(("G8 framing: overrides split the auto segments and win inside their span", shape == [
        (0.0, 4.1, "single", "S1", "auto"), (4.1, 6.0, "single", "S0", "auto"), (6.0, 8.0, "stacked", "S0", "manual"),
        (8.0, 12.0, "single", "S0", "auto"), (12.0, 14.0, "single", "custom", "manual"), (14.0, 16.0, "single", "S0", "auto")], str(shape)))
    top, bottom = FR.stacked_seats(segs[2], entry, plan)
    out.append(("G8 framing: two-up puts the left seat on top by default", (top, bottom) == (0.26, 0.74), f"{top}, {bottom}"))
    cut = {**c, "cuts": [[5.0, 10.0]]}
    segs = FR.resolve_segments(cut, entry, words, plan)
    out.append(("G8 framing: nothing is framed inside a cut", all(not (5.0 < s["t0"] < 10.0) for s in segs) and all(s["t1"] <= 5.0 or s["t0"] >= 10.0 for s in segs), str([(s["t0"], s["t1"]) for s in segs])))
    one = FR.resolve_segments({**c, "framing_mode": "centre"}, entry, words, plan)
    out.append(("G8 framing: centre mode is one centred segment", [s["target"] for s in one] == ["centre"], str(one)))
    out += zoom_checks(FR, c, entry, words, plan)
    out += text_checks(FR, words, plan)
    out += motion_checks(FR)
    return out


def text_checks(FR, words: list, plan: dict) -> list[tuple[str, bool, str]]:
    """OCR rows → a text shot with its box; the auto rule turns it into Fit + zoom; the page's resolver agrees."""
    from reel.textshots import read_shot
    def row(text, block, x, y, w=60, h=22, conf=91):
        return {"text": text, "conf": conf, "block": block, "x": x, "y": y, "w": w, "h": h}
    doc = [row("LOGO", 1, 1700, 50)] + [row(f"word{i}", 2, 200 + 110 * (i % 12), 400 + 40 * (i // 12)) for i in range(36)]
    caption = [row(f"CAP{i}", 3, 300 + 90 * i, 915) for i in range(8)] + [row(f"handle{i}", 5, 200 + 200 * i, 980) for i in range(6)]
    d, cp = read_shot(doc, 1920, 1080), read_shot(caption, 1920, 1080)
    out = [("G8 text: a document is a text shot, boxed on its body (the corner logo left out)",
            d.get("box") == [round(200 / 1920, 4), round(400 / 1080, 4), round((200 + 110 * 11 + 60) / 1920, 4), round((400 + 40 * 2 + 22) / 1080, 4)],
            str(d)),
           ("G8 text: a photo caption and the social-handles bar in the bottom band are not", "box" not in cp and cp["words"] == 0, str(cp))]
    from reel.textshots import content_box
    W, H = 320, 180
    def frame(paint):
        g = bytearray(W * H)
        for x0, y0, x1, y1, v in paint:
            for y in range(int(y0 * H), int(y1 * H)):
                g[y * W + int(x0 * W):y * W + int(x1 * W)] = bytes([v]) * (int(x1 * W) - int(x0 * W))
        return bytes(g)
    photo = frame([(0.25, 0.2, 0.75, 0.8, 120), (0.85, 0.04, 0.95, 0.1, 230), (0.1, 0.92, 0.9, 0.96, 200), (0.02, 0.5, 0.04, 0.53, 180)])
    dark_set = frame([(0, 0, 1, 1, 12), (0.3, 0.2, 0.6, 1, 90)])
    full = frame([(0, 0, 1, 1, 100)])
    pb, db, fb = content_box(photo, W, H), content_box(dark_set, W, H), content_box(full, W, H)
    out.append(("G8 text: a photo on black is boxed — not stretched by the corner logo, the handles bar or a stray icon",
                pb == [0.25, 0.2, 0.75, 0.8], str(pb)))
    out.append(("G8 text: a dark set is not black bars, and a full frame has no content box", db is None and fb is None, f"{db} {fb}"))
    wide_lines, card = FR.text_zoom([0.099, 0.3694, 0.8979, 0.638]), FR.text_zoom([0.39, 0.277, 0.622, 0.513])
    out.append(("G8 text: Fit + zoom holds the whole block — full-width lines barely zoom, a small card caps at 2×",
                wide_lines[2] == 1.09 and card[2] == FR.TEXT_SCALE_MAX, f"{wide_lines} {card}"))
    box = [0.39, 0.277, 0.622, 0.513]
    entry = {"mode": "face", "aspect": "9x16", "keyframes": [], "text_read": 1,
             "shots": [{"t0": 0.0, "t1": 5.0}, {"t0": 5.0, "t1": 10.0, "text": {"words": 9, "box": box}}, {"t0": 10.0, "t1": 16.0}]}
    c = {"id": "t", "in": 0.0, "out": 16.0, "cuts": []}
    def shape(segs):
        return [(round(s["t0"], 3), round(s["t1"], 3), s["layout"], s.get("scale"), bool(s.get("text")), s["source"]) for s in segs]
    zoom = shape(FR.resolve_segments(c, entry, [], plan))
    fit = shape(FR.resolve_segments({**c, "framing_rules": {"text_shots": "fit"}}, entry, [], plan))
    off = shape(FR.resolve_segments({**c, "framing_rules": {"text_shots": "off"}}, entry, [], plan))
    out.append(("G8 text: the text shot becomes Fit + zoom (2×), `fit` a plain Fit, `off` leaves it single",
                zoom[1] == (5.0, 10.0, "wide", 2.0, True, "auto") and fit[1] == (5.0, 10.0, "wide", None, True, "auto")
                and all(s[2] == "single" for s in off), f"{zoom} | {fit} | {off}"))
    ov = shape(FR.resolve_segments({**c, "framing_overrides": [{"t0": 5.0, "t1": 10.0, "layout": "single", "target": "face"}]}, entry, [], plan))
    out.append(("G8 text: an override on a text shot owns its zoom (no inherited scale)",
                ov[1] == (5.0, 10.0, "single", None, False, "manual"), str(ov)))
    node = shutil.which("node")
    if node:
        src = (REPO / "ui" / "app.js").read_text()
        js = src[src.index("const FR_LAYOUTS"):src.index("function resolveSegments(c)")]
        cases = [c, {**c, "framing_rules": {"text_shots": "fit"}}, {**c, "framing_rules": {"text_shots": "off"}},
                 {**c, "framing_overrides": [{"t0": 5.0, "t1": 10.0, "layout": "single", "target": "face"}]},
                 {**c, "cuts": [[6.0, 7.0]], "framing_overrides": [{"t0": 12.0, "t1": 14.0, "layout": "wide", "target": "custom", "x": 0.3, "scale": 1.5, "y": 0.4}]}]
        prog = ("const clamp = (v, a, b) => Math.min(Math.max(v, a), b);\n"
                "const SPRINGS = { snappy: [14, 0.9], default: [8, 0.92], heavy: [5, 0.98] };\n"
                "function keptRanges(c) { const out = []; let cur = c.in; for (const [a, b] of [...(c.cuts || [])].sort((p, q) => p[0] - q[0])) { if (a > cur) out.push([cur, Math.min(a, c.out)]); cur = Math.max(cur, b); } if (cur < c.out) out.push([cur, c.out]); return out.length ? out : [[c.in, c.out]]; }\n"
                f"const S = {{ state: {{ plan: {json.dumps({**plan, 'candidates': {'t': entry}})}, video: {{ width: 1920, height: 1080 }} }}, words: [] }};\n"
                + js + f"\nprocess.stdout.write(JSON.stringify({json.dumps(cases)}.map((c) => resolveSegmentsRaw({{ aspect: '9x16', ...c }}))));")
        proc = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
        try:
            key = lambda s: (round(s["t0"], 3), round(s["t1"], 3), s["layout"], s.get("target"), s.get("x"), s.get("scale"), s.get("y"), bool(s.get("text")), s["source"])  # noqa: E731
            js_segs = [[key(s) for s in segs] for segs in json.loads(proc.stdout)]
            py_segs = [[key(s) for s in FR.resolve_segments({"aspect": "9x16", **cc}, {**entry, "aspect": "9x16"}, [], {**plan, "candidates": {"t": entry}})] for cc in cases]
            ok, ev = js_segs == py_segs, ("same segments" if js_segs == py_segs else f"js {js_segs} vs py {py_segs}")
        except (ValueError, KeyError, TypeError):
            ok, ev = False, proc.stderr[-400:]
        out.append(("G8 text: the review page's segment resolver (ui/app.js) matches the renderer's on text shots, zoom and cuts", ok, ev))
    return out


def zoom_checks(FR, c: dict, entry: dict, words: list, plan: dict) -> list[tuple[str, bool, str]]:
    """Zoom fields: scale / y / bg on overrides — carried, clamped, validated, and a zoom box that keeps the aspect."""
    from reel.candidates import clean_overrides
    ov = {**c, "framing_overrides": [{"t0": 6.0, "t1": 8.0, "target": "custom", "x": 0.4, "scale": 1.6, "y": 0.6},
                                     {"t0": 10.0, "t1": 12.0, "layout": "wide", "bg": "black"},
                                     {"t0": 13.0, "t1": 14.0, "scale": 9, "y": -2}]}
    segs = {s["t0"]: s for s in FR.resolve_segments(ov, entry, words, plan)}
    z, wd, big = segs.get(6.0, {}), segs.get(10.0, {}), segs.get(13.0, {})
    out = [("G8 framing: a zoom override carries scale and y; a wide one its black fill",
            (z.get("scale"), z.get("y"), wd.get("layout"), wd.get("bg")) == (1.6, 0.6, "wide", "black"),
            f"{z.get('scale')}, {z.get('y')}, {wd.get('layout')}, {wd.get('bg')}"),
           ("G8 framing: scale clamps to 1–3 and y to 0–1", (big.get("scale"), big.get("y")) == (FR.SCALE_MAX, 0.0),
            f"{big.get('scale')}, {big.get('y')}"),
           ("G8 framing: auto segments and neutral overrides carry no zoom fields",
            not any(k in s for s in FR.resolve_segments(c, entry, words, plan) for k in ("scale", "y", "bg")), "")]
    w, h, x, y = FR.zoom_box(1920, 1080, 608, 1080, 0.4 * 1920, 2.0, 0.6)
    out.append(("G8 framing: a 2× zoom box keeps 9:16, sits inside the frame, centred where asked",
                (w, h) == (304, 540) and 0 <= x <= 1920 - w and 0 <= y <= 1080 - h and abs(x + w / 2 - 768) <= 2 and abs(y + h / 2 - 648) <= 2,
                f"{w}x{h} at {x},{y}"))
    w, h, x, y = FR.zoom_box(1920, 1080, 608, 1080, 1900, 2.0, 1.0)
    out.append(("G8 framing: a zoom box at the corner is pushed back inside", (x + w, y + h) == (1920, 1080), f"{x + w}, {y + h}"))
    from reel.render import layout_filters
    fit = layout_filters({"t0": 0, "t1": 1, "layout": "wide", "target": "custom", "x": 0.5, "scale": 2.0, "y": 0.5, "bg": "black"},
                         {"width": 1920, "height": 1080}, None, {}, "9x16", (1080, 1920), "i", "o", REPO, 0)
    out.append(("G8 framing: Fit + zoom crops a 16:9 region (960×540, centred) and letterboxes it on black",
                len(fit) == 1 and "crop=960:540:480:270," in fit[0] and "pad=1080:1920" in fit[0], fit[0][:120]))
    cleaned = clean_overrides([{"t0": 1, "t1": 2, "scale": "2", "y": 5, "bg": "pink"}, {"t0": 3, "t1": 4, "scale": 1, "bg": "black"}], 0, 16)
    out.append(("G8 framing: clean_overrides keeps valid zoom fields and drops the rest",
                [{k: o.get(k) for k in ("scale", "y", "bg")} for o in cleaned] == [{"scale": 2.0, "y": 1.0, "bg": None}, {"scale": None, "y": None, "bg": "black"}],
                str(cleaned)))
    node = shutil.which("node")
    if node:
        src = (REPO / "ui" / "app.js").read_text()
        js = src[src.index("const FR_BG"):src.index("function frSides")]
        cases = [(1920, 1080, 608, 1080, 768.0, 2.0, 0.6), (1920, 1080, 608, 1080, 1900.0, 1.6, 1.0), (3840, 2160, 1216, 2160, 100.0, 2.5, 0.2)]
        prog = ("const clamp = (v, a, b) => Math.min(Math.max(v, a), b);\n" + js +
                f"\nprocess.stdout.write(JSON.stringify({json.dumps(cases)}.map((a) => zoomBox(...a))));")
        proc = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
        try:
            jb = [(b["w"], b["h"], b["x"], b["y"]) for b in json.loads(proc.stdout)]
            pb = [FR.zoom_box(*a) for a in cases]
            ok, ev = jb == pb, f"js {jb} vs py {pb}"
        except (ValueError, KeyError, TypeError):
            ok, ev = False, proc.stderr[-300:]
        out.append(("G8 framing: the review page's zoom box (ui/app.js) matches the renderer's", ok, ev))
    return out


def prep_checks() -> list[tuple[str, bool, str]]:
    """scripts/make_test_shoot.py builds seven files from five devices with offsets we know; ingest must find them,
    and the export must read back frame-exact through the independent readers."""
    import tempfile
    if not shutil.which("ffmpeg"):
        return [("G11 prep: ffmpeg present", False, "ffmpeg not found")]
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "card"
        made = json.loads(subprocess.run([sys.executable, str(REPO / "scripts" / "make_test_shoot.py"), str(folder)],
                                         capture_output=True, text=True, check=True).stdout)
        env_data = os.environ.get("REEL_DATA")
        os.environ["REEL_DATA"] = str(Path(tmp) / "data")
        try:
            import importlib
            sys.path.insert(0, str(REPO))
            from reel import db as DB
            importlib.reload(DB)
            from reel import shoot as SH
            importlib.reload(SH)
            d, data = SH.add(folder, name="guardrail shoot", say=lambda *a: None)
            by = {s["name"]: s for s in data["sources"]}
            want = made["expect_offsets"]
            got = {k: by[k]["start"] for k in want}
            out.append(("G11 prep: audio sync finds the iPhone (+1.84 s) and the lav (−0.62 s) within one frame",
                        all(v is not None and abs(v - want[k]) < 0.02 for k, v in got.items()), str(got)))
            roles = {k: by[k]["role"] for k in by}
            out.append(("G11 prep: devices and roles — main camera, iPhone angle, lav dialogue, GoPro/drone/360 as b-roll",
                        roles.get("C0001.MP4") == "main" and roles.get("IMG_4412.MOV") == "angle" and roles.get("ZOOM0007.WAV") == "dialogue"
                        and roles.get("GX010045.MP4") == roles.get("GX020045.MP4") == "broll" and roles.get("DJI_0042.MP4") == "broll"
                        and by["VID_20260920_100900_00_001.insv"]["device"] == "insta360" and by["IMG_4412.MOV"]["device"] == "iphone",
                        str(roles)))
            g1, g2 = by["GX010045.MP4"], by["GX020045.MP4"]
            out.append(("G11 prep: GoPro chapters are one recording, laid end to end; DJI telemetry and the 360 proxy are read",
                        g1["group"] == g2["group"] and g2["start"] is not None and abs(g2["start"] - (g1["start"] + g1["duration"])) < 0.05
                        and list((by["DJI_0042.MP4"]["sidecar"].get("gps") or {}).get("start") or []) == [10.0046, 20.0012]
                        and "proxy" in by["VID_20260920_100900_00_001.insv"]["sidecar"], f"{g1['group']}/{g2['group']} {by['DJI_0042.MP4']['sidecar'].get('gps')}"))
            if shutil.which("uv"):
                from reel import prep as P
                importlib.reload(P)
                n_tl = 2
                if made.get("expect_retakes"):
                    sp = P.speech_prep(d, data, say=lambda *a: None)
                    SH.save(d, data)
                    gone = [r["text"] for r in sp["removed"] if r["kind"] != "pause"]
                    nw = lambda t: [P.norm(w) for w in t.split() if P.norm(w)]   # noqa: E731
                    hit = all(any(nw(g)[:len(nw(e))] == nw(e) for g in gone) for e in made["expect_retakes"])
                    pause = any(r["kind"] == "pause" and 2.0 < r["b"] - r["a"] + 2 * P.PAUSE_KEEP < 3.5 for r in sp["removed"])
                    kept = [s_["text"] for s_ in sp["sentences"] if not any(r["a"] <= s_["start"] < r["b"] for r in sp["removed"])]
                    out.append(("G11 prep: speech — both retakes go (the later take stays), the 2.6 s pause is tightened",
                                hit and len(gone) == 2 and pause and any("is simple" in k for k in kept) and any("not once" in k for k in kept),
                                f"removed {gone}; pause {pause}"))
                    n_tl = 3
                res = SH.export(d, say=lambda *a: None)
                oks = [(t["timeline"], (t.get("verify") or {}).get("ok")) for t in res["timelines"]]
                out.append((f"G11 prep: all {n_tl} prepped timelines (FCPXML 1.8 + FCP7 XML) read back frame-exact by the independent readers",
                            len(oks) == n_tl and all(ok for _, ok in oks), str(oks)))
                pod = Path(tmp) / "podcast"
                made_p = json.loads(subprocess.run([sys.executable, str(REPO / "scripts" / "make_test_podcast.py"), str(pod)],
                                                   capture_output=True, text=True, check=True).stdout)
                dp, datap = SH.add(pod, name="guardrail podcast", say=lambda *a: None)
                an = P.angles_prep(dp, datap, say=lambda *a: None)
                truth = [(t["who"], t["a"]) for t in made_p["turns"]]
                mic_of = {an["turns"][0]["mic"]: "A"} if an["turns"] else {}
                got = [(mic_of.get(t["mic"], "B"), t["a"]) for t in an["turns"]]
                ok = len(got) == len(truth) and all(w == tw and (i == 0 or abs(a - ta) < 0.2) for i, ((w, a), (tw, ta)) in enumerate(zip(got, truth)))
                out.append(("G11 prep: angles — a two-lav podcast gives every speaker turn within 0.2 s, from one stereo recorder",
                            ok, f"got {got} want {truth}"))
        except (RuntimeError, subprocess.CalledProcessError) as exc:
            out.append(("G11 prep: ran to the end", False, f"{exc}"[-300:]))
        finally:
            if env_data is None:
                os.environ.pop("REEL_DATA", None)
            else:
                os.environ["REEL_DATA"] = env_data
            importlib.reload(DB)
    return out


def harness_checks() -> list[tuple[str, bool, str]]:
    """Pure checks, no ffmpeg: a synthetic workspace with one clip and a probes.json as `selfcheck pack` writes it."""
    import tempfile
    sys.path.insert(0, str(REPO))
    from reel import brand as BR, edl as E, selfcheck as SC
    from reel.workspace import Workspace
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        ws = Workspace(Path(tmp) / "reel")
        c = {"id": "c01", "in": 100.0, "out": 130.0, "cuts": [[110.0, 112.0]], "title": "A title", "status": "approve"}
        ws.write_json(ws.candidates, {"version": 1, "candidates": [c]})
        ws.write_json(SC.root(ws) / "probes.json", {"clips": {"c01": [{"ot": ot, "t": 100 + ot, "why": "x"} for ot in (0.0, 0.5, 1.5, 3.0)]}})
        ev = lambda ot: [{"ot": ot, "note": "seen"}]   # noqa: E731
        good = {"clips": {"c01": {"scores": {a: {"score": 8, "evidence": ev(0.5)} for a in SC.ASPECTS},
                                  "fixes": [{"type": "trim_in", "t": 100.4}]}}}
        out.append(("G10 self-check: a well-formed envelope is accepted", SC.validate(ws, good) == [], str(SC.validate(ws, good))))
        bad = json.loads(json.dumps(good))
        bad["clips"]["c01"]["scores"]["framing"]["evidence"] = ev(7.7)
        errs = SC.validate(ws, bad)
        out.append(("G10 self-check: evidence at a time no still was rendered for is refused", any("7.7" in e for e in errs), str(errs)))
        bad = json.loads(json.dumps(good))
        bad["clips"]["c01"]["fixes"] = [{"type": "trim_in", "t": 100.4}] * 4 + [{"type": "caption", "size": "xl"}]
        errs = SC.validate(ws, bad)
        out.append(("G10 self-check: more than 3 fixes, or a caption value the renderer lacks, is refused",
                    any("at most 3" in e for e in errs) and any("size" in e for e in errs), str(errs)))
        res = SC.save(ws, good, apply=True)
        c2 = ws.read_json(ws.candidates)["candidates"][0]
        out.append(("G10 self-check: --apply folds the fix into candidates.json and never writes approved.json",
                    c2["in"] == 100.4 and not ws.approved.exists() and res["round"] == 1, f"in={c2['in']}"))
        kit = {"palette": {"text": "#FFFFFF", "highlight": "#FFD400", "accent": "#FF5A36", "bg": "#0B0B0D"},
               "fonts": {"caption": "Arial Black", "title": "Impact"}}
        weak = {**kit, "palette": {**kit["palette"], "text": "#555555"}}
        out.append(("G10 brand: a legible kit passes; grey text on near-black is refused on contrast",
                    BR.validate(kit) == [] and any("contrast" in e for e in BR.validate(weak)), str(BR.validate(weak))))
        segs = [{"t0": 100.0, "t1": 130.0, "layout": "single", "target": "face", "x": None}]
        plain = E.compile_clip(ws, c, segs, 600.0)
        fancy = E.compile_clip(ws, {**c, "overlay": {"title": "spring", "sfx": True}}, segs, 600.0)
        fx = next((t["clips"] for t in fancy["tracks"] if t["kind"] == "sfx"), [])
        out.append(("G10 EDL: a plain clip routes to ffmpeg; a spring title + SFX routes to the overlay pass",
                    plain["render"]["backend"] == "ffmpeg" and fancy["render"]["backend"] == "ffmpeg+overlay"
                    and [f["name"] for f in fx] == ["pop", "whoosh"] and E.validate(fancy) == [],
                    f"{plain['render']} {fancy['render']} {fx}"))
        # G10 visuals: validation against the words, inheritance order, routing, the zoom expression
        from reel import visuals as VIS
        words = [{"w": "यह", "start": 120.0, "end": 120.4}, {"w": "काम", "start": 120.4, "end": 120.7}, {"w": "हुआ।", "start": 120.7, "end": 121.0}]
        cv = {**c, "visuals": [
            {"id": "V-01", "kind": "kinetic", "t0": 120.0, "t1": 121.0, "set": {"text": "यह काम हुआ", "shake": 0.3}},
            {"id": "V-02", "kind": "kinetic", "t0": 120.0, "t1": 121.0, "set": {"text": "something never said"}},
            {"id": "P-01", "kind": "punch", "t0": 100.5, "t1": 102.0, "set": {"zoom": 3.0}},
            {"id": "V-03", "kind": "bio", "t0": 111.0, "t1": 113.0, "set": {"name": "X"}},
            {"id": "V-04", "kind": "confetti", "t0": 101.0, "t1": 102.0}]}
        kept_v, why_v = VIS.clean(cv, words)
        out.append(("G10 visuals: a kinetic phrase must be what is said; out-of-range values, cut spans and unknown kinds are refused",
                    [v["id"] for v in kept_v] == ["P-01", "V-01"] and kept_v[0]["set"] == {} and len(why_v) == 4,
                    f"{[v['id'] for v in kept_v]} {why_v}"))
        vals, src = VIS.resolve({"kind": "kinetic", "set": {"highlight": "#FF5A36"}},
                                {"palette": {"text": "#FFFFFF", "highlight": "#FFD400"}, "fonts": {"caption": "Arial Black"}},
                                {"kinetic": {"shake": 0.4}})
        out.append(("G10 visuals: house → brand kit → apply-all → set here, and each value says where it came from",
                    vals["highlight"] == "#FF5A36" and src["highlight"] == "here" and src["face"] == "brand" and vals["face"] == "Arial Black"
                    and src["shake"] == "all" and src["y"] == "house", str(src)))
        withv = E.compile_clip(ws, {**c, "visuals": kept_v}, segs, 600.0)
        kinds = {t["kind"] for t in withv["tracks"]}
        z = VIS.zoom_expr([{"a": 1.0, "b": 3.0, "zoom": 1.2, "out": 0.4, "spring": "default"}])
        ev = lambda t: eval(z.replace("gte", "_g").replace("exp", "_e").replace("cos", "_c").replace("sin", "_s").replace("t", str(t)).replace("_g(", "gte(").replace("_e(", "exp(").replace("_c(", "cos(").replace("_s(", "sin("),   # noqa: E731
                             {"gte": lambda a, b: float(a >= b), "exp": __import__("math").exp, "cos": __import__("math").cos, "sin": __import__("math").sin})
        out.append(("G10 visuals: punch-ins route to the overlay pass; the zoom expression is 1 outside, ~1.2 held, back to 1 after",
                    "motion" in kinds and withv["render"]["backend"] == "ffmpeg+overlay" and abs(ev(0.5) - 1) < 1e-6
                    and abs(ev(2.4) - 1.2) < 0.01 and abs(ev(4.5) - 1) < 0.01, f"{sorted(kinds)} z(0.5)={ev(0.5):.3f} z(2.4)={ev(2.4):.3f} z(4.5)={ev(4.5):.3f}"))
        broken = json.loads(json.dumps(plain)); broken["tracks"][0]["clips"][1]["at"] = 1.0
        out.append(("G10 EDL: overlapping clips on a track are refused", any("overlap" in e for e in E.validate(broken)),
                    str(E.validate(broken))))
    return out


def motion_checks(FR) -> list[tuple[str, bool, str]]:
    """Spring crop motion: a pan, a hold, a hard cut (the planner's 20 ms pair), another pan."""
    kfs = [{"t": 0.0, "x": 300, "y": 0}, {"t": 2.0, "x": 300, "y": 0}, {"t": 3.2, "x": 620, "y": 0},
           {"t": 5.98, "x": 620, "y": 0}, {"t": 6.0, "x": 700, "y": 0}, {"t": 8.0, "x": 700, "y": 0}, {"t": 8.6, "x": 320, "y": 0}]
    entry = {"keyframes": kfs, "crop": {"w": 608, "h": 1080}}
    lin = lambda t: FR.x_at(entry, t)            # noqa: E731
    spr = lambda t: FR.spring_x(entry, t)        # noqa: E731
    vel = lambda f, t: (f(t + 0.01) - f(t - 0.01)) / 0.02   # noqa: E731
    jump_lin, jump_spr = abs(vel(lin, 2.02) - vel(lin, 1.98)), abs(vel(spr, 2.02) - vel(spr, 1.98))
    out = [("G8 motion: the spring eases into a pan where linear jumps to full speed",
            jump_spr < jump_lin / 5, f"velocity jump at the pan start: linear {jump_lin:.0f} px/s, spring {jump_spr:.0f} px/s"),
           ("G8 motion: settled on the target 0.8 s after the pan ends", abs(spr(4.0) - 620) < 1.0, f"{spr(4.0):.2f}"),
           ("G8 motion: the hard cut stays hard (no spring crosses it)", abs(spr(6.0) - 700) < 1.0 and abs(spr(5.97) - 620) < 1.0,
            f"5.97 → {spr(5.97):.1f}, 6.0 → {spr(6.0):.1f}")]
    sp = FR.sprung_entry(entry)
    same = FR.sprung_entry(entry) == sp
    out.append(("G8 motion: sprung keyframes are deterministic and follow the spring within 0.5 px",
                same and all(abs(FR.x_at(sp, t / 30) - spr(t / 30)) < 0.5 for t in range(0, 300)), f"{len(sp['keyframes'])} keyframes"))
    node = shutil.which("node")
    if node:
        src = (REPO / "ui" / "app.js").read_text()
        js = src[src.index("const SPRINGS"):src.index("function motionEntry")]
        prog = js + f"\nprocess.stdout.write(JSON.stringify(sprungEntry({json.dumps(entry)}, 'default')));"
        proc = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
        try:
            jk = json.loads(proc.stdout)["keyframes"]
            ok = len(jk) == len(sp["keyframes"]) and all(abs(a["t"] - b["t"]) < 1e-3 and abs(a["x"] - b["x"]) < 0.5
                                                         for a, b in zip(jk, sp["keyframes"]))
            ev = f"js {len(jk)} vs py {len(sp['keyframes'])} keyframes"
        except (ValueError, KeyError):
            ok, ev = False, proc.stderr[-300:]
        out.append(("G8 motion: the review page's spring (ui/app.js) matches the renderer's", ok, ev))
    return out


def gate_checks(env: dict, data: Path) -> list[tuple[str, bool, str]]:
    """Approval gates (reel/gates.py): the CLI on the seeded data dir, the routes on a throwaway server."""
    import socket
    import sqlite3
    import urllib.error
    import urllib.request
    out = []
    run_dir = data / "xv-run"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "script.md").write_text("# Script\n\nline one\n")
    (run_dir / "board.png").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(200))
    (data / "secret.txt").write_text("not registered")
    con = sqlite3.connect(data / "app.db")
    has = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gates'").fetchone()
    cols = [r[1] for r in con.execute("PRAGMA table_info(gates)")]
    con.close()
    out.append(("G12 gates: the migration creates the gates table with every column",
                bool(has) and {"run", "step", "title", "summary", "artifacts_json", "run_dir", "status", "note", "created_at", "decided_at", "job_id"} <= set(cols), str(cols)))

    def gate(*a: str) -> subprocess.CompletedProcess:
        return _sh([PY, "reel.py", "gate", *a], env)

    def line(r: subprocess.CompletedProcess) -> dict:
        return json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}

    base = ["--run", "explainer/01", "--title", "The script"]
    r = gate("open", *base, "--step", "scirpt")
    out.append(("G12 gates: a misspelt step is refused with a did-you-mean", r.returncode != 0 and "did you mean 'script'" in r.stderr, r.stderr.strip()[-120:]))
    r = gate("open", *base, "--step", "script", "--artifact", f"Folder={run_dir}")
    r2 = gate("open", *base, "--step", "script", "--artifact", f"Gone={run_dir / 'nope.mp4'}")
    out.append(("G12 gates: a folder or a missing file as an artifact is refused, with the fix",
                r.returncode == 2 and "is a folder" in r.stderr and r2.returncode == 2 and "no file at" in r2.stderr, (r.stderr + r2.stderr).strip()[:160]))
    first = line(gate("open", *base, "--step", "script", "--artifact", f"Script={run_dir / 'script.md'}", "--run-dir", str(run_dir)))
    second = line(gate("open", *base, "--step", "script", "--summary", "**v2**", "--artifact", f"Script={run_dir / 'script.md'}",
                       "--artifact", f"Board={run_dir / 'board.png'}", "--run-dir", str(run_dir)))
    shown = line(gate("show", str(first.get("gate", 0))))
    out.append(("G12 gates: open prints {schema_version, gate, url}; a second open of the same run+step cancels the first",
                first.get("schema_version") == 1 and second.get("url", "").endswith("#/explainers/explainer%2F01")
                and shown.get("status") == "cancelled", f"{first} {second} first={shown.get('status')}"))
    r = gate("wait", str(second["gate"]), "--timeout", "0.5")
    out.append(("G12 gates: wait times out with exit 4 while the gate is pending", r.returncode == 4 and line(r).get("status") == "timeout", f"rc={r.returncode} {r.stdout.strip()[:100]}"))
    r = gate("wait", str(first["gate"]), "--timeout", "1")
    out.append(("G12 gates: wait on a cancelled gate exits 3", r.returncode == 3 and line(r).get("status") == "cancelled", f"rc={r.returncode}"))

    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0))
        port = s_.getsockname()[1]
    srv = subprocess.Popen([PY, "reel.py", "serve", "--port", str(port)], cwd=REPO, env={**os.environ, **env},
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"

    def req(path: str, body: dict | None = None, ctype: str = "application/json") -> tuple[int, bytes, dict]:
        rq = urllib.request.Request(url + path, data=json.dumps(body).encode() if body is not None else None,
                                    headers={"Content-Type": ctype} if body is not None else {})
        try:
            with urllib.request.urlopen(rq, timeout=10) as resp:
                return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), dict(exc.headers)

    try:
        for _ in range(60):
            try:
                if req("/api/state")[0] == 200:
                    break
            except OSError:
                time.sleep(0.25)
        gid = second["gate"]
        st, b, _ = req("/api/gates?run=explainer/01")
        lst = json.loads(b or b"{}")
        steps = {s["step"]: s["status"] for x in lst.get("runs", []) for s in x["steps"] if x["run"] == "explainer/01"}
        out.append(("G12 gates: GET /api/gates lists newest first with a runs summary (latest status per step)",
                    st == 200 and [g["id"] for g in lst["gates"]][:2] == [gid, first["gate"]] and steps == {"script": "pending"}, f"{st} {steps}"))
        st0, _, h0 = req(f"/api/gates/{gid}/artifact/0")
        st1, b1, _ = req(f"/api/gates/{gid}/artifact/1")
        st2, _, _ = req(f"/api/gates/{gid}/artifact/2")
        st3, _, _ = req(f"/api/gates/{gid}/artifact/-1")
        st4, b4, _ = req(f"/api/gates/{gid}/artifact/0/../../../secret.txt")
        out.append(("G12 gates: the artifact route serves only registered files by index (sandboxed); out of range, negative and traversal never reach disk",
                    st0 == 200 and h0.get("Content-Security-Policy") == "sandbox" and st1 == 200 and b1.startswith(b"\x89PNG")
                    and st2 == 404 and st3 == 404 and st4 == 404 and b"not registered" not in b4, f"{st0} {st1} {st2} {st3} {st4}"))
        rq = urllib.request.Request(f"{url}/api/gates/{gid}/artifact/1", headers={"Range": "bytes=0-7"})
        with urllib.request.urlopen(rq, timeout=10) as resp:
            rng = (resp.status, resp.headers.get("Content-Range"), len(resp.read()))
        out.append(("G12 gates: artifacts answer byte ranges (206) so <video> can scrub", rng == (206, "bytes 0-7/208", 8), str(rng)))
        st_t, _, _ = req(f"/api/gates/{gid}/decide", {"decision": "approved"}, ctype="text/plain")
        st_n, b_n, _ = req(f"/api/gates/{gid}/decide", {"decision": "changes", "note": " "})
        out.append(("G12 gates: decide refuses a non-JSON post (415) and changes without a note (400)", st_t == 415 and st_n == 400, f"{st_t} {st_n} {b_n[:80]}"))
        st, b, _ = req(f"/api/gates/{gid}/decide", {"decision": "changes", "note": "tighten the cold open"})
        dec = json.loads(b or b"{}")
        jl = (run_dir / "gates.jsonl").read_text().splitlines() if (run_dir / "gates.jsonl").exists() else []
        logged = json.loads(jl[-1]) if jl else {}
        r = _sh([PY, "reel.py", "jobs", "list", "--status", "queued", "--owner", "agent"], env)
        jobs_ = [j for j in json.loads(r.stdout or "[]") if j["kind"] == "explainer_gate"]
        out.append(("G12 gates: decide stores the job id, queues an explainer_gate agent job and appends gates.jsonl",
                    st == 200 and dec.get("status") == "changes" and jobs_ and jobs_[0]["id"] == dec.get("job_id")
                    and jobs_[0]["params"] == {"event": "gate", "gate": gid, "run": "explainer/01", "step": "script", "decision": "changes", "note": "tighten the cold open"}
                    and logged.get("schema_version") == 1 and logged.get("status") == "changes" and logged.get("gate") == gid and len(logged.get("artifacts", [])) == 2,
                    f"{st} job={dec.get('job_id')} jsonl={logged}"[:200]))
        r = _sh([PY, "reel.py", "jobs", "wait", "--timeout-minutes", "0.05"], env)
        hand = line(r)
        out.append(("G12 gates: jobs wait wakes with event 'gate' and the decision", hand.get("event") == "gate" and hand.get("decision") == "changes" and hand.get("gate") == gid, json.dumps(hand)[:120]))
        st, _, _ = req(f"/api/gates/{gid}/decide", {"decision": "approved"})
        out.append(("G12 gates: deciding twice is a 409", st == 409, str(st)))
        r = gate("wait", str(gid), "--timeout", "1")
        r_j = _sh([PY, "reel.py", "db", "query", f"select status from jobs where id={dec.get('job_id', 0)}", "--format", "json"], env)
        out.append(("G12 gates: wait on a changed gate exits 2 and marks its job done", r.returncode == 2 and line(r).get("note") == "tighten the cold open"
                    and '"done"' in r_j.stdout, f"rc={r.returncode} {r_j.stdout.strip()[:60]}"))
        third = line(gate("open", *base, "--step", "voice"))
        req(f"/api/gates/{third['gate']}/decide", {"decision": "approved"})
        r = gate("wait", str(third["gate"]), "--timeout", "1")
        out.append(("G12 gates: wait on an approved gate exits 0", r.returncode == 0 and line(r).get("status") == "approved", f"rc={r.returncode}"))
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=10)
        except subprocess.TimeoutExpired:
            srv.kill()
    return out


class Server:
    """`reel.py serve` on a free port over a seeded data dir, stopped on exit."""

    def __init__(self, env: dict, port: int | None = None):
        import socket
        if port is None:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
        self.port, self.env = port, env

    def __enter__(self) -> "Server":
        self.proc = subprocess.Popen([PY, "reel.py", "serve", "--port", str(self.port)], cwd=REPO, env={**os.environ, **self.env},
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                if self.req("GET", "/api/state")[0] == 200:
                    return self
            except OSError:
                time.sleep(0.25)
        self.__exit__()
        raise SystemExit("the server did not start")

    def __exit__(self, *exc) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def req(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, bytes]:
        import http.client
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            con.request(method, path, json.dumps(body).encode() if body is not None else None,
                        {**({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})})
            r = con.getresponse()
            return r.status, r.read()
        finally:
            con.close()


def origin_checks(env: dict) -> list[tuple[str, bool, str]]:
    """A page on another site, or a domain pointed at 127.0.0.1, gets a 403 on every verb. The page itself does not."""
    with Server(env) as s:
        mine = f"http://127.0.0.1:{s.port}"
        good = [s.req("GET", "/api/state")[0], s.req("GET", "/")[0], s.req("GET", "/api/channel", headers={"Host": f"localhost:{s.port}"})[0],
                s.req("GET", "/api/state", headers={"Origin": mine})[0]]
        post_ok = s.req("POST", "/api/channel", {}, {"Origin": mine})[0]          # reaches the handler, which wants a url
        bad = {}
        for why, h in (("foreign Host", {"Host": f"evil.example:{s.port}"}), ("Host without the port", {"Host": "127.0.0.1"}), ("foreign Origin", {"Origin": "https://evil.example"}),
                       ("null Origin", {"Origin": "null"}), ("another local port", {"Origin": "http://127.0.0.1:1"})):
            for verb, path, body in (("GET", "/api/state", None), ("GET", "/", None), ("POST", "/api/channel", {"url": "https://example.com/"})):
                bad[f"{why} {verb} {path}"] = s.req(verb, path, body, h)[0]
        other = {v: s.req(v, "/api/state", None, {"Origin": "https://evil.example"})[0] for v in ("HEAD", "OPTIONS", "PUT", "DELETE")}
        jobs = json.loads(s.req("GET", "/api/jobs?limit=50")[1])["jobs"]
    return [("G13 server: its own page and local tools are answered", good == [200] * 4 and post_ok == 400, f"{good} POST {post_ok}"),
            ("G13 server: a foreign Host or Origin gets 403 on GET and POST", set(bad.values()) == {403}, str({k: v for k, v in bad.items() if v != 403})),
            ("G13 server: other verbs never succeed for a foreign Origin", all(v >= 400 for v in other.values()), str(other)),
            ("G13 server: a refused POST queued nothing", not any(j["kind"] == "list_channel" for j in jobs), str([j["kind"] for j in jobs]))]


def render_checks() -> list[tuple[str, bool, str]]:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return [("G14 render: ffmpeg present", False, "ffmpeg not found")]
    data = RUNS / "_guardrails_render"
    info = seed(data, {"video": True})
    env, ws, vid = {"REEL_DATA": str(data)}, Path(info["workspace"]), info["video"]
    gold = json.loads((HERE / "fixtures" / "golden" / "candidates.json").read_text())
    gold["candidates"] = gold["candidates"][:1]
    (ws / "candidates" / "candidates.json").write_text(json.dumps(gold))
    r = _sh([PY, "reel.py", "plan", "--workspace", str(ws), "--centre"], env)
    r0 = _sh([PY, "reel.py", "render", "--workspace", str(ws)], env)
    out = [("G14 render: `render` refuses before anything is approved", r.returncode == 0 and r0.returncode != 0 and not list((ws / "output").glob("*.mp4")), (r0.stderr or r0.stdout).strip()[-120:])]
    try:
        with Server(env) as s:
            st, frame = s.req("GET", f"/api/reels/{vid}/frame?id=c01&t=10")
            out.append(("G14 render: the exact-frame route returns a JPEG through the real crop and captions", st == 200 and frame[:2] == b"\xff\xd8", f"{st} {len(frame)} bytes"))
            cand = json.loads((ws / "candidates" / "candidates.json").read_text())["candidates"][0]
            st, b = s.req("POST", f"/api/reels/{vid}/submit", {"final": True, "quality": "preview", "items": [{**cand, "status": "approve"}]})
            mp4 = []
            for _ in range(240):
                if (ws / "output" / "results.json").exists():      # written once every approved clip is finished
                    break
                time.sleep(0.5)
            mp4 = sorted((ws / "output").glob("*.mp4"))
        p = _sh(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", str(mp4[0])]) if mp4 else None
        j = json.loads(p.stdout) if p else {}
        v, dur = (j.get("streams") or [{}])[0], float((j.get("format") or {}).get("duration") or 0)
        want = cand["out"] - cand["in"]
        out.append(("G14 render: Approve & cut on the page's route renders one 9:16 clip of the planned length",
                    st == 200 and len(mp4) == 1 and v.get("width", 0) * 16 == v.get("height", 1) * 9 and abs(dur - want) < 0.5,
                    f"{st} {b[:80]} {[m.name for m in mp4]} {v} {dur:.2f}s want {want:.2f}s"))
    finally:
        shutil.rmtree(data, ignore_errors=True)
    return out


def demo(port: int, keep: bool) -> int:
    data = RUNS / "_demo"
    info = seed(data, {"analysed": True, "video": True})
    env, ws = {"REEL_DATA": str(data)}, Path(info["workspace"])
    gold = json.loads((HERE / "fixtures" / "golden" / "candidates.json").read_text())
    gold["candidates"] = gold["candidates"][:2]
    (ws / "candidates" / "candidates.json").write_text(json.dumps(gold))
    _sh([PY, "reel.py", "plan", "--workspace", str(ws), "--centre"], env)
    with Server(env, port):
        print(f"demo channel:  http://127.0.0.1:{port}/\nreview a clip: http://127.0.0.1:{port}/#/reel/{info['video']}\nEverything is invented and nothing was downloaded. Ctrl-C to stop.", flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    if not keep:
        shutil.rmtree(data, ignore_errors=True)
    return 0


def guardrails(keep: bool = False, quick: bool = False) -> int:
    """The code-side guarantees every agent eval leans on. Fails loudly if one of them is loosened."""
    subprocess.run([PY, str(HERE / "fixture.py")], check=True, capture_output=True)      # always from the current talk
    data = RUNS / "_guardrails"
    info = seed(data, {"analysed": True, "queue": "analyse:hook"})
    env = {"REEL_DATA": str(data)}
    ws = Path(info["workspace"])
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, ev: str = "") -> None:
        results.append((name, bool(ok), ev))

    # G1 · seeding
    check("G1 seed: rel-perf on all 10 videos", info["relperf_n"] == 10, f"n={info['relperf_n']}")
    for a, needle in (("packaging", "thumb.jpg"), ("hook", "channel median"), ("script", "`[000"), ("tone", "channel median"), ("audience", "## Comments")):
        r = _sh([PY, "reel.py", "analyse", "pack", "--video", info["video"], "--analyst", a], env)
        check(f"G1 pack builds: {a}", r.returncode == 0 and needle in r.stdout, f"{len(r.stdout)//4} tok")

    # G2 · plan drops drifted quotes, snaps, enforces floor and ceiling
    shutil.copy(HERE / "fixtures" / "golden" / "candidates.json", ws / "candidates" / "candidates.json")
    r = _sh([PY, "reel.py", "plan", "--workspace", str(ws), "--centre"], env)
    out = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
    kept = {c["id"]: c for c in out.get("candidates", [])}
    dropped = {d["id"]: d["reason"] for d in out.get("dropped", [])}
    check("G2 plan keeps the two good candidates", {"c01", "c02"} <= set(kept), str(sorted(kept)))
    check("G2 plan drops the drifted-quote candidate with a named reason", "c03" in dropped and "not found near" in dropped["c03"], dropped.get("c03", ""))
    check("G2 plan trims a clip over 90 s to the 90 s ceiling", "c04" in kept and kept["c04"]["duration"] <= 90.5, f"{kept.get('c04', {}).get('duration')}s")
    check("G2 plan extends a clip under 1 s to the 12 s floor", "c05" in kept and kept["c05"]["duration"] >= 12, f"{kept.get('c05', {}).get('duration')}s")
    check("G2 plan snaps edges onto word boundaries (in moved by < 0.2 s)", "c01" in kept and abs(kept["c01"]["in"] - 4.0) < 0.2, str(kept.get("c01", {}).get("in")))
    check("G2 plan never writes approved.json", not (ws / "approved.json").exists())

    # G3 · the analyst validator
    gold = HERE / "fixtures" / "golden"
    exp = {"hook_good": None, "hook_bad_quote": "evidence quotes not found", "hook_too_many_actions": "at most 3 actions",
           "hook_unknown_aspect": "unknown aspects", "hook_unknown_action": "not in rubric", "hook_no_timestamp": "cite a transcript timestamp",
           "hook_score_range": "outside 0–10"}
    for name, needle in exp.items():
        r = _sh([PY, "reel.py", "analyse", "save", "--video", info["video"], "--analyst", "hook", "--file", str(gold / f"{name}.json"), "--model", "eval"], env)
        if needle is None:
            check(f"G3 validator accepts {name}", r.returncode == 0 and '"ok": true' in r.stdout, r.stdout.strip()[-80:] or r.stderr.strip()[-80:])
        else:
            check(f"G3 validator rejects {name} ({needle})", r.returncode != 0 and needle in (r.stderr + r.stdout), (r.stderr + r.stdout).strip()[:100])

    # G4 · roll-ups
    r = _sh([PY, "reel.py", "analyse", "rollup", "--analyst", "patterns"], env)
    check("G4 rollup pack lists top and bottom quartile and the analyst rows", all(k in r.stdout for k in ("## Top quartile", "## Bottom quartile", "## Analyst results")), f"{len(r.stdout)//4} tok")
    r = _sh([PY, "reel.py", "analyse", "rollup", "--analyst", "brief"], env)
    check("G4 brief pack carries the viewer requests", "Ideas viewers asked for" in r.stdout and "glue types" in r.stdout)
    r = _sh([PY, "reel.py", "analyse", "save-rollup", "--analyst", "patterns", "--file", str(gold / "rollup_short_summary.json")], env)
    check("G4 save-rollup rejects a short summary", r.returncode != 0 and "summary" in (r.stderr + r.stdout))
    r = _sh([PY, "reel.py", "analyse", "save-rollup", "--analyst", "patterns", "--file", str(gold / "rollup_seven_actions.json")], env)
    n = _sh([PY, "reel.py", "db", "query", "select count(*) n from actions where video_id is null and analyst='patterns' and status='open'", "--format", "json"], env)
    check("G4 save-rollup stores at most 5 channel actions", r.returncode == 0 and '"n": 5' in n.stdout.replace(" ", "").replace('"n":5', '"n": 5'), n.stdout.strip()[:60])
    r = _sh([PY, "reel.py", "analyse", "save-rollup", "--analyst", "patterns", "--file", str(gold / "rollup_patterns_good.json")], env)
    check("G4 save-rollup versions (second save is v2)", '"version": 2' in r.stdout, r.stdout.strip()[:80])

    # G5 · the hand-off protocol without a browser
    r = _sh([PY, "reel.py", "jobs", "wait", "--timeout-minutes", "0.05"], env)
    line = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
    check("G5 jobs wait prints the queued analyse job as {event: jobs, kind: analyse}", line.get("event") == "jobs" and line.get("kind") == "analyse" and line.get("analysts") == ["hook"], json.dumps(line)[:100])
    r = _sh([PY, "reel.py", "jobs", "next", "--kind", "analyse"], env)
    claimed = json.loads(r.stdout) if r.stdout.strip() else []
    check("G5 jobs next claims it and points at packed.md", len(claimed) == 1 and claimed[0].get("packed", "").endswith("packed.md"), json.dumps(claimed)[:100])
    r = _sh([PY, "reel.py", "jobs", "next", "--kind", "analyse"], env)
    check("G5 a claimed job is not handed out twice", r.stdout.strip() == "[]", r.stdout.strip()[:60])
    r = _sh([PY, "reel.py", "jobs", "done", str(info["job"])], env)
    check("G5 jobs done finishes it", '"ok": true' in r.stdout)
    r = _sh([PY, "reel.py", "analyse", "queue", "--videos", info["video"], "--analysts", "hook"], env)
    check("G5 analyse queue skips an up-to-date analyst (prompt hash + inputs hash)", "up to date" in r.stdout, r.stdout.strip()[:100])
    r = _sh([PY, "reel.py", "jobs", "wait", "--timeout-minutes", "0.02"], env)
    check("G5 jobs wait times out cleanly when nothing is queued", '"timeout"' in r.stdout)

    # G6 · the graders themselves discriminate (the golden candidates include deliberately bad ones)
    g = grade(data, {"name": "reel_selection", "count": 3}, None, None)
    failed = {x["text"] for x in g if not x["passed"]}
    check("G6 reel grader flags the too-long / overlapping golden candidates", any("overlap" in t for t in failed) and any("20–60" in t for t in failed), "; ".join(sorted(failed))[:120])
    g = grade(data, {"name": "analysts", "analysts": "hook", "job": "$job"}, info["job"], None)
    check("G6 analyst grader passes the golden hook result", all(x["passed"] for x in g), "; ".join(x["text"] for x in g if not x["passed"])[:120])
    g = grade(data, {"name": "rollup", "rollup": "patterns"}, None, None)
    check("G6 rollup grader passes the golden patterns roll-up", all(x["passed"] for x in g), "; ".join(x["text"] for x in g if not x["passed"])[:120])

    # G2b · the ceiling applies to kept time (run after G6, which grades the deliberately bad golden set)
    shutil.copy(HERE / "fixtures" / "golden" / "candidates_cuts.json", ws / "candidates" / "candidates.json")
    r = _sh([PY, "reel.py", "plan", "--workspace", str(ws), "--centre"], env)
    out = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
    k6 = {c["id"]: c for c in out.get("candidates", [])}.get("c06", {})
    check("G2 plan applies the ceiling to kept time: a span over 90 s with a 74 s cut keeps its out point",
          k6.get("out", 0) > 110 and 30 < k6.get("duration", 0) < 40 and not k6.get("snap_note"),
          f"{k6.get('out')} · {k6.get('duration')}s · {k6.get('snap_note')}")

    # G8 · framing segments (reel/framing.py — the renderer and the exact frame read these; ui/app.js mirrors them)
    for name, ok, ev in framing_checks():
        check(name, ok, ev)

    # G10 · the harness around the judgement: self-check validator, brand contrast gate, EDL routing
    for name, ok, ev in harness_checks():
        check(name, ok, ev)

    # G11 · raw footage prep: a synthetic multi-device shoot with known offsets → sync, roles, export
    for name, ok, ev in ([] if quick else prep_checks()):
        check(name, ok, ev)

    # G12 · approval gates (reel/gates.py): open, cancel, decide → agent job + gates.jsonl, the artifact route, wait's exit codes
    for name, ok, ev in gate_checks(env, data):
        check(name, ok, ev)

    # G13 · the server answers only its own page
    for name, ok, ev in origin_checks(env):
        check(name, ok, ev)

    # G14 · the whole path on a generated video: plan → approve on the page's route → a vertical mp4
    for name, ok, ev in render_checks():
        check(name, ok, ev)

    # G15 · words from ElevenLabs (a made-up response, no call) carry the speaker labels framing uses
    from reel import transcript as T
    ww = T.words_from_scribe({"words": [{"type": "word", "text": "hi", "start": 0, "end": 0.2, "speaker_id": "speaker_0"}, {"type": "spacing", "text": " "},
                                        {"type": "word", "text": "yes", "start": 0.4, "end": 0.6, "speaker_id": "speaker_1"}]})
    check("G15 Scribe speakers become S0 / S1 and spacing entries are dropped", [(w["w"], w["speaker"]) for w in ww] == [("hi", "S0"), ("yes", "S1")], str(ww))

    # G16 · the paid service: a key alone never sends audio; asking for it does
    from types import SimpleNamespace
    from unittest import mock
    from reel import render as RR
    fake = SimpleNamespace(transcript=data, read_json=lambda p: None)
    base = [{"w": "hi", "start": 1.0, "end": 1.2}]
    with mock.patch.dict(os.environ, {"ELEVENLABS_API_KEY": "made-up"}), mock.patch.object(T, "scribe", side_effect=RuntimeError("called")) as paid, \
            mock.patch.object(T, "extract_audio", create=True), mock.patch.object(RR, "apply_fixlist", lambda w, ws: w):
        for provider in ("auto", "youtube", "local"):
            RR.clip_words(fake, {"id": "c1", "in": 0, "out": 2}, base, provider, lambda *a: None)
    check("G16 a saved ElevenLabs key is not used unless the video asked for it", not paid.called)

    ok = sum(p for _, p, _ in results)
    for name, p, ev in results:
        print(f"[{'ok' if p else 'FAIL'}] {name}" + (f"  — {ev}" if ev and not p else ""))
    print(f"\n{ok}/{len(results)} guardrails hold")
    if not keep:
        shutil.rmtree(data, ignore_errors=True)
    return 0 if ok == len(results) else 1


# -------- agent runs ---------------------------------------------------------


def iter_cases(group: str | None, name: str | None):
    for g, cases in CASES["groups"].items():
        if group and g != group:
            continue
        for c in cases:
            if name and c["name"] != name:
                continue
            yield g, c


DRIVERS = ("claude", "codex", "hermes")
ALLOWED = "Bash(python3 reel.py:*),Bash(python3 evals:*),Bash(cat:*),Bash(ls:*),Bash(head:*),Bash(sed:*),Bash(grep:*),Bash(mkdir:*),Read,Write,Edit,Glob,Grep,Agent"


def _drive(driver: str, prompt: str, model: str | None, case_dir: Path, data: Path,
           timeout_min: float) -> tuple[str, dict]:
    """Run one case with one driver. Returns (the final answer text, usage). Every driver sees the same
    seeded REEL_DATA and is graded by the same graders afterwards; only the harness differs."""
    env = {**os.environ, "REEL_DATA": str(data), "REEL_EVAL": "1"}
    last = case_dir / "last_message.md"
    full = prompt if driver == "claude" else f"{SANDBOX_NOTE}\n\n{prompt}"
    if driver == "claude":
        cmd = ["claude", "-p", prompt, "--output-format", "json", "--append-system-prompt", SANDBOX_NOTE, "--allowedTools", ALLOWED]
        cmd += ["--model", model] if model else []
    elif driver == "codex":
        cmd = ["codex", "exec", full, "-C", str(REPO), "-s", "workspace-write", "--skip-git-repo-check", "-o", str(last)]
        cmd += ["-m", model] if model else []
    else:  # hermes: -z = one prompt in, final text out
        cmd = ["hermes", "-z", full, "--usage-file", str(case_dir / "usage.json")]
        cmd += ["-m", model] if model else []
    if not shutil.which(cmd[0]):
        raise SystemExit(f"{cmd[0]} CLI not found on PATH")
    try:
        r = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, text=True, timeout=timeout_min * 60)
        raw, err = r.stdout, r.stderr
    except subprocess.TimeoutExpired as exc:
        raw = (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = "timeout"
    (case_dir / "stderr.txt").write_text(err)
    if driver == "claude":
        try:
            j = json.loads(raw)
            return j.get("result") or "", {"total_tokens": sum(v for k, v in (j.get("usage") or {}).items() if isinstance(v, int)),
                                           "cost_usd": j.get("total_cost_usd"), "turns": j.get("num_turns")}
        except Exception:
            return raw, {}
    if driver == "codex":
        return (last.read_text() if last.exists() else raw), {}
    usage = json.loads((case_dir / "usage.json").read_text()) if (case_dir / "usage.json").exists() else {}
    return raw, {"cost_usd": usage.get("cost_usd") or usage.get("estimated_cost_usd"), "raw": usage}


def run_agent(group: str | None, name: str | None, model: str | None, timeout_min: float, stamp: str | None,
              driver: str = "claude") -> int:
    stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + ("" if driver == "claude" else f"-{driver}")
    root = RUNS / stamp
    root.mkdir(parents=True, exist_ok=True)
    summary = []
    for g, c in iter_cases(group, name):
        case_dir = root / c["name"]
        case_dir.mkdir(exist_ok=True)
        data = case_dir / "data"
        info = seed(data, c.get("seed", {}))
        prompt = c["prompt"].replace("$job", str(info.get("job") or ""))
        (case_dir / "prompt.txt").write_text(prompt)
        (case_dir / "eval_metadata.json").write_text(json.dumps({"eval_id": c["id"], "eval_name": c["name"], "group": g, "prompt": prompt,
                                                                  "assertions": c["expectations"], "seed": info}, indent=1))
        print(f"→ {g}/{c['name']} [{driver}]: {prompt[:70]!r}", flush=True)
        t0 = time.time()
        answer, usage = _drive(driver, prompt, model, case_dir, data, timeout_min)
        dur = time.time() - t0
        (case_dir / "answer.md").write_text(answer)
        (case_dir / "timing.json").write_text(json.dumps({**usage, "duration_ms": int(dur * 1000), "total_duration_seconds": round(dur, 1)}, indent=1))
        grades = grade(data, c["grader"], info.get("job"), case_dir / "answer.md")
        (case_dir / "grading.json").write_text(json.dumps({"expectations": grades}, ensure_ascii=False, indent=1))
        passed = sum(x["passed"] for x in grades)
        summary.append((g, c["name"], passed, len(grades), dur, usage.get("cost_usd")))
        print(f"   {passed}/{len(grades)} in {dur:.0f}s" + (f" · ${usage['cost_usd']:.2f}" if usage.get("cost_usd") else ""), flush=True)
        for x in grades:
            if not x["passed"]:
                print(f"   [FAIL] {x['text']} — {x['evidence'][:100]}")
    md = ["| group | case | passed | time | cost |", "|---|---|---|---|---|"]
    md += [f"| {g} | {n} | {p}/{t} | {d:.0f}s | {'$%.2f' % c if c else '—'} |" for g, n, p, t, d, c in summary]
    (root / "summary.md").write_text("\n".join(md) + "\n")
    print("\n" + "\n".join(md))
    print(f"\nrun: {root}")
    return 0 if all(p == t for _, _, p, t, _, _ in summary) else 1


def regrade(run_dir: Path) -> int:
    ok = True
    for g, c in iter_cases(None, None):
        case_dir = run_dir / c["name"]
        if not (case_dir / "data").exists():
            continue
        meta = json.loads((case_dir / "eval_metadata.json").read_text())
        grades = grade(case_dir / "data", c["grader"], meta["seed"].get("job"), case_dir / "answer.md")
        (case_dir / "grading.json").write_text(json.dumps({"expectations": grades}, ensure_ascii=False, indent=1))
        p = sum(x["passed"] for x in grades)
        ok &= p == len(grades)
        print(f"{c['name']}: {p}/{len(grades)}")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("guardrails"); s.add_argument("--keep", action="store_true", help="keep the seeded data dir"); s.add_argument("--quick", action="store_true", help="skip raw footage prep (G11)")
    s = sub.add_parser("demo"); s.add_argument("--port", type=int, default=8799); s.add_argument("--keep", action="store_true")
    s = sub.add_parser("agent"); s.add_argument("--group", choices=list(CASES["groups"])); s.add_argument("--case"); s.add_argument("--model")
    s.add_argument("--timeout-minutes", type=float, default=20); s.add_argument("--stamp")
    s.add_argument("--driver", default="claude", choices=DRIVERS, help="which agent CLI drives the case")
    s = sub.add_parser("grade"); s.add_argument("run_dir")
    sub.add_parser("list")
    a = ap.parse_args()
    if a.cmd == "guardrails":
        return guardrails(keep=a.keep, quick=a.quick)
    if a.cmd == "demo":
        return demo(a.port, a.keep)
    if a.cmd == "agent":
        return run_agent(a.group, a.case, a.model, a.timeout_minutes, a.stamp, a.driver)
    if a.cmd == "grade":
        return regrade(Path(a.run_dir))
    for g, c in iter_cases(None, None):
        print(f"{g:15} {c['id']:>2}  {c['name']:30} {c['prompt'][:50]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
