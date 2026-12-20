#!/usr/bin/env python3
"""Learn to film in the places you already have. Needs ffmpeg; everything stays in ./data.

  ./shoot spot "<name>" [--light L] [--noise N] [--behind B] [--when W]    save a place you film (or update it)
  ./shoot spots
  ./shoot drill SPOT                       five short clips to record there, with the angle and the term for each
  ./shoot check FILE... [--spot SPOT]      measure clips or photos and make a contact sheet to look at
  ./shoot note REVIEW --keep "…" --fix "…" --topic ID      save one thing that worked and one to change
  ./shoot log                              past reviews, and the fix that keeps coming back
  ./shoot learn [TOPIC]                    what a term means, how to check it, and a video on it

The numbers describe a file. They don't judge it: somebody still has to look and listen.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("SHOOT_DATA") or ROOT / "data")
PHOTO = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".avif"}
FRAMES = 6


class Bad(ValueError):
    """Something the person can fix. Shown as one line, without a traceback."""


def _json(f: Path, default=None):
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default


def _save(name: str, obj) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DATA / name)


def topics() -> dict:
    return _json(ROOT / "topics.json")["topics"]


def spot_named(name: str) -> dict:
    for s in _json(DATA / "spots.json", []):
        if s["name"].lower() == name.lower():
            return s
    raise Bad(f"no place called {name!r}; see ./shoot spots")


# ------------------------------------------------------------ measuring

def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    if not shutil.which(cmd[0]):
        raise Bad(f"{cmd[0]} is missing. Install ffmpeg: https://ffmpeg.org/download.html")
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace")


def probe(f: Path) -> dict:
    r = _run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(f)])
    try:
        d = json.loads(r.stdout)
        v = next(s for s in d["streams"] if s["codec_type"] == "video")
    except (json.JSONDecodeError, KeyError, StopIteration):
        raise Bad(f"{f.name} has no picture ffmpeg can read") from None
    w, h = v["width"], v["height"]
    turn = next((int(x["rotation"]) for x in v.get("side_data_list", []) if "rotation" in x), 0)
    if turn % 180:
        w, h = h, w                                  # phones store upright video sideways, with a note to turn it
    a, b = (v.get("avg_frame_rate") or "0/1").split("/")
    out = {"width": w, "height": h, "shape": "upright" if h > w else "wide" if w > h else "square"}
    if v.get("color_transfer") in ("arib-std-b67", "smpte2084"):
        out["hdr"] = True
    if f.suffix.lower() not in PHOTO:
        out["seconds"] = round(float(d["format"].get("duration") or 0), 1)
        out["fps"] = round(float(a) / float(b), 2) if float(b) else None
        out["sound"] = any(s["codec_type"] == "audio" for s in d["streams"])
    return out


def light(f: Path) -> dict:
    """Brightness on a 0-100 scale: the average, and how dark and bright the extremes go."""
    r = _run(["ffmpeg", "-v", "error", "-i", str(f), "-vf", "fps=2,scale=320:-2:out_range=tv,format=yuv420p,signalstats,metadata=print:file=-",
              "-frames:v", "120", "-an", "-f", "null", "-"])
    got = {k: [float(x) for x in re.findall(rf"signalstats\.{k}=([\d.]+)", r.stdout)] for k in ("YAVG", "YLOW", "YHIGH")}
    if not got["YAVG"]:
        return {}
    # tv-range luma: 16 is black, 235 is white
    pct = {k: [min(100.0, max(0.0, (x - 16) / 219 * 100)) for x in v] for k, v in got.items()}
    avg = pct["YAVG"]
    return {"average": round(sum(avg) / len(avg)), "darkest_tenth": round(sum(pct["YLOW"]) / len(avg)),
            "brightest_tenth": round(sum(pct["YHIGH"]) / len(avg)), "swing": round(max(avg) - min(avg))}


def sound(f: Path) -> dict:
    """Overall loudness, the highest peak, and the gap between the loud parts and the quiet ones."""
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(f), "-vn", "-af",
              "ebur128=peak=true,asetnsamples=n=4800,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
              "-f", "null", "-"])
    tail = r.stderr[r.stderr.rfind("Summary:"):]
    lufs, peak = re.search(r"I:\s+(-?[\d.]+) LUFS", tail), re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    levels = sorted(float(x) for x in re.findall(r"RMS_level=(-?\d[\d.]*)", r.stdout))
    out = {}
    if lufs and float(lufs[1]) > -70:
        out["loudness_lufs"] = float(lufs[1])
    if peak:
        out["peak_db"] = float(peak[1])
    if len(levels) >= 20:
        out["loud_to_quiet_gap_db"] = round(levels[int(len(levels) * .9)] - levels[int(len(levels) * .1)])
    return out


def flags(m: dict) -> list[dict]:
    """Things worth a look, each tied to a topic. Limits are rules of thumb: see the README."""
    out = []

    def add(topic: str, say: str) -> None:
        out.append({"topic": topic, "say": say})

    if m["shape"] != "upright":
        add("phone-settings", f"This is {m['shape']}. Reels fill the screen when you hold the phone upright.")
    if min(m["width"], m["height"]) < 1080:
        add("phone-settings", f"This is {m['width']}x{m['height']}. Set the camera to at least 1080p.")
    li = m.get("light") or {}
    if li and li["average"] < 25:
        add("window-light", "The picture is dark overall. Is that on purpose? If not, face a window or move closer to the light.")
    if li and li["darkest_tenth"] < 5 and li["brightest_tenth"] > 90:
        add("backlight", "Very dark and very bright areas together. Check for a window or lamp behind you.")
    if li and li["swing"] > 15 and m.get("seconds"):
        add("exposure-lock", "The brightness changes during the clip. If you didn't mean it to, lock the exposure.")
    so = m.get("audio") or {}
    if m.get("sound") is False:
        add("clean-audio", "There is no sound track. Fine for cutaways, not for speech.")
    if so.get("peak_db", -99) > -1:
        add("audio-levels", "The loudest sound is within 1 dB of the limit and may crackle. Move back from the mic or speak softer.")
    if so.get("loudness_lufs", 0) < -30:
        add("clean-audio", "The sound is very quiet. Bring the mic or phone closer to your mouth.")
    if so.get("loud_to_quiet_gap_db", 99) < 12:
        add("clean-audio", "Little gap between the loud and quiet parts. That can be background noise, or no pauses. Record two quiet seconds and listen with headphones.")
    return out


def sheet(f: Path, out: Path, seconds: float | None) -> None:
    """Six frames side by side, spread over the clip, so one look covers it."""
    vf = "scale=300:-2"
    if seconds:
        vf = f"fps={FRAMES / max(seconds, .1):.6f},{vf},tile={FRAMES}x1"
    r = _run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-vf", vf, "-frames:v", "1", str(out)])
    if not out.exists():
        raise Bad(f"couldn't read frames from {f.name}: {r.stderr.strip()[-200:]}")


def measure(f: Path) -> dict:
    if not f.is_file():
        raise Bad(f"no file at {f}")
    m = {"file": f.name, **probe(f)}
    m["light"] = {} if m.get("hdr") else light(f)      # HDR brightness is on another scale, so the numbers would mislead
    if m.get("sound"):
        m["audio"] = sound(f)
    m["look_at"] = flags(m)
    return m


# ------------------------------------------------------------ commands

def run(argv: list[str], today: date | None = None) -> int:
    ap = argparse.ArgumentParser(prog="./shoot", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = ap.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("spot"); c.add_argument("name")
    for k in ("light", "noise", "behind", "when"):
        c.add_argument(f"--{k}")
    s.add_parser("spots")
    s.add_parser("drill").add_argument("spot")
    c = s.add_parser("check"); c.add_argument("files", nargs="+"); c.add_argument("--spot")
    c = s.add_parser("note"); c.add_argument("review", type=int)
    for k in ("keep", "fix", "topic"):
        c.add_argument(f"--{k}", required=True)
    s.add_parser("log")
    s.add_parser("learn").add_argument("topic", nargs="?")
    a = ap.parse_args(argv)
    reviews = _json(DATA / "reviews.json", [])

    if a.cmd == "spot":
        spots, name = _json(DATA / "spots.json", []), a.name.strip()
        if not name:
            raise Bad("give the place a name, like \"desk\"")
        got = next((x for x in spots if x["name"].lower() == name.lower()), None)
        if not got:
            got = {"name": name}
            spots.append(got)
        got.update({k: getattr(a, k) for k in ("light", "noise", "behind", "when") if getattr(a, k) is not None})
        _save("spots.json", spots)
        missing = [k for k in ("light", "noise", "behind", "when") if not got.get(k)]
        print(f"Saved {name}." + (f" Still to find out: {', '.join(missing)}." if missing else ""))
    elif a.cmd == "spots":
        for x in _json(DATA / "spots.json", []):
            n = sum(r.get("spot") == x["name"] for r in reviews)
            print(f"{x['name']}: light {x.get('light') or '?'}; noise {x.get('noise') or '?'}; behind you {x.get('behind') or '?'}; "
                  f"best time {x.get('when') or '?'}; {n} reviewed")
        if not _json(DATA / "spots.json", []):
            print("No places yet. Start with the one you can use tomorrow.")
    elif a.cmd == "drill":
        x = spot_named(a.spot)
        print(f"At the {x['name']}" + (f", {x['when']}" if x.get("when") else "") + ". Same action, five clips, ten seconds each:")
        for i, d in enumerate(_json(ROOT / "drill.json"), 1):
            print(f"{i}. {d['name']}: {d['how']} Why: {d['why']} [{d['topic']}]")
    elif a.cmd == "check":
        spot = spot_named(a.spot)["name"] if a.spot else None
        ms = [(Path(f).expanduser(), measure(Path(f).expanduser())) for f in a.files]
        for f, m in ms:
            rid = max([r["id"] for r in reviews], default=0) + 1
            (DATA / "sheets").mkdir(parents=True, exist_ok=True)
            out = DATA / "sheets" / f"{rid}.jpg"
            sheet(f, out, m.get("seconds"))
            reviews.append({"id": rid, "day": (today or date.today()).isoformat(), "spot": spot, **m})
            _save("reviews.json", reviews)
            print(json.dumps({"review": rid, "look": str(out), **m}, ensure_ascii=False, indent=1))
    elif a.cmd == "note":
        r = next((r for r in reviews if r["id"] == a.review), None)
        if not r:
            raise Bad(f"no review {a.review}; see ./shoot log")
        if a.topic not in topics():
            raise Bad(f"no topic {a.topic!r}; see ./shoot learn")
        if not a.keep.strip() or not a.fix.strip():
            raise Bad("say one thing that worked and one to change")
        r["note"] = {"keep": a.keep.strip(), "fix": a.fix.strip(), "topic": a.topic}
        _save("reviews.json", reviews)
        print("Saved.")
    elif a.cmd == "log":
        for r in reviews[-15:]:
            n = r.get("note")
            print(f"{r['id']:>3}  {r['day']}  {r.get('spot') or '-':<12} {r['file']}" + (f"\n     kept: {n['keep']}\n     next: {n['fix']} [{n['topic']}]" if n else "  (not reviewed)"))
        top = Counter(r["note"]["topic"] for r in reviews if r.get("note")).most_common(1)
        if top and top[0][1] > 1:
            print(f"Comes up most: {top[0][0]} ({top[0][1]} times). See ./shoot learn {top[0][0]}")
        if not reviews:
            print("No clips checked yet.")
    elif a.cmd == "learn":
        T = topics()
        if not a.topic:
            for stage in ("filming", "writing", "editing"):
                print(f"{stage.title()}: " + ", ".join(k for k, t in T.items() if t["stage"] == stage))
            return 0
        if a.topic not in T:
            raise Bad(f"no topic {a.topic!r}; run ./shoot learn for the list")
        t = T[a.topic]
        print(f"{t['means']}\nCheck: {t['look_for']}\nTry: {t['fix']}")
        for v in t["videos"]:
            at = f"&t={v['start']}s" if v.get("start") else ""
            print(f"Watch: {v['title']}, {v['channel']} (about {v['minutes']} min, {v['language']}) https://www.youtube.com/watch?v={v['id']}{at}")
    return 0


def main() -> int:
    try:
        return run(sys.argv[1:])
    except Bad as e:
        print(f"shoot: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
