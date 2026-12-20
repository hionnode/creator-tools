"""Stage 4 — cut approved candidates into finished vertical clips.

Adapted from ai-vid-cutter's render.py (itself from video-use, MIT; see THIRD_PARTY.md). The order
is not stylistic; each step exists because the shortcut fails silently:

  1. Extract each kept range separately, applying crop/scale and 30 ms audio
     fades. One filtergraph across cuts drifts audio out of sync.
  2. Concatenate losslessly with -c copy.
  3. Captions LAST, as one ASS file on the OUTPUT timeline (a clip built from
     two ranges has cue times that bear no relation to source times).
  4. Two-pass loudnorm to -14 LUFS.

The approval gate is here, in code: render refuses any clip id that is not in
approved.json, which only the review page writes.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from . import transcript as T
from .candidates import kept_ranges, load as load_candidates
from . import framing as F
from .framing import OUTPUT_SIZE, crop_geometry, load_plan
from .workspace import Workspace, human_duration, is_hdr, probe_video, run, timecode

Progress = Callable[[str, str], None]

OUT_FPS = 30
FADE = 0.03
LOUDNORM = (-14.0, -1.0, 11.0)
TONEMAP = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
           "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
MAX_INLINE_KEYFRAMES = 400
# libx264 settings, and the VideoToolbox constant-quality level used instead on a Mac. Measured on an
# M1, 20 s of AV1 1080p → 1080x1920: libx264 medium/crf 19 32 s · 9.5 MB; videotoolbox q 65 5.3 s · 8.3 MB, SSIM 0.995.
QUALITY = {"final": {"preset": "medium", "crf": "19", "vt_q": "65"},
           "preview": {"preset": "veryfast", "crf": "24", "vt_q": "50"}}
_ENCODER: str | None = None


def video_encoder() -> str:
    """'videotoolbox' (hardware H.264, macOS) when ffmpeg can open it, else 'libx264'. REEL_ENCODER overrides."""
    global _ENCODER
    if _ENCODER is None:
        want = os.environ.get("REEL_ENCODER", "auto")
        if want in ("libx264", "videotoolbox"):
            _ENCODER = want
        else:
            probe = run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x240:d=0.2",
                         "-c:v", "h264_videotoolbox", "-q:v", "50", "-f", "null", "-"], check=False)
            _ENCODER = "videotoolbox" if probe.returncode == 0 else "libx264"
    return _ENCODER


def video_codec_args(q: dict) -> list[str]:
    if video_encoder() == "videotoolbox":
        return ["-c:v", "h264_videotoolbox", "-profile:v", "high", "-q:v", q["vt_q"]]
    return ["-c:v", "libx264", "-profile:v", "high", "-preset", q["preset"], "-crf", q["crf"]]

# captions
CUE_PAUSE = 0.25
TITLE_SECONDS = 2.6
SCRIBE_PAD = 1.5

# Per-clip caption settings. The review page edits these (candidate["captions"]);
# the vertical preview draws from the same values, so what is shown is what burns.
DEFAULT_CAPTIONS = {
    "enabled": True,
    "style": "highlight",      # highlight | plain | box
    "position": "bottom",      # bottom | middle | top
    "font": "Helvetica",
    "size": "m",               # s | m | l
    "color": "#FFFFFF",
    "highlight": "#FFE500",
    "uppercase": False,
    "words_per_cue": 3,
    "title": True,
}
SIZE_FRAC = {"s": 0.038, "m": 0.046, "l": 0.056}
FONT_CHOICES = ["Helvetica", "Helvetica Neue", "Arial", "Arial Black", "Impact", "Futura", "Avenir Next",
                "Georgia", "Menlo", "Noto Sans Devanagari"]


def caption_cfg(c: dict) -> dict:
    cfg = {**DEFAULT_CAPTIONS, **(c.get("captions") or {})}
    cfg["words_per_cue"] = max(1, min(4, int(cfg.get("words_per_cue") or 3)))
    if cfg["size"] not in SIZE_FRAC:
        cfg["size"] = "m"
    return cfg


def ass_color(hex_color: str, alpha: int = 0) -> str:
    """#RRGGBB → &HAABBGGRR& (ASS is little-endian BGR with inverted alpha)."""
    h = (hex_color or "#FFFFFF").lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}&"


# -------- geometry -----------------------------------------------------------


def piecewise_x_expr(keyframes: list[tuple[float, float]]) -> str:
    if not keyframes:
        return "0"
    if len(keyframes) == 1:
        return f"{keyframes[0][1]:.0f}"
    t_first, x_first = keyframes[0]
    t_last, x_last = keyframes[-1]
    terms = [f"lt(t,{t_first:.3f})*{x_first:.0f}", f"gte(t,{t_last:.3f})*{x_last:.0f}"]
    for (t0, x0), (t1, x1) in zip(keyframes, keyframes[1:]):
        span = max(t1 - t0, 1e-6)
        terms.append(f"gte(t,{t0:.3f})*lt(t,{t1:.3f})*({x0:.0f}+({x1 - x0:.0f})*(t-{t0:.3f})/{span:.3f})")
    return f"clip({'+'.join(terms)},0,in_w-out_w)"


def crop_chain(probe: dict, entry: dict | None, aspect: str, seg_start: float, seg_end: float,
               work: Path, idx: int) -> str:
    W, H = probe["width"], probe["height"]
    cw, ch, cx, cy = crop_geometry(W, H, aspect)
    if not entry or not entry.get("keyframes"):
        return f"crop={cw}:{ch}:{cx}:{cy}"
    cw = int(entry.get("crop", {}).get("w", cw))
    ch = int(entry.get("crop", {}).get("h", ch))
    cy = int(entry["keyframes"][0].get("y", cy))
    max_x = max(0, W - cw)
    local: list[tuple[float, float]] = []
    kfs = sorted(entry["keyframes"], key=lambda k: k["t"])
    # hold the nearest keyframe outside the segment so the expression is flat there
    before = [k for k in kfs if k["t"] < seg_start]
    inside = [k for k in kfs if seg_start <= k["t"] <= seg_end]
    after = [k for k in kfs if k["t"] > seg_end]
    if before:
        local.append((0.0, before[-1]["x"]))
    for k in inside:
        local.append((k["t"] - seg_start, k["x"]))
    if after and not inside and not before:
        local.append((0.0, after[0]["x"]))
    local = [(t, min(max(0.0, float(x)), max_x)) for t, x in local]
    if not local:
        return f"crop={cw}:{ch}:{cx}:{cy}"
    if len(local) > MAX_INLINE_KEYFRAMES:
        cmd_file = work / f"crop_{idx:02d}.cmd"
        cmd_file.write_text("\n".join(f"{t:.3f} crop x {x:.0f};" for t, x in local))
        esc = str(cmd_file.resolve()).replace("\\", "\\\\").replace(":", r"\:")
        return f"sendcmd=f='{esc}',crop={cw}:{ch}:{local[0][1]:.0f}:{cy}"
    return f"crop={cw}:{ch}:x='{piecewise_x_expr(local)}':y={cy}"


def scaled_entry(entry: dict | None, k: float) -> dict | None:
    """The plan is in source pixels; the proxy is smaller. Scale the tracked crop path by k."""
    if not entry or k == 1.0 or not entry.get("keyframes"):
        return entry
    return {**entry, "crop": {"w": int(entry["crop"]["w"] * k) // 2 * 2, "h": int(entry["crop"]["h"] * k) // 2 * 2},
            "keyframes": [{"t": kf["t"], "x": kf["x"] * k, "y": kf.get("y", 0) * k} for kf in entry["keyframes"]]}


def layout_filters(sg: dict, probe: dict, entry: dict | None, plan: dict, aspect: str, size: tuple[int, int],
                   inl: str, outl: str, work: Path, idx: int) -> list[str]:
    """One framing segment (already trimmed to start at t=0) → filter statements from [inl] to [outl] at `size`."""
    W, H = probe["width"], probe["height"]
    OW, OH = size
    if sg["layout"] == "wide":
        pre = ""
        if float(sg.get("scale") or 1.0) > 1.0:
            # Fit + zoom: a region of the frame's own shape, letterboxed — whole lines of a document, bigger
            centre = W / 2 if sg.get("x") is None else float(sg["x"]) * W
            zw, zh, zx, zy = F.zoom_box(W, H, W, H, centre, float(sg["scale"]), float(sg.get("y", 0.5)))
            pre = f"crop={zw}:{zh}:{zx}:{zy},"
        if sg.get("bg") == "black":
            return [f"[{inl}]{pre}scale={OW}:{OH}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                    f"pad={OW}:{OH}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[{outl}]"]
        return [f"[{inl}]{pre}split[{inl}a][{inl}b]",
                f"[{inl}a]scale={OW}:{OH}:force_original_aspect_ratio=increase,crop={OW}:{OH},boxblur=20:2[{inl}bg]",
                f"[{inl}b]scale={OW}:-2[{inl}fg]",
                f"[{inl}bg][{inl}fg]overlay=(W-w)/2:(H-h)/2,setsar=1[{outl}]"]
    if sg["layout"] == "stacked":
        pw, ph, py = F.panel_geometry(W, H, OW, OH)
        top, bottom = F.stacked_seats(sg, entry, plan)
        h1 = OH // 2 // 2 * 2
        return [f"[{inl}]split[{inl}a][{inl}b]",
                f"[{inl}a]crop={pw}:{ph}:{F.x_left(top, pw, W)}:{py},scale={OW}:{h1}:flags=lanczos[{inl}t]",
                f"[{inl}b]crop={pw}:{ph}:{F.x_left(bottom, pw, W)}:{py},scale={OW}:{OH - h1}:flags=lanczos[{inl}u]",
                f"[{inl}t][{inl}u]vstack,setsar=1[{outl}]"]
    cw, ch, cx, cy = crop_geometry(W, H, aspect)
    scale = float(sg.get("scale") or 1.0)
    tracked = sg["target"] == "face" and entry and entry.get("keyframes")
    if scale > 1.0 and tracked:
        # zoom inside the moving face crop: the tracked box first, then a fixed sub-box of it
        tw, th = int(entry.get("crop", {}).get("w", cw)), int(entry.get("crop", {}).get("h", ch))
        zw, zh, zx, zy = F.zoom_box(tw, th, tw, th, tw / 2, scale, float(sg.get("y", 0.5)))
        chain = crop_chain(probe, entry, aspect, sg["t0"], sg["t1"], work, idx) + f",crop={zw}:{zh}:{zx}:{zy}"
    elif scale > 1.0:
        centre = W / 2 if sg["target"] == "centre" or sg.get("x") is None else float(sg["x"]) * W
        zw, zh, zx, zy = F.zoom_box(W, H, cw, ch, centre, scale, float(sg.get("y", 0.5)))
        chain = f"crop={zw}:{zh}:{zx}:{zy}"
    elif tracked:
        chain = crop_chain(probe, entry, aspect, sg["t0"], sg["t1"], work, idx)
    elif sg.get("x") is not None and sg["target"] != "centre":
        chain = f"crop={cw}:{ch}:{F.x_left(sg['x'], cw, W)}:{cy}"
    else:
        chain = f"crop={cw}:{ch}:{cx}:{cy}"
    return [f"[{inl}]{chain},scale={OW}:{OH}:flags=lanczos,setsar=1[{outl}]"]


def video_graph(probe: dict, segs: list[dict], s: float, e: float, entry: dict | None, plan: dict, aspect: str,
                size: tuple[int, int], work: Path, hdr: bool, tag: int = 0) -> str:
    """filter_complex for one kept range [s, e] (input seeked to s): each framing segment trimmed, laid out, then
    concatenated back into one stream — one encode per range, so the audio is never split at a framing switch."""
    pieces = [{**sg, "t0": max(sg["t0"], s), "t1": min(sg["t1"], e)} for sg in segs if sg["t1"] > s and sg["t0"] < e]
    pieces = [p for p in pieces if p["t1"] - p["t0"] >= 0.02] or [{"t0": s, "t1": e, "layout": "single", "target": "face", "x": None}]
    n = len(pieces)
    head = f"[0:v]{TONEMAP + ',' if hdr else ''}split={n}" + "".join(f"[i{j}]" for j in range(n))
    parts = [head]
    for j, pc in enumerate(pieces):
        parts.append(f"[i{j}]trim=start={pc['t0'] - s:.3f}:end={pc['t1'] - s:.3f},setpts=PTS-STARTPTS[t{j}]")
        parts += layout_filters(pc, probe, entry, plan, aspect, size, f"t{j}", f"o{j}", work, tag * 100 + j)
    parts.append("".join(f"[o{j}]" for j in range(n)) + f"concat=n={n}:v=1:a=0[vf]")
    return ";".join(parts)


# -------- ffmpeg steps -------------------------------------------------------


def ass_filter(ass: Path) -> str:
    esc = str(ass.resolve()).replace("\\", "\\\\").replace(":", r"\:").replace("'", r"\'")
    return f"ass='{esc}'"


def extract_segment(src: Path, s: float, e: float, out: Path, graph: str, size: tuple[int, int],
                    q: dict, hdr: bool, ass: Path | None = None, offset: float = 0.0) -> None:
    """One kept range through its framing graph (`video_graph`, ends in [vf]) with a short audio fade at each edge.
    With `ass` the captions burn in the same encode: they are timed on the clip's output timeline, so the frames are
    shifted by `offset` (where this range starts in the clip) for libass and back to 0 after — the ranges still concat
    by stream copy."""
    dur = e - s
    out_label = "vf"
    if ass:
        graph += f";[vf]setpts=PTS+{offset:.3f}/TB,{ass_filter(ass)},setpts=PTS-STARTPTS[vc]"
        out_label = "vc"
    af = f"afade=t=in:st=0:d={FADE},afade=t=out:st={max(0.0, dur - FADE):.3f}:d={FADE}"
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.3f}", "-i", str(src), "-t", f"{dur:.3f}",
           "-filter_complex", graph, "-map", f"[{out_label}]", "-map", "0:a:0?",
           "-af", af, *video_codec_args(q), "-pix_fmt", "yuv420p", "-r", str(OUT_FPS),
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    proc = run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"segment {s:.2f}-{e:.2f} failed: {proc.stderr[-800:]}")


def concat(segments: list[Path], out: Path, work: Path) -> None:
    if len(segments) == 1:
        shutil.copy(segments[0], out)
        return
    listing = work / "concat.txt"
    listing.write_text("\n".join(f"file '{p.resolve()}'" for p in segments))
    proc = run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                "-c", "copy", str(out)], check=False)
    if proc.returncode != 0:
        raise RuntimeError("concat failed: " + proc.stderr[-800:])


def measure_loudness(path: Path) -> dict | None:
    I, TP, LRA = LOUDNORM
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af",
                           f"loudnorm=I={I}:TP={TP}:LRA={LRA}:print_format=json", "-f", "null", "-"],
                          capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None


def normalise(src: Path, dest: Path, two_pass: bool) -> None:
    I, TP, LRA = LOUDNORM
    af = f"loudnorm=I={I}:TP={TP}:LRA={LRA}"
    if two_pass:
        m = measure_loudness(src)
        if m:
            af += (f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
                   f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    proc = run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", af, "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(dest)], check=False)
    if proc.returncode != 0:
        raise RuntimeError("loudnorm failed: " + proc.stderr[-800:])


def cover_time(c: dict) -> float:
    """Output time of the clip's cover frame: the reviewer's pick (source seconds) or 0.6 s in."""
    t = c.get("cover")
    if t is None:
        return 0.6
    total = sum(e - s for s, e in kept_ranges(c))
    return min(max(0.0, output_time(c, float(t))), max(0.0, total - 0.1))


def thumbnail(video: Path, dest: Path, t: float = 0.6) -> None:
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "3",
         str(dest)], check=False)


# -------- captions -----------------------------------------------------------


def ass_time(seconds: float) -> str:
    cs = int(round(max(0.0, seconds) * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")")


def has_devanagari(words: list[dict]) -> bool:
    return any(re.search(r"[ऀ-ॿ]", w["w"]) for w in words[:200])


def cue_chunks(words: list[dict], per_cue: int = 3) -> list[list[dict]]:
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    for w in words:
        if w.get("deleted") or not (w.get("w") or "").strip():
            continue
        if cur:
            pause = w["start"] - cur[-1]["end"]
            if pause >= CUE_PAUSE or len(cur) >= per_cue or cur[-1]["w"][-1:] in ".!?,;:":
                chunks.append(cur)
                cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


def build_ass(c: dict, words: list[dict], aspect: str, dest: Path, title: str | None) -> int:
    """Word-highlight captions + the title card, on the output timeline, styled per the clip's settings."""
    cfg = caption_cfg(c)
    W, H = OUTPUT_SIZE[aspect]
    deva = has_devanagari(words)
    font = cfg["font"] if cfg["font"] and not deva else ("Noto Sans Devanagari" if deva else "Helvetica")
    cap_size = int(H * SIZE_FRAC[cfg["size"]])
    title_size = int(H * 0.036)
    side = int(W * 0.07)
    tall = aspect == "9x16"
    # Placement: bottom sits above the platform UI (bottom ~20% on 9:16); top sits under the title card.
    if cfg["position"] == "top":
        align, margin_v = 8, int(H * (0.20 if tall else 0.10))
    elif cfg["position"] == "middle":
        align, margin_v = 5, 0
    else:
        align, margin_v = 2, int(H * (0.28 if tall else 0.10))
    title_margin = int(H * (0.11 if tall else 0.06))
    primary = ass_color(cfg["color"])
    hl = ass_color(cfg["highlight"])
    if cfg["style"] == "box":
        border_style, outline, shadow, back = 3, max(6, cap_size // 6), 0, "&H90000000&"
    else:
        border_style, outline, shadow, back = 1, max(3, cap_size // 14), max(1, cap_size // 30), "&H80000000&"

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{cap_size},{primary},{hl},&H00000000,{back},-1,0,0,0,100,100,0,0,{border_style},{outline},{shadow},{align},{side},{side},{margin_v},1
Style: Title,{font},{title_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,3,{max(2, title_size // 12)},0,8,{side},{side},{title_margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines: list[str] = []
    n = 0
    offset = 0.0
    up = cfg["uppercase"]
    # a kinetic phrase replaces the captions while it is on screen
    quiet = [(output_time(c, float(v["t0"])), output_time(c, float(v["t1"]))) for v in c.get("visuals") or []
             if v.get("kind") == "kinetic"]
    if cfg["enabled"]:
        for s_, e_ in kept_ranges(c):
            seg_words = [w for w in words if w["end"] > s_ + 0.01 and w["start"] < e_ - 0.01]
            for chunk in cue_chunks(seg_words, cfg["words_per_cue"]):
                if cfg["style"] == "highlight":
                    for i, w in enumerate(chunk):
                        a = max(s_, w["start"]) - s_ + offset
                        b = (chunk[i + 1]["start"] if i + 1 < len(chunk) else min(e_, chunk[-1]["end"])) - s_ + offset
                        b = max(b, a + 0.08)
                        if any(a < qb and b > qa for qa, qb in quiet):
                            continue
                        parts = []
                        for j, ww in enumerate(chunk):
                            txt = ass_escape(ww["w"].upper() if up else ww["w"])
                            parts.append(f"{{\\c{hl}}}{txt}{{\\c{primary}}}" if j == i else txt)
                        lines.append(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Cap,,0,0,0,,{' '.join(parts)}")
                        n += 1
                else:
                    a = max(s_, chunk[0]["start"]) - s_ + offset
                    b = max(a + 0.08, min(e_, chunk[-1]["end"]) - s_ + offset)
                    if any(a < qb and b > qa for qa, qb in quiet):
                        continue
                    txt = " ".join(ass_escape(ww["w"].upper() if up else ww["w"]) for ww in chunk)
                    lines.append(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Cap,,0,0,0,,{txt}")
                    n += 1
            offset += e_ - s_
    if title and cfg.get("title", True):
        lines.append(f"Dialogue: 1,{ass_time(0)},{ass_time(TITLE_SECONDS)},Title,,0,0,0,,"
                     f"{{\\fad(150,350)}}{ass_escape(title)}")
    dest.write_text(header + "\n".join(lines) + "\n")
    return n


def output_time(c: dict, t: float) -> float:
    """Source time → output-timeline time for a clip with internal cuts."""
    out = 0.0
    for s_, e_ in kept_ranges(c):
        if t < s_:
            return out
        if t <= e_:
            return out + (t - s_)
        out += e_ - s_
    return out


def render_frame(ws: Workspace, c: dict, t: float, words: list[dict], dest: Path) -> None:
    """One frame at source time t through the real crop + libass path — the exact caption preview."""
    from .brand import with_brand
    c = with_brand(ws, c)
    aspect = c.get("aspect") or "9x16"
    size = OUTPUT_SIZE[aspect]
    probe = probe_video(ws.proxy)
    plan = load_plan(ws)
    entry = (plan.get("candidates") or {}).get(c["id"])
    if entry and entry.get("aspect") != aspect:
        entry = None
    segs = F.resolve_segments(c, entry, words, plan)
    sw = (plan.get("source") or {}).get("w") or probe["width"]
    entry = scaled_entry(F.motion_entry(entry, c), probe["width"] / sw)
    work = ws.output / ".work" / "frame"
    work.mkdir(parents=True, exist_ok=True)
    ass = work / f"{c['id']}.ass"
    build_ass(c, words, aspect, ass, c.get("title") or None)
    ot = output_time(c, t)
    sg = F.segment_at(segs, t) or {"t0": t, "t1": t + 0.04, "layout": "single", "target": "face", "x": None}
    graph = video_graph(probe, [{**sg, "t0": t, "t1": t + 0.04}], t, t + 0.04, entry, plan, aspect, size, work, False)
    esc = str(ass.resolve()).replace("\\", "\\\\").replace(":", r"\:").replace("'", r"\'")
    graph += f";[vf]setpts=PTS+{ot:.3f}/TB,ass='{esc}'[vo]"
    proc = run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(ws.proxy), "-frames:v", "1",
                "-filter_complex", graph, "-map", "[vo]", "-q:v", "4", str(dest)], check=False)
    if proc.returncode != 0:
        raise RuntimeError("frame render failed: " + proc.stderr[-600:])


# -------- caption-grade transcript per clip ----------------------------------


def clip_words(ws: Workspace, c: dict, base_words: list[dict], provider: str, progress: Progress) -> list[dict]:
    """Paid Scribe on the clip's audio, only when this video was fetched with `--provider elevenlabs`; else the base words."""
    cache = ws.transcript / f"words_{c['id']}.json"
    cached = ws.read_json(cache)
    if cached:
        return apply_fixlist(cached["words"], ws)
    if provider == "elevenlabs" and T.scribe_available():
        s, e = float(c["in"]) - SCRIBE_PAD, float(c["out"]) + SCRIBE_PAD
        s = max(0.0, s)
        progress("captions", f"{c['id']}: ElevenLabs Scribe on {human_duration(e - s)} of audio")
        try:
            with T.tempdir() as tmp:
                audio = Path(tmp) / f"{c['id']}.flac"
                T.extract_audio(ws.video, audio, s, e)
                resp = T.scribe(audio, ws.inputs.get("language"))
            words = T.words_from_scribe(resp, offset=s)
            ws.write_json(cache, T.word_json("elevenlabs", resp.get("language_code"), words,
                                             clip_offset=s, model=T.SCRIBE_MODEL))
            ws.log("api_usage.md", f"elevenlabs scribe {c['id']} {e - s:.1f}s")
            return apply_fixlist(words, ws)
        except Exception as exc:  # fall back rather than fail the clip
            ws.log("errors.log", f"scribe {c['id']}: {exc}")
            progress("captions", f"{c['id']}: Scribe failed ({exc}); using the base transcript")
    return base_words


def apply_fixlist(words: list[dict], ws: Workspace) -> list[dict]:
    """Word edits were made against the base transcript; carry them onto another provider's words as text substitutions."""
    from .candidates import fixlist
    subs = fixlist(ws)
    if not subs:
        return words
    out = []
    for w in words:
        key = w["w"].strip().lower().strip(".,!?;:")
        if key in subs:
            w = {**w, "w": subs[key]}
            if not subs[key]:
                w["deleted"] = True
        out.append(w)
    return out


# -------- per clip -----------------------------------------------------------


def check_approved(ws: Workspace, clip_id: str) -> None:
    data = ws.read_json(ws.approved)
    if not data:
        raise RuntimeError("REFUSING TO RENDER: approved.json does not exist. Approve clips in the review page first.")
    if clip_id not in (data.get("clip_ids") or []):
        raise RuntimeError(f"REFUSING TO RENDER: {clip_id} is not in approved.json")


def output_base(ws: Workspace, c: dict) -> Path:
    return ws.output / f"{c['rank']:02d}_{c.get('slug') or c['id']}_{c.get('aspect', '9x16')}"


def render_clip(ws: Workspace, c: dict, base_words: list[dict], provider: str, progress: Progress,
                quality: str = "final", captions: bool = True) -> dict:
    check_approved(ws, c["id"])
    from .brand import with_brand
    c = with_brand(ws, c)
    aspect = c.get("aspect") or "9x16"
    size = OUTPUT_SIZE[aspect]
    q = QUALITY[quality]
    probe = probe_video(ws.video)
    hdr = is_hdr(probe)
    plan = load_plan(ws)
    entry = (plan.get("candidates") or {}).get(c["id"])
    if entry and entry.get("aspect") != aspect:
        entry = None
    ranges = kept_ranges(c)
    total = sum(e - s for s, e in ranges)
    base = output_base(ws, c)
    work = ws.output / ".work" / c["id"]
    work.mkdir(parents=True, exist_ok=True)
    progress("render", f"{c['id']}: {len(ranges)} range(s) · {human_duration(total)} · {size[0]}x{size[1]} · "
             f"framing {entry.get('mode') if entry else 'centre'}")

    framing = F.resolve_segments(c, entry, base_words, plan)
    # The edit decision list: written beside the plan; its route says whether an overlay pass follows.
    from . import edl as E
    from . import hyperframes as HF
    edl = E.compile_clip(ws, c, framing, probe.get("duration"))
    errs = E.validate(edl)
    if errs:
        raise RuntimeError("EDL invalid: " + "; ".join(errs))
    E.write(ws, edl)
    overlay_pass = edl["render"]["backend"] == "ffmpeg+overlay"
    if overlay_pass:
        ok, why = HF.available()
        if not ok and any(t["kind"] == "graphic" for t in edl["tracks"]):
            progress("render", f"{c['id']}: kinetic phrases / bio cards need HyperFrames ({why}) — rendered without them")
            edl["tracks"] = [t for t in edl["tracks"] if t["kind"] != "graphic"]
            c = {**c, "visuals": [v for v in c.get("visuals") or [] if v.get("kind") == "punch"]}   # captions stay on
        if not ok and any(t["kind"] == "text" and t["clips"][0].get("motion") == "spring" for t in edl["tracks"]):
            progress("render", f"{c['id']}: spring title needs HyperFrames ({why}) — the title fades instead")
            edl["tracks"] = [t for t in edl["tracks"] if t["kind"] != "text"] + \
                [{**t, "clips": [{**t["clips"][0], "motion": "fade"}]} for t in edl["tracks"] if t["kind"] == "text"]
            c = {**c, "overlay": {**E.overlay_of(c), "title": "fade"}}
            overlay_pass = E.route(edl) == "ffmpeg+overlay"
    sw = (plan.get("source") or {}).get("w") or probe["width"]
    entry = scaled_entry(F.motion_entry(entry, c), probe["width"] / sw)
    # Captions are built first so they burn in the same encode as the framing: one encode per frame, not two.
    ass, cues = None, 0
    spring_title = False
    if captions:
        words = clip_words(ws, c, base_words, provider, progress)
        ass = base.with_suffix(".ass")
        spring_title = overlay_pass and (c.get("title") or "").strip() and E.overlay_of(c)["title"] == "spring"
        cues = build_ass(c, words, aspect, ass, None if spring_title else (c.get("title") or None))

    progress("render", f"{c['id']}: {'burning captions · ' if ass else ''}encoding with {video_encoder()}")
    segs, offset = [], 0.0
    for i, (s, e) in enumerate(ranges):
        seg = work / f"seg_{i:02d}.mp4"
        extract_segment(ws.video, s, e, seg, video_graph(probe, framing, s, e, entry, plan, aspect, size, work, hdr, i),
                        size, q, hdr, ass, offset)
        segs.append(seg)
        offset += e - s
    joined = work / "joined.mp4"
    concat(segs, joined, work)
    if ass:
        progress("render", f"{c['id']}: {cues} caption cues burned")

    if overlay_pass:
        joined = overlay(ws, c, edl, joined, work, size, q, spring_title, progress)
    final = base.with_suffix(".mp4")
    progress("render", f"{c['id']}: normalising audio")
    normalise(joined, final, two_pass=(quality == "final"))
    thumbnail(final, base.with_suffix(".jpg"), cover_time(c))
    write_post_text(ws, c, base.with_suffix(".txt"))
    shutil.rmtree(work, ignore_errors=True)

    fp = probe_video(final)
    drift = abs(fp["duration"] - total)
    result = {"id": c["id"], "file": final.name, "thumb": base.with_suffix(".jpg").name,
              "text": base.with_suffix(".txt").name, "duration": round(fp["duration"], 2),
              "size_mb": round(fp["size_bytes"] / 1024**2, 1), "aspect": aspect,
              "framing": entry.get("mode") if entry else "centre", "cues": cues,
              "drift": round(drift, 3), "quality": quality, "backend": edl["render"]["backend"] if overlay_pass else "ffmpeg"}
    if drift > 0.2:
        result["warning"] = f"duration drifts {drift:.2f}s from the EDL"
    progress("render", f"{c['id']}: done → {final.name} ({result['size_mb']} MB)")
    return result


def overlay(ws: Workspace, c: dict, edl: dict, joined: Path, work: Path, size: tuple[int, int], q: dict,
            spring_title: bool, progress: Progress) -> Path:
    """The `ffmpeg+overlay` route: HyperFrames draws the sprung title (alpha), ffmpeg lays it on and mixes the SFX."""
    from . import hyperframes as HF
    from .brand import for_workspace
    mov = None
    if spring_title:
        kit = for_workspace(ws) or {}
        pal, fonts = kit.get("palette") or {}, kit.get("fonts") or {}
        font = fonts.get("title") or caption_cfg(c)["font"] or "Helvetica"
        style = {"bg": pal.get("bg", "rgba(0,0,0,0.63)"), "color": pal.get("text", "#FFFFFF"),
                 "font": f"'{font}', 'Noto Sans Devanagari', 'Helvetica Neue', sans-serif",
                 "top_frac": 0.11 if (c.get("aspect") or "9x16") == "9x16" else 0.06}
        project = HF.title_composition(work / "hf_title", c["title"].strip(), size, style, TITLE_SECONDS)
        mov = work / "title.mov"
        progress("render", f"{c['id']}: HyperFrames · title spring-in ({TITLE_SECONDS}s, alpha)")
        HF.render_overlay(project, mov)
    layers = [(mov, 0.0)] if mov else []
    for g in next((t["clips"] for t in edl["tracks"] if t["kind"] == "graphic"), []):
        project = HF.graphic_composition(work / f"hf_{g['id']}", g["kind"], g["vals"], size, g["dur"])
        gm = work / f"{g['id']}.mov"
        progress("render", f"{c['id']}: HyperFrames · {g['id']} {g['kind']} ({g['dur']:.1f}s, alpha)")
        HF.render_overlay(project, gm)
        layers.append((gm, g["at"]))
    punches = [{**m, "a": m["at"], "b": m["at"] + m["dur"]} for m in next((t["clips"] for t in edl["tracks"] if t["kind"] == "motion"), [])]
    motion = None
    if punches:
        from . import visuals as VS
        motion = {"zoom": VS.zoom_expr(punches), "sx": VS.shake_expr(punches, 0, size[0] * 0.012),
                  "sy": VS.shake_expr(punches, 1, size[1] * 0.008), "anchor_y": punches[0]["anchor_y"]}
        progress("render", f"{c['id']}: {len(punches)} punch-in(s)")
    fx = next((t["clips"] for t in edl["tracks"] if t["kind"] == "sfx"), [])
    if fx:
        progress("render", f"{c['id']}: mixing {len(fx)} sound effect(s)")
    out = work / "overlaid.mp4"
    HF.composite(joined, out, layers, fx, work / "sfx", video_codec_args(q), OUT_FPS, motion=motion, size=size)
    return out


def write_post_text(ws: Workspace, c: dict, dest: Path) -> None:
    info = ws.read_json(ws.info, {})
    url = info.get("webpage_url", "")
    link = f"{url}&t={int(c['in'])}s" if url and "?" in url else (f"{url}?t={int(c['in'])}s" if url else "")
    tags = " ".join(f"#{t.lstrip('#')}" for t in c.get("hashtags") or [])
    body = [c.get("title") or "", "", c.get("post_caption") or "", "", tags, "",
            f"Source: {link}" if link else "", f"Range: {timecode(c['in'])}–{timecode(c['out'])}"]
    dest.write_text("\n".join(body).strip() + "\n")


# -------- all approved -------------------------------------------------------


def render_all(ws: Workspace, progress: Progress, quality: str = "final", captions: bool = True,
               only: list[str] | None = None) -> list[dict]:
    data = load_candidates(ws)
    approved = ws.read_json(ws.approved, {}).get("clip_ids") or []
    todo = [c for c in data.get("candidates", []) if c["id"] in approved and (only is None or c["id"] in only)]
    if not todo:
        raise RuntimeError("nothing approved to render")
    provider = ws.inputs.get("provider") or "auto"
    from .candidates import load_words
    base_words = load_words(ws)
    ws.set_phase("rendering")
    ws.output.mkdir(exist_ok=True)
    results: list[dict] = []
    for c in sorted(todo, key=lambda c: c.get("rank") or 99):
        try:
            results.append(render_clip(ws, c, base_words, provider, progress, quality, captions))
        except Exception as exc:
            ws.log("failures.md", f"{c['id']}: {exc}")
            progress("render", f"{c['id']}: FAILED — {exc}")
            results.append({"id": c["id"], "error": str(exc)})
    prev = ws.read_json(ws.output / "results.json", [])
    merged = {r["id"]: r for r in prev}
    for r in results:
        merged[r["id"]] = r
    ws.write_json(ws.output / "results.json", list(merged.values()))
    write_index(ws, data, list(merged.values()))
    ws.mark_stage("render", status="ok", clips=[r["id"] for r in results if "file" in r],
                  failed=[r["id"] for r in results if "error" in r])
    ws.set_phase("done")
    return results


def write_index(ws: Workspace, data: dict, results: list[dict]) -> None:
    info = ws.read_json(ws.info, {})
    by_id = {c["id"]: c for c in data.get("candidates", [])}
    lines = [f"# Clips — {info.get('title', ws.name)}", "", f"Source: {info.get('webpage_url', '')}", ""]
    for r in sorted(results, key=lambda r: by_id.get(r["id"], {}).get("rank", 99)):
        c = by_id.get(r["id"], {})
        if "error" in r:
            lines.append(f"- **{r['id']}** FAILED: {r['error']}")
            continue
        lines.append(f"## {c.get('rank', '?')}. {c.get('title') or r['id']}")
        lines.append(f"- file: `output/{r['file']}` · {r['duration']}s · {r['aspect']} · framing {r['framing']} · "
                     f"{r['cues']} cues · {r['size_mb']} MB")
        lines.append(f"- source range: {timecode(c.get('in', 0))}–{timecode(c.get('out', 0))}"
                     + (f" with {len(c.get('cuts') or [])} internal cut(s)" if c.get("cuts") else ""))
        if r.get("warning"):
            lines.append(f"- warning: {r['warning']}")
        lines.append("")
    (ws.output / "index.md").write_text("\n".join(lines))
