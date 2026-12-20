"""EDL v1: the edit decision list the desk writes for one approved clip, and which renderer it needs.

    plan/edl_<clip>.json
    {"version": 1, "clip": "c04", "canvas": {"w": 1080, "h": 1920, "fps": 30},
     "sources": {"main": {"path": "source/video.mp4", "duration": 1735.2}},
     "tracks": [
       {"id": "v1", "kind": "video", "clips": [{"id": "c04a", "src": "main", "in": 666.53, "out": 677.25, "at": 0,
                                                "framing": [{"t0", "t1", "layout", "target", "x"}]}, …]},
       {"id": "a1", "kind": "audio", "follows": "v1", "fade_ms": 30},
       {"id": "t1", "kind": "text", "clips": [{"at": 0, "dur": 2.6, "text": "…", "style": "title", "motion": "spring"}]},
       {"id": "fx", "kind": "sfx", "clips": [{"at": 0.12, "name": "pop", "gain_db": -6}, …]}],
     "captions": {"words_ref": "transcript/words.json", "edits_ref": "transcript/word_edits.json", "style": "highlight",
                  "words_per_cue": 3},
     "audio": {"loudnorm": {"I": -14, "TP": -1, "LRA": 11}},
     "motion": "linear" | "spring:default", "cover": 0.6,
     "render": {"backend": "ffmpeg" | "ffmpeg+overlay"}}

The clip's `overlay` settings decide the extra tracks: `{"title": "fade" | "spring", "sfx": false | true}`. Without
either, the EDL routes to plain ffmpeg — `render.py` alone, fast and pinned by G8. With a spring title or SFX it routes
to `ffmpeg+overlay`: ffmpeg still renders the reel (cuts, framing, captions), HyperFrames renders only the overlay
(the title, transparent ProRes 4444, a few seconds), and one ffmpeg pass lays it on, mixes the SFX and re-normalises.
"""

from __future__ import annotations

from . import candidates as C
from . import framing as F
from . import render as R
from .workspace import Workspace

OVERLAY = {"title": "fade", "sfx": False}
SFX_GAIN_DB = -6        # dB on a −1 dBFS-peak effect: peaks just under loudnormed speech (≈ −6.5 dBFS)
TITLE_SFX, CUT_SFX = "pop", "whoosh"


def overlay_of(c: dict) -> dict:
    o = {**OVERLAY, **(c.get("overlay") or {})}
    o["title"] = o["title"] if o["title"] in ("fade", "spring") else "fade"
    o["sfx"] = bool(o["sfx"])
    return o


def compile_clip(ws: Workspace, c: dict, segs: list[dict], source_duration: float | None = None) -> dict:
    aspect = c.get("aspect") or "9x16"
    w, h = F.OUTPUT_SIZE[aspect]
    ov = overlay_of(c)
    cfg = R.caption_cfg(c)
    rules = F.rules_of(c)
    clips, acc = [], 0.0
    for i, (s, e) in enumerate(C.kept_ranges(c)):
        fr = [{k: sg.get(k) for k in ("t0", "t1", "layout", "target", "x", "scale", "y", "bg") if k in sg} | {"t0": max(sg["t0"], s), "t1": min(sg["t1"], e)}
              for sg in segs if sg["t1"] > s and sg["t0"] < e]
        clips.append({"id": f"{c['id']}{chr(97 + i)}", "src": "main", "in": round(s, 3), "out": round(e, 3),
                      "at": round(acc, 3), "framing": fr})
        acc += e - s
    tracks: list[dict] = [{"id": "v1", "kind": "video", "clips": clips},
                          {"id": "a1", "kind": "audio", "follows": "v1", "fade_ms": int(R.FADE * 1000)}]
    title = (c.get("title") or "").strip()
    if title and cfg.get("title", True):
        tracks.append({"id": "t1", "kind": "text", "clips": [{"at": 0, "dur": R.TITLE_SECONDS, "text": title,
                                                             "style": "title", "motion": ov["title"]}]})
    if ov["sfx"]:
        fx = [{"at": 0.12, "name": TITLE_SFX, "gain_db": SFX_GAIN_DB}] if title and cfg.get("title", True) else []
        fx += [{"at": round(max(cl["at"] - 0.2, 0), 3), "name": CUT_SFX, "gain_db": SFX_GAIN_DB} for cl in clips[1:]]
        if fx:
            tracks.append({"id": "fx", "kind": "sfx", "clips": fx})
    from . import visuals as VS
    from .brand import for_workspace
    kit = for_workspace(ws)
    overrides = C.load(ws).get("house_overrides") or {}
    gfx, mot = [], []
    for v in c.get("visuals") or []:
        vals, _src = VS.resolve(v, kit, overrides)
        at = R.output_time(c, v["t0"])
        dur = max(0.2, R.output_time(c, v["t1"]) - at)
        if v["kind"] == "punch":
            mot.append({"id": v["id"], "at": round(at, 3), "dur": round(dur, 3), **{k: vals[k] for k in ("zoom", "in", "out", "spring", "shake", "shake_speed", "anchor_y")}})
        else:
            gfx.append({"id": v["id"], "kind": v["kind"], "at": round(at, 3), "dur": round(dur, 3), "vals": vals})
    if ov["sfx"] and (gfx or mot):   # a pop under each phrase or card, a thump under a punch-in that shakes
        fx_track = next((t for t in tracks if t["kind"] == "sfx"), None)
        if not fx_track:
            fx_track = {"id": "fx", "kind": "sfx", "clips": []}
            tracks.append(fx_track)
        fx_track["clips"] += [{"at": g["at"], "name": "pop", "gain_db": SFX_GAIN_DB} for g in gfx]
        fx_track["clips"] += [{"at": m["at"], "name": "thump", "gain_db": SFX_GAIN_DB} for m in mot if m["shake"] > 0]
        fx_track["clips"].sort(key=lambda x: x["at"])
    if gfx:
        tracks.append({"id": "g1", "kind": "graphic", "clips": gfx})
    if mot:
        tracks.append({"id": "m1", "kind": "motion", "clips": mot})
    edl = {"version": 1, "clip": c["id"], "canvas": {"w": w, "h": h, "fps": R.OUT_FPS},
           "sources": {"main": {"path": "source/video.mp4", **({"duration": source_duration} if source_duration else {})}},
           "tracks": tracks,
           "captions": {"words_ref": "transcript/words.json", "edits_ref": "transcript/word_edits.json",
                        "enabled": cfg["enabled"], "style": cfg["style"], "words_per_cue": cfg["words_per_cue"]},
           "audio": {"loudnorm": dict(zip(("I", "TP", "LRA"), R.LOUDNORM))},
           "motion": "linear" if rules["motion"] == "linear" else f"spring:{rules['spring']}",
           "cover": R.cover_time(c)}
    edl["render"] = {"backend": route(edl)}
    return edl


def route(edl: dict) -> str:
    """ffmpeg alone unless a track needs drawing it cannot do: a spring title, or SFX."""
    for t in edl["tracks"]:
        if t["kind"] in ("sfx", "graphic", "motion") and t["clips"]:
            return "ffmpeg+overlay"
        if t["kind"] == "text" and any(cl.get("motion") == "spring" for cl in t["clips"]):
            return "ffmpeg+overlay"
    return "ffmpeg"


def validate(edl: dict) -> list[str]:
    errs: list[str] = []
    dur = (edl.get("sources", {}).get("main") or {}).get("duration")
    for t in edl.get("tracks", []):
        spans = []
        for cl in t.get("clips") or []:
            if t["kind"] == "video":
                if not 0 <= cl["in"] < cl["out"]:
                    errs.append(f"{t['id']}/{cl['id']}: in {cl['in']} must be before out {cl['out']}")
                if dur and cl["out"] > dur + 0.05:
                    errs.append(f"{t['id']}/{cl['id']}: out {cl['out']} is beyond the source ({dur})")
                for sg in cl.get("framing") or []:
                    if sg.get("layout") not in F.LAYOUTS:
                        errs.append(f"{t['id']}/{cl['id']}: unknown layout {sg.get('layout')!r}")
                spans.append((cl["at"], cl["at"] + cl["out"] - cl["in"]))
            elif "dur" in cl:
                spans.append((cl["at"], cl["at"] + cl["dur"]))
        spans.sort()
        for (a0, a1), (b0, _) in zip(spans, spans[1:]):
            if b0 < a1 - 1e-6:
                errs.append(f"{t['id']}: clips overlap at {b0}")
    return errs


def write(ws: Workspace, edl: dict) -> None:
    ws.write_json(ws.plan / f"edl_{edl['clip']}.json", edl)
