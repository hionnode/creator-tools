"""Export one approved reel clip for the editor's NLE instead of burning everything in.

    reel.py export --workspace <video id> --clip c04

What is baked and what stays editable:

    V1  the framed picture (the desk's crop and framing decisions), no captions, no graphics, no punch-ins —
        rendered once by the ordinary ffmpeg path; punch-ins arrive as **scale keyframes** on it
    V2  graphics as alpha ProRes clips: the title card, kinetic phrases, bio cards (HyperFrames, as in the overlay pass)
    A1  the clip's own sound (loudness-normalised with the picture)
    A2  SFX as WAV clips
    captions.srt   word-timed captions, silent while a kinetic phrase is on screen
    markers        jump cuts, pinned notes, self-check findings, each visual's id

Rendering the picture is a render, so the clip must be approved (`approved.json`), exactly as for Approve & cut.
The package lands in `<workspace>/output/export/<clip>-<stamp>/` with the same README and verification as a shoot.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import candidates as C
from . import render as R
from . import timeline as T
from .workspace import Workspace, now_iso, probe_video


def captions(c: dict, words: list[dict]) -> list[tuple[float, float, str]]:
    cfg = R.caption_cfg(c)
    quiet = [(R.output_time(c, float(v["t0"])), R.output_time(c, float(v["t1"]))) for v in c.get("visuals") or []
             if v.get("kind") == "kinetic"]
    cues, offset = [], 0.0
    for s_, e_ in C.kept_ranges(c):
        seg = [w for w in words if w["end"] > s_ + 0.01 and w["start"] < e_ - 0.01]
        for ch in R.cue_chunks(seg, cfg["words_per_cue"]):
            a = max(s_, ch[0]["start"]) - s_ + offset
            b = max(a + 0.08, min(e_, ch[-1]["end"]) - s_ + offset)
            if any(a < qb and b > qa for qa, qb in quiet):
                continue
            text = " ".join(w["w"].upper() if cfg["uppercase"] else w["w"] for w in ch)
            cues.append((a, b, text))
        offset += e_ - s_
    return cues


def punch_keys(c: dict, kit: dict | None, overrides: dict) -> list[tuple[float, float]]:
    """Punch-ins as scale keyframes on V1: the spring sampled at 10 Hz across each window (the NLE interpolates)."""
    import math
    from .framing import SPRINGS
    from .visuals import resolve
    keys: list[tuple[float, float]] = []
    for v in c.get("visuals") or []:
        if v.get("kind") != "punch":
            continue
        vals, _ = resolve(v, kit, overrides)
        a, b = R.output_time(c, v["t0"]), R.output_time(c, v["t1"])
        w, z = SPRINGS.get(vals["spring"], SPRINGS["default"])
        wd = w * math.sqrt(1 - z * z)
        step = lambda u: 0.0 if u <= 0 else 1 - math.exp(-z * w * u) * (math.cos(wd * u) + (z / math.sqrt(1 - z * z)) * math.sin(wd * u))  # noqa: E731
        t = a - 0.1
        keys.append((max(0.0, t), 1.0))
        while t <= b + 0.6:
            t += 0.1
            zoom = 1 + (vals["zoom"] - 1) * step(t - a) * (1 - step(t - max(a, b - vals["out"])))
            keys.append((round(t, 3), round(zoom, 4)))
        keys.append((round(t + 0.1, 3), 1.0))
    return keys


def export_clip(ws: Workspace, clip_id: str, progress=print, verify: bool = True) -> dict:
    from . import hyperframes as HF
    from . import shoot as SH
    from .brand import for_workspace, with_brand
    R.check_approved(ws, clip_id)
    data = C.load(ws)
    c = next((x for x in data.get("candidates", []) if x["id"] == clip_id), None)
    if not c:
        raise ValueError(f"no clip {clip_id}")
    c = with_brand(ws, c)
    kit, overrides = for_workspace(ws), data.get("house_overrides") or {}
    words = C.load_words(ws)
    stamp = now_iso()[:19].replace(":", "")
    out = ws.output / "export" / f"{clip_id}-{stamp}"
    (out / "graphics").mkdir(parents=True, exist_ok=True)
    (out / "sfx").mkdir(parents=True, exist_ok=True)

    # 1 · the framed picture with its sound: the plain ffmpeg route, no captions, no overlays, no punch-ins
    # its own slug, so the owner's rendered reel in output/ is never overwritten by the export's picture
    plain = {**c, "overlay": {"title": "fade", "sfx": False}, "visuals": [], "slug": f"{c.get('slug') or c['id']}_export_picture"}
    progress("export", f"{clip_id}: rendering the framed picture (no captions, no graphics)")
    res = R.render_clip(ws, plain, words, "auto", progress, quality="final", captions=False)
    pic = out / f"{clip_id}_picture.mp4"
    shutil.move(str(ws.output / res["file"]), pic)
    for k in ("thumb", "text"):
        (ws.output / res[k]).unlink(missing_ok=True)
    pp = probe_video(pic)
    total = float(pp["duration"])
    size = R.OUTPUT_SIZE[c.get("aspect") or "9x16"]

    # 2 · graphics as alpha clips
    from . import edl as E
    edl = E.compile_clip(ws, c, [], pp.get("duration"))
    gfx: list[tuple[str, float, float]] = []
    ok, why = HF.available()
    title = (c.get("title") or "").strip()
    if ok and title and R.caption_cfg(c).get("title", True):
        pal, fonts = (kit or {}).get("palette") or {}, (kit or {}).get("fonts") or {}
        style = {"bg": pal.get("bg", "rgba(0,0,0,0.63)"), "color": pal.get("text", "#FFFFFF"),
                 "font": f"'{fonts.get('title') or R.caption_cfg(c)['font'] or 'Helvetica'}', 'Noto Sans Devanagari', sans-serif",
                 "top_frac": 0.11 if (c.get("aspect") or "9x16") == "9x16" else 0.06}
        proj = HF.title_composition(out / ".hf" / "title", title, size, style, R.TITLE_SECONDS)
        progress("export", f"{clip_id}: title card (alpha)")
        HF.render_overlay(proj, out / "graphics" / "T-1_title.mov")
        gfx.append(("graphics/T-1_title.mov", 0.0, R.TITLE_SECONDS))
    for g in next((t["clips"] for t in edl["tracks"] if t["kind"] == "graphic"), []):
        if not ok:
            break
        proj = HF.graphic_composition(out / ".hf" / g["id"], g["kind"], g["vals"], size, g["dur"])
        progress("export", f"{clip_id}: {g['id']} {g['kind']} (alpha)")
        name = f"graphics/{g['id']}_{g['kind']}.mov"
        HF.render_overlay(proj, out / name)
        gfx.append((name, g["at"], g["dur"]))
    shutil.rmtree(out / ".hf", ignore_errors=True)

    # 3 · SFX as clips
    from . import sfx as SFX
    fx = next((t["clips"] for t in edl["tracks"] if t["kind"] == "sfx"), [])
    for cl in fx:
        SFX.ensure(cl["name"], out / "sfx")

    # 4 · captions
    cues = captions(c, words)
    (out / "captions.srt").write_text(T.to_srt(cues))

    # 5 · the timeline
    tl = T.Timeline(f"{clip_id} — {title or 'reel'}", fps=(R.OUT_FPS, 1), width=size[0], height=size[1])
    tl.sources["pic"] = T.Source(str(pic), total, (R.OUT_FPS, 1), size[0], size[1], True, True, 2, 48000, pic.name)
    v2, a2 = [], []
    for i, (name, at, dur) in enumerate(gfx):
        sid = f"g{i}"
        tl.sources[sid] = T.Source(str(out / name), dur, (30, 1), size[0], size[1], True, False, name=Path(name).name)
        v2.append(T.Item(sid, 0.0, dur, at, name=Path(name).stem))
    for cl in fx:
        wav = out / "sfx" / f"{cl['name']}.wav"
        dur = max(0.05, SFX_DURATION.get(cl["name"], 0.3))
        tl.sources.setdefault(f"fx-{cl['name']}", T.Source(str(wav), dur, (R.OUT_FPS, 1), has_video=False, audio_channels=1, name=wav.name))
        a2.append(T.Item(f"fx-{cl['name']}", 0.0, dur, cl["at"], volume_db=float(cl.get("gain_db", -6)), name=cl["name"]))
    fps = tl.fps
    tl.tracks = [T.Track("V1 · picture (framed)", "video", [T.Item("pic", 0.0, total, 0.0, scale_keys=punch_keys(c, kit, overrides), video_only=True, name=pic.stem)]),
                 *T.tracks_for("V2 · graphics (alpha)", "video", v2, fps),
                 T.Track("A1 · sound", "audio", [T.Item("pic", 0.0, total, 0.0, name="sound")]),
                 *T.tracks_for("A2 · SFX", "audio", a2, fps)]
    tl.tracks = [t for t in tl.tracks if t.items]
    acc = 0.0
    for s_, e_ in C.kept_ranges(c)[:-1]:
        acc += e_ - s_
        tl.markers.append(T.Marker(acc, "jump cut", note="a transcript cut joins here", color="orange"))
    for v in c.get("visuals") or []:
        tl.markers.append(T.Marker(R.output_time(c, v["t0"]), f"{v['id']} {v['kind']}", color="yellow"))
    for n in c.get("word_notes") or []:
        at = n.get("at", "")
        t = next((R.output_time(c, v["t0"]) for v in c.get("visuals") or [] if v["id"] == at), None)
        if t is None and at.startswith("w") and at[1:].isdigit() and int(at[1:]) < len(words):
            t = R.output_time(c, words[int(at[1:])]["start"])
        if t is not None:
            tl.markers.append(T.Marker(t, "note", note=n.get("text", ""), color="blue"))
    sc = ws.read_json(ws.path / "review" / "selfcheck.json", {}) or {}
    for asp, a in ((sc.get("clips") or {}).get(clip_id, {}).get("scores") or {}).items():
        if a.get("score", 10) < 8:
            for e in a.get("evidence") or []:
                tl.markers.append(T.Marker(float(e["ot"]), f"self-check: {asp} {a['score']}", note=e.get("note", ""), color="red"))
    (out / "timeline.fcpxml").write_text(T.to_fcpxml(tl))
    (out / "timeline.xml").write_text(T.to_xmeml(tl))
    (out / "timeline.expected.json").write_text(json.dumps(T.summary(tl)))
    (out / "README-for-the-editor.md").write_text(readme(c, tl, bool(cues), gfx, why if not ok else ""))
    result = {"event": "exported", "clip": clip_id, "package": str(out), "picture": pic.name, "graphics": len(gfx),
              "sfx": len(fx), "captions": len(cues), "markers": len(tl.markers)}
    if verify:
        result["verify"] = SH.verify_files(out / "timeline.expected.json", [out / "timeline.fcpxml", out / "timeline.xml"])
        (out / "verify.json").write_text(json.dumps(result["verify"], indent=1))
    return result


SFX_DURATION = {"whoosh": 0.45, "pop": 0.09, "click": 0.03, "thump": 0.25}


def readme(c: dict, tl: T.Timeline, has_captions: bool, gfx: list, hf_missing: str) -> str:
    return f"""# {c['id']} — {c.get('title') or 'reel'} · prepped for the finish

Exported by the channel desk on {now_iso()[:10]}. The picture is framed (the desk's crop decisions are baked into
`{c['id']}_picture.mp4`); everything else is yours to change.

## Open it
- **DaVinci Resolve:** File → Import → Timeline → `timeline.fcpxml`.{' Captions: File → Import → Subtitle → `captions.srt`.' if has_captions else ''}
- **Premiere Pro:** File → Import → `timeline.xml`.{' Captions: import `captions.srt` and drag it onto the timeline.' if has_captions else ''}

## On the timeline ({tl.fps[0]} fps, {tl.width}×{tl.height})
- **V1** the framed picture. Punch-ins are **scale keyframes** on it — retime or delete them.
- **V2** {len(gfx)} graphic clip(s) with transparency (title, kinetic phrases, bio cards).{(' Not included: ' + hf_missing) if hf_missing else ''}
- **A1** the clip's sound, loudness-normalised to −14 LUFS. **A2** sound effects.
- **Markers:** jump cuts, where each visual starts, notes pinned in review, and any self-check finding below 8.

Checked before hand-off by two independent readers (`verify.json`); not yet opened in your NLE by us. If a clip
lands on the wrong frame, note the clip and the frame and tell us.
"""
