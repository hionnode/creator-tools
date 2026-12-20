"""Text shots: which shots of a clip are documents, and where their text sits.

One frame from the middle of each shot of every planned clip goes through tesseract (an optional binary, like uv).
A shot with at least MIN_WORDS confidently read words is a text shot. Its `text.box` is the union of the text
blocks, as fractions of the frame. The same pass finds the picture inside black bars (a photo or a page placed small on
black), `content`, which is where a Fit auto-zooms to. Both are written onto the shot in the framing plan:

    plan/framing_plan.json  candidates.<id>.shots[i].text = {"words": 42, "box": [x0, y0, x1, y1]}
                            candidates.<id>.shots[i].content = [x0, y0, x1, y1]   (only when bars surround it)
                            candidates.<id>.text_read = VERSION   (read, even when no shot is text)

`framing.auto_segments` reads it: under the rule `text_shots` a text shot becomes Fit + zoom on the box (`zoom`),
a plain Fit (`fit`), or nothing changes (`off`). Every read is cached in analysis/text_shots.json by shot time, so a
re-plan or a second run costs only the shots it has not seen.

tesseract reads Latin script with the `eng` data. Devanagari needs `hin` (brew install tesseract-lang); without it a
Hindi document reads as a few low-confidence words and is not marked.
"""

from __future__ import annotations

import csv
import io
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from .framing import load_plan
from .workspace import Workspace, run, which

MIN_WORDS = 8          # confidently read words in the middle band that make a shot a document
MIN_CONF = 60          # tesseract word confidence, 0–100
BLOCK_MIN = 3          # a text block counts toward the box when it has this many good words in the middle band
EDGE = 0.18            # the top and bottom bands: logos, lower thirds, photo captions, social handles
LIT = 8                # luma above the black of letterbox / pillarbox bars (0–255): bars measure ≤ 4, a dark set 8–19
BAR_SHARE = 0.02       # a line is a black bar while less than this share of it is lit
CONTENT_MAX = 0.85     # a content box covering more of the frame than this is the whole frame: not stored
VERSION = 3


def languages() -> list[str]:
    """The tesseract languages to read with: eng, plus hin when it is installed."""
    if not which("tesseract"):
        return []
    out = run(["tesseract", "--list-langs"], check=False).stdout.split()
    return [x for x in ("eng", "hin") if x in out]


def frame_png(video: Path, t: float, dest: Path) -> bool:
    proc = run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                "-vf", "format=gray", str(dest)], check=False)
    return proc.returncode == 0 and dest.exists()


def ocr_words(png: Path, langs: list[str]) -> list[dict]:
    """tesseract's word rows (level 5): text, conf, block and box in pixels."""
    proc = run(["tesseract", str(png), "stdout", "-l", "+".join(langs or ["eng"]), "--psm", "3", "tsv"],
               check=False, timeout=120)
    rows = []
    for r in csv.DictReader(io.StringIO(proc.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r.get("level") != "5":
            continue
        try:
            rows.append({"text": r["text"] or "", "conf": float(r["conf"]), "block": int(r["block_num"]),
                         "x": int(r["left"]), "y": int(r["top"]), "w": int(r["width"]), "h": int(r["height"])})
        except (KeyError, TypeError, ValueError):
            continue
    return rows


def read_shot(words: list[dict], width: int, height: int) -> dict:
    """Classify one frame from its OCR words. Pure: the guardrails feed it synthetic rows.

    Only words centred in the middle band count: the channel's furniture (logo, lower third, a caption under a photo,
    the social-handles bar) lives in the top and bottom EDGE of the frame, a document's body does not. The box is
    every word of each block that has BLOCK_MIN counted words, so a full-page scan keeps its first and last lines."""
    good = [w for w in words if w["conf"] >= MIN_CONF and len(re.sub(r"\W", "", w["text"])) >= 2]
    mid = [w for w in good if EDGE <= (w["y"] + w["h"] / 2) / height <= 1 - EDGE]
    out: dict = {"words": len(mid)}
    if len(mid) < MIN_WORDS:
        return out
    counted: dict[int, int] = {}
    for w in mid:
        counted[w["block"]] = counted.get(w["block"], 0) + 1
    kept = [w for w in good if counted.get(w["block"], 0) >= BLOCK_MIN] or mid
    x0 = min(w["x"] for w in kept) / width
    y0 = min(w["y"] for w in kept) / height
    x1 = max(w["x"] + w["w"] for w in kept) / width
    y1 = max(w["y"] + w["h"] for w in kept) / height
    out["box"] = [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]
    return out


def content_box(gray: bytes, width: int, height: int) -> list[float] | None:
    """The picture inside black bars — a photo or a page placed small on black — as fractions x0 y0 x1 y1, from a
    small grey frame. Like ffmpeg's cropdetect: near-black lines are trimmed in from each edge, a line counting as
    black while under BAR_SHARE of it is brighter than LIT. The top corners, where a logo sits, are masked; anything else
    set apart from the picture by black (the handles bar, a stray icon) is dropped by keeping the biggest lit run on
    each axis. A dark set is not a bar — its lines stay lit enough — so it gives
    None, as does a picture filling more than CONTENT_MAX of the frame. Pure: the guardrails feed it synthetic frames."""
    if len(gray) < width * height:
        return None
    cx, top = int(width * 0.22), int(height * 0.16)
    def lit(x: int, y: int) -> bool:
        if y < top and (x < cx or x >= width - cx):
            return False
        return gray[y * width + x] > LIT
    ys = biggest_run([sum(lit(x, y) for x in range(width)) / width for y in range(height)])
    if not ys:
        return None
    xs = biggest_run([sum(lit(x, y) for y in range(*ys)) / (ys[1] - ys[0]) for x in range(width)])
    if not xs:
        return None
    box = [xs[0] / width, ys[0] / height, xs[1] / width, ys[1] / height]
    if (box[2] - box[0]) * (box[3] - box[1]) > CONTENT_MAX:
        return None
    return [round(v, 4) for v in box]


def biggest_run(share: list[float], gap: int = 4) -> tuple[int, int] | None:
    """The [start, end) run of lit lines (share ≥ BAR_SHARE, black gaps up to `gap` bridged) holding the most light:
    the picture, not a stray icon or watermark set apart from it by black."""
    runs: list[list] = []
    for i, v in enumerate(share):
        if v < BAR_SHARE:
            continue
        if runs and i - runs[-1][1] <= gap:
            runs[-1][1] = i + 1
            runs[-1][2] += v
        else:
            runs.append([i, i + 1, v])
    best = max(runs, key=lambda r: r[2], default=None)
    return (best[0], best[1]) if best else None


def frame_gray(video: Path, t: float, width: int = 320, height: int = 180) -> bytes:
    proc = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                           "-vf", f"scale={width}:{height},format=gray", "-f", "rawvideo", "-"], capture_output=True)
    return proc.stdout if proc.returncode == 0 else b""


def shot_key(sh: dict) -> str:
    return f"{float(sh['t0']):.3f}-{float(sh['t1']):.3f}"


def read_frame(video: Path, t: float, langs: list[str], size: tuple[int, int]) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "f.png"
        if not frame_png(video, t, png):
            return {"words": 0, "error": "frame"}
        res = read_shot(ocr_words(png, langs), *size)
    content = content_box(frame_gray(video, t), 320, 180)
    if content:
        res["content"] = content
    return res


def detect(ws: Workspace, ids: list[str] | None = None, force: bool = False,
           progress: Callable[[str, str], None] | None = None) -> dict:
    """Mark the text shots of every planned clip (or `ids`). Returns a summary; writes the plan and the cache."""
    say = progress or (lambda step, msg: print(f"[{step}] {msg}", flush=True))
    langs = languages()
    if not langs:
        say("text", "tesseract not found — text shots skipped (brew install tesseract)")
        return {"ran": False, "reason": "no tesseract"}
    plan = load_plan(ws)
    src = plan.get("source") or {}
    size = (int(src.get("w") or 1920), int(src.get("h") or 1080))
    video = ws.video if ws.video.exists() else ws.proxy
    cache_path = ws.analysis / "text_shots.json"
    cache = ws.read_json(cache_path, {})
    if cache.get("version") != VERSION or cache.get("langs") != langs or force:
        cache = {"version": VERSION, "langs": langs, "min_words": MIN_WORDS, "shots": {}}
    seen: dict[str, dict] = cache["shots"]
    entries = {k: e for k, e in (plan.get("candidates") or {}).items() if ids is None or k in ids}
    todo = {shot_key(sh): (float(sh["t0"]) + float(sh["t1"])) / 2
            for e in entries.values() for sh in e.get("shots") or [] if shot_key(sh) not in seen}
    if todo:
        say("text", f"reading {len(todo)} shot(s) with tesseract ({'+'.join(langs)})")
        with ThreadPoolExecutor(max_workers=4) as pool:
            for key, res in zip(todo, pool.map(lambda t: read_frame(video, t, langs, size), todo.values())):
                seen[key] = res
        ws.write_json(cache_path, cache)
    marked = total = 0
    for e in entries.values():
        e["text_read"] = VERSION
        for sh in e.get("shots") or []:
            total += 1
            res = seen.get(shot_key(sh)) or {}
            if res.get("box"):
                sh["text"] = {"words": res["words"], "box": res["box"]}
                marked += 1
            else:
                sh.pop("text", None)
            if res.get("content"):
                sh["content"] = res["content"]   # the picture inside black bars: where a Fit auto-zooms to
            else:
                sh.pop("content", None)
    ws.write_json(ws.framing_plan, plan)
    say("text", f"{marked} of {total} shot(s) are text")
    return {"ran": True, "langs": langs, "shots": total, "text": marked, "read": len(todo)}
