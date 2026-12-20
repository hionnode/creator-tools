"""Scene timings for an explainer video, from the measured voice-over.

    python3 $ENGINE/timeline.py <project>

Reads <project>/scenes.json (the scene order) and <project>/vo/timings.json (written by vo.py), and writes
<project>/timeline.json plus <project>/timeline.js (the same data as `window.TIMELINE = …`, so compositions can
load it with a plain <script src>, no fetch at render time).

scenes.json is a list; each item is either a voiced scene or a fixed one:

    {"id": "s01", "vo": "s01", "lead": 0.4, "tail": 0.9, "hold": 0}   # duration = lead + audio + hold + tail
    {"id": "card-act2", "fixed": 2.0}                                # no voice

`lead` is the silence before the voice starts, `hold` a still beat inside the scene (gates), `tail` the breath
(0.3 s) plus the outgoing transition. Scene durations follow the audio; trim motion, never words.

If <project>/STORYBOARD.md exists, each frame's `- duration:` line (matched by `src: compositions/<id>.html`) and
the frontmatter `duration:` are rewritten with the measured values.
"""
import json, math, re, sys
from pathlib import Path

FPS = 30  # the render's frame rate (HyperFrames default; checked on final.mp4). Scene starts sit on this grid.
SCHEMA_VERSION = 1


def to_frames(seconds: float, fps: int = FPS) -> int:
    """Whole frames that cover `seconds`, rounded UP so a voice line is never cut (1e-9 absorbs float noise)."""
    return math.ceil(seconds * fps - 1e-9)


def sync_storyboard(path: Path, data: dict) -> None:
    by_id = {r["id"]: r for r in data["scenes"]}
    out = []
    for block in re.split(r"(?=^## Frame )", path.read_text(), flags=re.M):
        m = re.search(r"src: compositions/([\w-]+)\.html", block)
        if m and m[1] in by_id:
            r = by_id[m[1]]
            block = re.sub(r"^- duration: .*$", f"- duration: {r['duration']:.2f}s (starts {int(r['start'] // 60)}:"
                           f"{r['start'] % 60:05.2f})", block, count=1, flags=re.M)
        out.append(block)
    t = round(data["total"])
    path.write_text(re.sub(r"^duration: .*$", f"duration: {t // 60}:{t % 60:02d}", "".join(out),
                           count=1, flags=re.M))
def main(project: str) -> None:
    p = Path(project)
    scenes = json.loads((p / "scenes.json").read_text())
    voiced = any("fixed" not in s for s in scenes)  # a video of fixed scenes only needs no voice-over
    vo = {l["id"]: l for l in json.loads((p / "vo" / "timings.json").read_text())["lines"]} if voiced else {}
    f0, out = 0, []  # integer frames: starts are exact multiples of 1/FPS, never compared as decimals
    for s in scenes:
        if "fixed" in s:
            d, row = s["fixed"], {}
        else:
            line = vo[s["vo"]]
            lead, hold, tail = s.get("lead", 0.4), s.get("hold", 0.0), s.get("tail", 0.9)
            d = lead + line["audio"] + hold + tail
            row = {"vo": f"vo/{s['vo']}.wav", "vo_start": round(f0 / FPS + lead, 3), "vo_local": lead,
                   "vo_duration": line["audio"], "text": line["text"]}
        n = to_frames(d)
        out.append({"id": s["id"], "start": round(f0 / FPS, 6), "duration": round(n / FPS, 6),
                    "start_frame": f0, "frames": n, **row})
        f0 += n
    t = f0 / FPS
    data = {"schema_version": SCHEMA_VERSION, "fps": FPS, "total": round(t, 6), "frames": f0, "scenes": out}
    # unchanged output is not rewritten (the bytes are already deterministic)
    for f, text in ((p / "timeline.json", json.dumps(data, indent=2)), (p / "timeline.js", "window.TIMELINE = " + json.dumps(data) + ";\n")):
        if not f.exists() or f.read_text() != text:
            f.write_text(text)
    if (p / "STORYBOARD.md").exists():
        sync_storyboard(p / "STORYBOARD.md", data)
    for r in out:
        print(f"{r['id']:12} {r['start']:7.2f}  {r['duration']:6.2f}s")
    print(f"total {int(t // 60)}:{t % 60:05.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
