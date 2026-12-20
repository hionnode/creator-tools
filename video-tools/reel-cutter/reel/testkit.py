"""The editor test kit: prove the export in a real NLE on someone else's machine.

    reel.py shoot testkit [--out editor-test-kit]

Builds, in one folder an editor can open:
    media/                       the synthetic 5-device shoot (scripts/make_test_shoot.py) + one alpha title clip,
                                 one SFX WAV, one caption file
    selects.fcpxml / .xml        the talk with its two retakes and a long pause cut out, the iPhone angle above, markers
    synced.fcpxml / .xml         synced angles end to end, the lav as dialogue, camera sound muted
    string-out.fcpxml / .xml     the b-roll in shooting order, with a marker per clip
    effects.fcpxml / .xml        a punch-in as scale keyframes, an alpha graphic over the picture, an SFX, markers
    captions.srt                 for the effects timeline
    EDITOR-TEST-KIT.md           how to import, and a checklist with the exact frame every clip should sit on

Nothing is claimed about an NLE until a box on that checklist is ticked.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import shoot as SH
from . import timeline as T
from .workspace import REPO_ROOT, now_iso


def _tc(frames: int, fps: tuple[int, int]) -> str:
    r = round(fps[0] / fps[1])
    s, f = divmod(frames, r)
    return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}:{f:02d}"


def build(out: Path, say=print) -> dict:
    out = out.expanduser().resolve()
    if out.exists():
        if any(out.iterdir()) and not (out / "EDITOR-TEST-KIT.md").exists():
            raise RuntimeError(f"{out} has other files in it; pick an empty or new folder for --out")
        shutil.rmtree(out)
    media = out / "media"
    say("building the synthetic shoot")
    subprocess.run([sys.executable, str(REPO_ROOT / "scripts" / "make_test_shoot.py"), str(media)], check=True, capture_output=True)
    d, data = SH.add(media, name="editor test kit", say=lambda *a: None)
    from . import prep as P
    try:
        say("speech prep (faster-whisper)")
        P.speech_prep(d, data, language="en", say=lambda *a: None)
    except (RuntimeError, ValueError) as exc:
        say(f"no selects timeline in this kit: {exc}")
    tls = SH.timelines(data)
    # the effects timeline: a punch-in, an alpha graphic, an SFX, captions
    main = next(s for s in data["sources"] if s["role"] == "main")
    fx = T.Timeline("editor test kit — effects", fps=tuple(main["fps"]), width=main["width"], height=main["height"])
    fx.sources["cam"] = SH._source(main)
    items_v2, items_a2, notes = [], [], []
    from . import hyperframes as HF
    from . import sfx as SFX
    ok, why = HF.available()
    if ok:
        say("rendering an alpha title clip (HyperFrames)")
        proj = HF.title_composition(out / ".hf", "ALPHA TEST — title over picture", (main["width"], main["height"]),
                                    {"bg": "#0B0B0D", "color": "#FFFFFF", "font": "'Helvetica', sans-serif"}, 2.6)
        HF.render_overlay(proj, media / "title_alpha.mov")
        shutil.rmtree(out / ".hf", ignore_errors=True)
        fx.sources["title"] = T.Source(str(media / "title_alpha.mov"), 2.6, (30, 1), main["width"], main["height"], True, False, name="title_alpha.mov")
        items_v2.append(T.Item("title", 0.0, 2.6, 4.0, name="title_alpha"))
    else:
        notes.append(f"no alpha clip in this kit ({why})")
    pop = SFX.ensure("pop", media)
    fx.sources["pop"] = T.Source(str(pop), 0.1, tuple(main["fps"]), has_video=False, audio_channels=1, name="pop.wav")
    items_a2.append(T.Item("pop", 0.0, 0.1, 4.0, name="pop"))
    fx.tracks = [T.Track("V1 · camera", "video", [T.Item("cam", 10.0, 30.0, 0.0, scale_keys=[(8.0, 1.0), (8.5, 1.2), (11.0, 1.2), (11.5, 1.0)], name="C0001")]),
                 *([T.Track("V2 · graphic (alpha)", "video", items_v2)] if items_v2 else []),
                 T.Track("A2 · SFX", "audio", items_a2)]
    fx.markers = [T.Marker(4.0, "graphic + SFX start here", color="yellow"), T.Marker(8.0, "punch-in 100% → 120%", color="green"),
                  T.Marker(1.0, "Chapter test", kind="chapter")]
    (out / "captions.srt").write_text(T.to_srt([(1.0, 3.0, "Caption one — should appear at 00:00:01:00"),
                                                (5.0, 7.5, "Caption two — at 00:00:05:00")]))
    tls.append(fx)
    names = [SH.stem_of(t) for t in tls[:-1]] + ["effects"]
    if data.get("speech"):
        (out / "selects-captions.srt").write_text(T.to_srt(P.captions(data, SH.snapped_ranges(data))))
    results = []
    for name, tl in zip(names, tls):
        (out / f"{name}.fcpxml").write_text(T.to_fcpxml(tl))
        (out / f"{name}.xml").write_text(T.to_xmeml(tl))
        (out / f".{name}.expected.json").write_text(json.dumps(T.summary(tl)))
        v = SH.verify_files(out / f".{name}.expected.json", [out / f"{name}.fcpxml", out / f"{name}.xml"])
        results.append({"timeline": name, "verified": v.get("ok")})
    (out / "EDITOR-TEST-KIT.md").write_text(checklist(tls, names, data, notes))
    shutil.rmtree(d, ignore_errors=True)   # the kit folder is the record; the scratch shoot is not kept
    return {"event": "testkit", "folder": str(out), "timelines": results, "notes": notes}


def checklist(tls: list[T.Timeline], names: list[str], data: dict, notes: list[str]) -> str:
    rows = []
    for name, tl in zip(names, tls):
        for tr in tl.tracks:
            for it in sorted(tr.items, key=lambda x: x.at):
                src = tl.sources[it.src]
                rows.append(f"| `{name}` | {tr.name} | {Path(src.path).name} | {_tc(tl.frames(it.at), tl.fps)} | "
                            f"{_tc(tl.frames(it.at) + tl.frames(it.t_out - it.t_in), tl.fps)} | {_tc(tl.frames(it.t_in), tl.fps)} |")
    return f"""# Editor test kit — does the desk's export open correctly in your NLE?

Made {now_iso()[:10]}. It takes about 10 minutes. Please run it in **DaVinci Resolve** and/or **Premiere Pro** and send
back the ticked list plus a screenshot of anything that is off. Nothing about your footage is involved: `media/` holds
synthetic test clips from five kinds of device (a camera, an iPhone, a lav recorder, a GoPro split into two chapters,
a DJI drone, a 360 camera).

## Import
- **Resolve:** File → Import → Timeline → pick each `.fcpxml` in turn ({', '.join(f'`{n}`' for n in names)}).
  Let it import the clips. If media is offline: select all → Relink → point at `media/`.
  Captions: File → Import → Subtitle → `captions.srt` onto `effects`, and `selects-captions.srt` onto `selects`.
- **Premiere:** File → Import → each `.xml` ({', '.join(f'`{n}`' for n in names)}). Offline media → Link Media → `media/`.
  Captions: import `captions.srt` onto the `effects` sequence, and `selects-captions.srt` onto `selects`.

## Checklist (tick each, per NLE)
| # | check | Resolve | Premiere |
|---|---|---|---|
| 1 | All {len(tls)} timelines import without an error dialog | ☐ | ☐ |
| 2 | Every clip relinks to `media/` (no red/offline clips). *Expected exception:* the 360 clip `VID_…insv` may stay offline in Resolve — Resolve needs a flat export from Insta360 Studio; Premiere reads it only with the Insta360 Reframe plugin | ☐ | ☐ |
| 3 | Frame rate {tls[0].fps[0]}/{tls[0].fps[1]} and size {tls[0].width}×{tls[0].height} on `{names[0]}` | ☐ | ☐ |
| 4 | Every clip starts and ends on the timecode in the table below (±0 frames) | ☐ | ☐ |
| 5 | `synced`: zoom into the waveforms around 00:00:30:00 — the lav and the two camera tracks line up (same shapes, same place) | ☐ | ☐ |
| 6 | `synced`: camera audio tracks are muted/at −∞; only the lav plays | ☐ | ☐ |
| 7 | Markers: {", ".join(f"`{n}` {len(t.markers)}" for n, t in zip(names, tls))} — with their names and notes | ☐ | ☐ |
| 8 | `effects`: the picture scales 100% → 120% between 00:00:08:00 and 00:00:08:12, and back at 00:00:11:00–11:12 | ☐ | ☐ |
| 9 | `effects`: the title at 00:00:04:00 shows the picture *through* its background (transparency works) | ☐ | ☐ |
| 10 | `effects`: a short pop at 00:00:04:00; captions at 00:00:01:00 and 00:00:05:00 | ☐ | ☐ |
{('| 11 | `selects`: play it — the half sentence ending "no wait" and the first "The backups had never run." are gone, the cuts are clean (no click, no doubled word), V2 moves in step with V1, and `selects-captions.srt` lines up with the words | ☐ | ☐ |' + chr(10)) if 'selects' in names else ''}
{('Notes: ' + '; '.join(notes)) if notes else ''}

## Where every clip should sit
| timeline | track | clip | starts | ends | source in |
|---|---|---|---|---|---|
{chr(10).join(rows)}
"""
