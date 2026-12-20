"""qc — measured checks on a rendered video before any critic or owner looks at it.

    python3 $ENGINE/qc.py <project-or-video> [--genre explainer|documentary|shorts|promo] [--video final.mp4]
                            [--determinism] [--seams warn|error|off] [--json]

Measures, from the pixels and the audio of the render:
  motion      holds: runs of frames where no pixel of a 320-px grey copy changes by ≥ still_max (ffmpeg tblend +
              signalstats YMAX; catches a cursor or a highlight that a mean would average away) → frozen share, longest hold;
              pops: on a 96×54 copy, frame i differs from both neighbours while i-1 ≈ i+1 (a one-frame glitch, not a cut)
  loudness    integrated LUFS, true peak, loudness range (ffmpeg loudnorm analysis, as finish.py uses)
  storyboard  every frame in STORYBOARD.md declares `transition_in` (a project only)
  seams       every scene boundary measured and compared with its declared `transition_in` (seams.py; a project with
              timeline.json only): mismatches, carried frames that jump, empty frames at a cut. Warnings by default
              (`--seams warn`): calibrated on 19 finished videos, most of which have some; `error` makes them fail
  determinism (opt-in) the same times snapshotted in two seek orders give identical PNGs (`npx hyperframes snapshot`)
Contrast and layout are `hyperframes check`'s job (xv build), not repeated here.

Writes <project>/review/qc.json and qc.md (+ seams.json, seams.md); exits 1 when a check fails (warnings do not). Thresholds are the genre presets below.
Every threshold lives in THRESHOLDS and every check in CHECKS, with its gate: "blocking" fails qc, "mode" is
set by an option (--seams), "advisory" never fails and says why. Each verdict names its gate and the thresholds it used.
Stdlib + ffmpeg (+ npx hyperframes for --determinism).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seams as seams_mod  # noqa: E402

import shutil

import hf  # the pinned, quiet HyperFrames CLI

W, H = 96, 54
GENRES = ("documentary", "explainer", "shorts", "promo")
# Every threshold qc reads, in one table. PRESETS and COMMON below are views of it (callers and tests use them).
# still_max: largest |Δluma| (0–255) of any pixel below which a frame counts as unchanged. Encoder noise sits at 2–3 on
# our renders; slow drifts and cursor moves read 6–30. max_hold/frozen_share.
THRESHOLDS = {
    "max_hold": {"genre": {"documentary": 8.0, "explainer": 6.0, "shorts": 1.5, "promo": 0.6}, "unit": "s",
                 "meaning": "longest run of unchanged frames allowed"},
    "frozen_share": {"genre": {"documentary": 0.20, "explainer": 0.10, "shorts": 0.05, "promo": 0.02}, "unit": "share",
                     "meaning": "share of the film allowed in holds"},
    "still_max": {"value": 8.0, "unit": "luma 0-255", "meaning": "a frame whose largest pixel change is below this is unchanged"},
    "min_hold": {"value": 0.5, "unit": "s", "meaning": "a run of unchanged frames counts as a hold from this length"},
    "low_mean": {"value": 0.05, "unit": "mean luma", "meaning": "low-motion share (information in qc.md, never a verdict)"},
    "pop_ratio": {"value": 3.0, "unit": "×", "meaning": "a pop differs from both neighbours by this × the local median"},
    "pop_min": {"value": 6.0, "unit": "mean luma", "meaning": "and by at least this much"},
    "lufs": {"value": (-15.0, -13.0), "unit": "LUFS", "meaning": "integrated loudness window"},
    "true_peak": {"value": -1.0, "unit": "dBTP", "meaning": "highest true peak allowed"},
    "min_lra": {"value": 3.0, "unit": "LU", "meaning": "lowest loudness range; below reads as a flat wall of sound"},
}
PRESETS = {g: {k: v["genre"][g] for k, v in THRESHOLDS.items() if "genre" in v} for g in GENRES}
COMMON = {k: v["value"] for k, v in THRESHOLDS.items() if "value" in v}
# Every check qc can report, its gate and the thresholds it reads. Nothing is advisory unless it is listed so here,
# with the reason; a check missing from this table is an error, never a silent pass.
CHECKS = {
    "longest hold": {"gate": "blocking", "thresholds": ["max_hold", "still_max", "min_hold"]},
    "frozen share": {"gate": "blocking", "thresholds": ["frozen_share", "still_max", "min_hold"]},
    "single-frame pops": {"gate": "blocking", "thresholds": ["pop_ratio", "pop_min"]},
    "integrated loudness": {"gate": "blocking", "thresholds": ["lufs"]},
    "true peak": {"gate": "blocking", "thresholds": ["true_peak"]},
    "loudness range": {"gate": "blocking", "thresholds": ["min_lra"]},
    "declared transitions": {"gate": "blocking", "thresholds": []},
    "determinism": {"gate": "blocking", "thresholds": []},
    "captions never overlap": {"gate": "blocking", "thresholds": []},
    "seams": {"gate": "mode", "thresholds": [], "why": "--seams warn|error decides (seams.py holds its own thresholds)"},
    "seams: declared transition seen": {"gate": "mode", "thresholds": [], "why": "--seams warn|error decides"},
    "seams: carried frames hold": {"gate": "mode", "thresholds": [], "why": "--seams warn|error decides"},
    "seams: no empty frame at a cut": {"gate": "mode", "thresholds": [], "why": "--seams warn|error decides"},
    "seams: known transition words": {"gate": "advisory", "thresholds": [],
                                      "why": "an unknown transition word cannot be measured; it is listed for the owner"},
}


def gate(line: dict, cfg: dict) -> dict:
    """A verdict line with its gate and the thresholds it used (pure). Fails loudly for a check not in CHECKS, and for
    a blocking check that was marked a warning (advisory must be declared in CHECKS, never by the caller)."""
    c = CHECKS.get(line["check"])
    if c is None:
        import difflib
        near = difflib.get_close_matches(line["check"], list(CHECKS), n=2)
        raise ValueError(f"qc check '{line['check']}' is not in qc.CHECKS"
                         + (f" (did you mean {', '.join(near)}?)" if near else "") + "; add it with its gate")
    if line.get("level") == "warn" and c["gate"] == "blocking":
        raise ValueError(f"qc check '{line['check']}' is blocking but was reported as a warning; mark it advisory in CHECKS")
    used = {k: (list(cfg[k]) if isinstance(cfg[k], tuple) else cfg[k]) for k in c["thresholds"]}
    return {**line, "gate": c["gate"], "thresholds": used}


def probe(video: Path) -> tuple[float, float]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate:format=duration",
                          "-of", "json", str(video)], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    num, den = d["streams"][0]["r_frame_rate"].split("/")
    return float(num) / float(den), float(d["format"]["duration"])


def frames(video: Path):
    """Yield every frame as a W×H grey byte string."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE)
    size = W * H
    while True:
        b = p.stdout.read(size)
        if len(b) < size:
            break
        yield b
    p.wait()


def diff(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def ymax_series(video: Path) -> list[float]:
    """Per frame (from the 2nd), the largest pixel change vs the previous frame, on a 320-px grey copy."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf",
                          "scale=320:-2,format=gray,tblend=all_mode=difference,signalstats,metadata=print:file=-", "-f", "null", "-"],
                         capture_output=True, text=True).stdout
    return [float(x) for x in re.findall(r"YMAX=([\d.]+)", out)]


def motion(video: Path, cfg: dict) -> dict:
    fps, dur = probe(video)
    ymax = ymax_series(video)
    d1, d2, prev2, prev = [], [], None, None
    for f in frames(video):
        if prev is not None:
            d1.append(diff(prev, f))
            d2.append(diff(prev2, f) if prev2 is not None else None)  # frame i-2 vs i, used for the pop test at i-1
        prev2, prev = prev, f
    # holds: runs of consecutive unchanged frames
    holds, run = [], 0
    for i, d in enumerate(ymax + [999.0]):
        if d < cfg["still_max"]:
            run += 1
        else:
            if run / fps >= cfg["min_hold"]:
                holds.append({"start": round((i - run + 1) / fps, 2), "seconds": round(run / fps, 2)})
            run = 0
    frozen = sum(h["seconds"] for h in holds)
    # pops: frame k differs sharply from both neighbours, but k-1 and k+1 match each other (a one-frame glitch, not a cut)
    pops = []
    for i in range(1, len(d1) - 1):
        k = i  # d1[i-1] = |f[k-1]-f[k]|, d1[i] = |f[k]-f[k+1]|, d2[i] = |f[k-1]-f[k+1]|
        a, b, around = d1[i - 1], d1[i], d2[i]
        if around is None:
            continue
        local = statistics.median(d1[max(0, i - 15):i + 15]) or 0.01
        if min(a, b) > cfg["pop_min"] and min(a, b) > cfg["pop_ratio"] * local and around < 0.35 * min(a, b):
            pops.append({"t": round(k / fps, 3), "frame": k, "diff": round(min(a, b), 2)})
    longest = max((h["seconds"] for h in holds), default=0.0)
    return {"fps": round(fps, 3), "duration": round(dur, 2), "frames": len(d1) + 1, "frozen_seconds": round(frozen, 2),
            "frozen_share": round(frozen / dur, 3) if dur else 0.0, "longest_hold": longest,
            "low_motion_share": round(sum(1 for d in d1 if d < cfg["low_mean"]) / len(d1), 3) if d1 else 0.0,
            "holds": sorted(holds, key=lambda h: -h["seconds"])[:12], "pops": pops[:20],
            "median_diff": round(statistics.median(d1), 3) if d1 else 0.0}


def loudness(video: Path) -> dict | None:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video), "-af", "loudnorm=I=-14:TP=-1:LRA=11:print_format=json",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    if "{" not in err or "input_i" not in err:
        return None  # no audio stream
    m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    return {"lufs": float(m["input_i"]), "true_peak": float(m["input_tp"]), "lra": float(m["input_lra"])}


def storyboard(proj: Path) -> dict | None:
    sb = proj / "STORYBOARD.md"
    if not sb.exists():
        return None
    text = sb.read_text()
    heads = [m.start() for m in re.finditer(r"^#{2,3} ", text, re.M)] + [len(text)]
    frames_, missing = 0, []
    for s, e in zip(heads, heads[1:]):
        block = text[s:e]
        m = re.search(r"^- transition_in:\s*(.*)$", block, re.M)
        if not m:
            continue
        frames_ += 1
        if m.group(1).strip() in ("", "—", "-", "?", "TODO"):
            missing.append(block.splitlines()[0].lstrip("# ").strip())
    return {"frames": frames_, "undeclared": missing}


def determinism(proj: Path, times: list[float]) -> dict:
    """Snapshot the same times in two orders; identical files mean the composition is a pure function of t."""
    out = {}
    for tag, order in (("fwd", times), ("rev", list(reversed(times)))):
        d = proj / "review" / "qc-determinism" / tag
        shutil.rmtree(d, ignore_errors=True)  # frames left by an earlier run must not be compared
        d.mkdir(parents=True)
        # --describe false: never send frames to Gemini, even when a key is in the environment
        r = subprocess.run(hf.cmd("snapshot", ".", "--at", ",".join(f"{t:g}" for t in order), "-o", d,
                                  "--describe", "false"), cwd=proj, capture_output=True, text=True, env=hf.env())
        if r.returncode:
            return {"ok": None, "error": (r.stderr or r.stdout)[-400:]}
        out[tag] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.glob("*.png"))}
    diff_ = sorted(k for k in out["fwd"] if out["fwd"][k] != out["rev"].get(k))
    return {"ok": not diff_ and bool(out["fwd"]), "compared": len(out["fwd"]), "different": diff_}


def seam_section(proj: Path, video: Path, mode: str) -> tuple[dict | None, dict | None]:
    """(summary for qc.json, the full seams report) — or (None, None) when the project has no timeline.json."""
    if mode == "off" or not (proj / "timeline.json").exists():
        return None, None
    try:
        full = seams_mod.run(proj, video)
    except seams_mod.SeamError as e:
        return {"mode": mode, "error": str(e)}, None
    summary = {"mode": mode, "schema_version": full["schema_version"], "counts": full["counts"],
               "handoff_step_median": full["handoff_step_median"], "warnings": full["warnings"],
               "boundaries": len(full["boundaries"]), "kept": sum(1 for b in full["boundaries"] if b["kept"]),
               "declared": sum(1 for b in full["boundaries"] if b["kept"] is not None),
               "findings": [{k: x[k] for k in ("rule", "scene", "t", "declared", "measured", "detail")} for x in full["findings"]]}
    return summary, full


def seam_verdicts(s: dict) -> list[dict]:
    """Verdict lines for the seams section. Warnings (level "warn", ok stays True) unless mode is "error"."""
    if s.get("error"):
        return [{"check": "seams", "ok": s["mode"] != "error", "level": "warn", "detail": s["error"]}]
    out = []
    for rule, check, what in (("seam_mismatch", "seams: declared transition seen", "declared transition not seen"),
                              ("seam_jump", "seams: carried frames hold", "carried frame jumps"),
                              ("seam_blank", "seams: no empty frame at a cut", "empty frame")):
        hits = [x for x in s["findings"] if x["rule"] == rule]
        detail = (f"{len(hits)} × {what}: " + ", ".join(f"{x['scene']} {x['t']:.2f} s" for x in hits[:6])
                  + (" …" if len(hits) > 6 else "")) if hits else "none"
        if rule == "seam_mismatch":
            detail = f"{s['kept']}/{s['declared']} boundaries show their declared transition" + (f"; {detail}" if hits else "")
        line = {"check": check, "ok": not (hits and s["mode"] == "error"), "detail": detail}
        if hits:
            line["level"] = "warn" if s["mode"] == "warn" else "error"
        out.append(line)
    unmapped = [x for x in s["findings"] if x["rule"] == "unmapped"]
    if unmapped:
        out.append({"check": "seams: known transition words", "ok": True, "level": "warn",
                    "detail": "unmapped: " + "; ".join(f"{x['scene']} \"{x['declared']}\"" for x in unmapped[:4])})
    return out


def ass_time(s: str) -> float:
    h, m, x = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(x)


def caption_overlaps(ass_text: str) -> list[dict]:
    """Captions shown at the same moment (libass stacks the boxes): each pair where one ends after the next starts.
    Pure; reads the Dialogue lines of a captions.ass."""
    ev = sorted((ass_time(f[1]), ass_time(f[2])) for f in
                (l.split(",", 9) for l in ass_text.splitlines() if l.startswith("Dialogue:")))
    return [{"t": round(b[0], 2), "overlap": round(a[1] - b[0], 3)} for a, b in zip(ev, ev[1:]) if a[1] > b[0] + 1e-6]


def newest_render(proj: Path) -> Path | None:
    """The render to judge: the newer of final.mp4 and preview.mp4. (It used to prefer final.mp4 whenever one existed,
    so `xv qc` after a fresh draft measured the stale final: 12 "failed" true peak and 16 "popped" on their old
    finals while both drafts passed.)"""
    have = [proj / n for n in ("final.mp4", "preview.mp4") if (proj / n).exists()]
    return max(have, key=lambda f: (f.stat().st_mtime, f.name == "final.mp4")) if have else None


def verdicts(r: dict, cfg: dict) -> list[dict]:
    v = []
    def add(check, ok, detail):
        v.append({"check": check, "ok": ok, "detail": detail})
    m = r["motion"]
    add("longest hold", m["longest_hold"] <= cfg["max_hold"], f"{m['longest_hold']} s (max {cfg['max_hold']} s)")
    add("frozen share", m["frozen_share"] <= cfg["frozen_share"], f"{m['frozen_share']:.0%} of the film (max {cfg['frozen_share']:.0%})")
    add("single-frame pops", not m["pops"], f"{len(m['pops'])} at " + ", ".join(f"{p['t']} s" for p in m["pops"][:6]) if m["pops"] else "none")
    if r["loudness"]:
        L = r["loudness"]
        lo, hi = cfg["lufs"]
        add("integrated loudness", lo <= L["lufs"] <= hi, f"{L['lufs']} LUFS (target {lo}…{hi})")
        add("true peak", L["true_peak"] <= cfg["true_peak"], f"{L['true_peak']} dBTP (max {cfg['true_peak']})")
        add("loudness range", L["lra"] >= cfg["min_lra"], f"{L['lra']} LU (min {cfg['min_lra']}; below reads as a flat wall of sound)")
    if r.get("storyboard"):
        s = r["storyboard"]
        add("declared transitions", not s["undeclared"], f"{s['frames'] - len(s['undeclared'])}/{s['frames']} frames declare transition_in"
            + (f"; missing: {', '.join(s['undeclared'][:5])}" if s["undeclared"] else ""))
    if r.get("determinism"):
        d = r["determinism"]
        add("determinism", bool(d.get("ok")), d.get("error") or f"{d['compared']} frames, {len(d['different'])} differ")
    if r.get("captions") is not None:
        c = r["captions"]
        add("captions never overlap", not c, f"{len(c)} at " + ", ".join(f"{x['t']} s (+{x['overlap']} s)" for x in c[:6])
            if c else "none")
    if r.get("seams"):
        v += seam_verdicts(r["seams"])
    return [gate(x, cfg) for x in v]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", help="a project folder (uses final.mp4, else preview.mp4) or a video file")
    ap.add_argument("--genre", choices=sorted(PRESETS), default="explainer")
    ap.add_argument("--video", default="", help="video inside the project (default final.mp4, else preview.mp4)")
    ap.add_argument("--determinism", action="store_true", help="also snapshot 5 times in two seek orders and compare")
    ap.add_argument("--seams", choices=("warn", "error", "off"), default="warn",
                    help="scene-boundary check (seams.py): warn (default), error (findings fail qc) or off")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    t = Path(a.target).resolve()
    proj = t if t.is_dir() else None
    if proj:
        video = proj / a.video if a.video else newest_render(proj)
        if not video or not video.exists():
            sys.exit(f"{proj.name}: no render yet (final.mp4 / preview.mp4)")
    else:
        video = t
    cfg = {**COMMON, **PRESETS[a.genre]}
    r = {"video": str(video), "genre": a.genre, "thresholds": cfg, "motion": motion(video, cfg), "loudness": loudness(video)}
    if proj:
        r["storyboard"] = storyboard(proj)
        if (proj / "captions.ass").exists():
            r["captions"] = caption_overlaps((proj / "captions.ass").read_text())
        if a.determinism and (proj / "index.html").exists():
            dur = r["motion"]["duration"]
            r["determinism"] = determinism(proj, [round(dur * f, 2) for f in (0.1, 0.3, 0.5, 0.7, 0.9)])
    seam_full = None
    if proj:
        r["seams"], seam_full = seam_section(proj, video, a.seams)
    r["verdicts"] = verdicts(r, cfg)
    r["ok"] = all(x["ok"] for x in r["verdicts"])
    lines = [f"# QC · {video.name} · {a.genre}", "", "| check | ok | detail | gate · thresholds |", "|---|---|---|---|"]
    lines += [f"| {x['check']} | {'!' if x['ok'] and x.get('level') == 'warn' else '✓' if x['ok'] else '✗'} | {x['detail']} | "
              f"{x['gate']}" + "".join(f" · {k} {v}" for k, v in x["thresholds"].items()) + " |"
              for x in r["verdicts"]]
    if any(x.get("level") == "warn" and x["ok"] for x in r["verdicts"]):
        lines += ["", "! = a warning: listed for the critic and the owner, does not fail qc (see review/seams.md)."]
    lines += ["", f"Low-motion share (information, not a check): {r['motion']['low_motion_share']:.0%} of frames change by < "
              f"{cfg['low_mean']} mean luma: barely anything moves. High is normal for calm documentary; judge it with the critic.",
              "", "Longest holds: " + ", ".join(f"{h['start']} s ({h['seconds']} s)" for h in r["motion"]["holds"][:6]), ""]
    if proj:
        out = proj / "review"
        out.mkdir(exist_ok=True)
        (out / "qc.json").write_text(json.dumps(r, indent=1))
        (out / "qc.md").write_text("\n".join(lines))
        if seam_full:
            (out / "seams.json").write_text(json.dumps(seam_full, indent=1, sort_keys=True))
            (out / "seams.md").write_text("\n".join(seams_mod.to_markdown(seam_full, proj.name)))
    print(json.dumps(r, indent=1) if a.json else "\n".join(lines))
    sys.exit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
