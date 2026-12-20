#!/usr/bin/env python3
"""Edit one reel from takes you filmed yourself. Needs ffmpeg and uv. Your files are read, never changed.

  ./cut new NAME FILE... [--script FILE] [--cutaway FILE...] [--music FILE] [--language en]
  ./cut pack NAME                    every line with an id, repeated lines together, and a picture of each shot
  ./cut plan NAME --file plan.json   check an edit and print it as a list to read
  ./cut render NAME --draft          a small, quick version to watch
  ./cut approve NAME                 after the person has said yes to this exact edit
  ./cut render NAME                  the finished reel (needs the approval)
  ./cut listen NAME                  transcribe the finished reel and look for words lost at the cuts
  ./cut export NAME                  a timeline for DaVinci Resolve and Premiere Pro, with a caption file

This uses the reel cutter's own parts, so keep the two folders next to each other.
"""
from __future__ import annotations

import argparse
import array
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "reel-cutter"))
try:
    from reel import prep, timeline as T
    from reel.render import TONEMAP, ass_filter, measure_loudness, normalise
    from reel.workspace import SCRIPTS_DIR, ffmpeg_help, run, use_full_ffmpeg, which
except ImportError:
    sys.exit("The reel-cutter folder has to be next to this one, and Python has to be 3.11 or later.")

DATA = Path(os.environ.get("CUT_DATA") or ROOT / "data")
PHOTO = {".jpg", ".jpeg", ".png", ".webp"}
RATE = 48000
LONG_PAUSE, KEPT_PAUSE = 0.9, 0.45     # only pauses longer than the first are shortened, and only down to the second
SAME_LINE = 0.6                        # how alike two sentences are before they count as takes of one line
VOICE_LUFS, MUSIC_UNDER = -14.0, -18.0
CLEAN_LAG = 0.025                      # ffmpeg's noise cleanup delays sound by this much; measured, and taken back out
PLAN_KEYS = {"lines", "cutaways", "captions", "fix", "music", "clean_sound", "match_light", "crop"}
LINE_KEYS = {"from", "to", "first_word", "last_word", "why"}
AWAY_KEYS = {"src", "in", "over", "delay", "seconds", "why", "sound", "fit", "crop"}


class Bad(ValueError):
    """Something the person or the plan can fix. Shown without a traceback."""


def ff(*args) -> str:
    p = run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=False)
    if p.returncode:
        raise Bad("ffmpeg failed: " + p.stderr[-600:])
    return p.stdout


def folder(name: str) -> Path:
    if not re.fullmatch(r"[\w-]{1,60}", name):
        raise Bad("use letters, numbers and - in the name")
    return DATA / name


def load(name: str) -> dict:
    f = folder(name) / "project.json"
    if not f.exists():
        raise Bad(f"no reel called {name!r}; start with ./cut new {name} FILE...")
    return json.loads(f.read_text(encoding="utf-8"))


def write(f: Path, obj) -> None:
    f.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- reading the footage

def probe(f: Path) -> dict:
    p = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", f], check=False)
    try:
        d = json.loads(p.stdout)
    except json.JSONDecodeError:
        d = {}
    v = next((s for s in d.get("streams", []) if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in d.get("streams", []) if s["codec_type"] == "audio"), None)
    if not v and not a:
        raise Bad(f"{f.name}: ffmpeg can't read this file")
    out = {"path": str(f), "name": f.name, "audio": bool(a), "video": bool(v), "photo": f.suffix.lower() in PHOTO,
           "seconds": round(float(d.get("format", {}).get("duration") or 0), 3)}
    if a:
        out["channels"] = int(a.get("channels") or 1)
    if v:
        w, h = v["width"], v["height"]
        turn = next((int(x["rotation"]) for x in v.get("side_data_list", []) if "rotation" in x), 0)
        if turn % 180:
            w, h = h, w
        n, m = (float(x) for x in (v.get("avg_frame_rate") or "0/1").split("/"))
        out.update(width=w, height=h, fps=round(n / m, 3) if m and n else 30.0,
                   hdr=v.get("color_transfer") in ("smpte2084", "arib-std-b67"))
    return out


def out_fps(takes: list[dict]) -> tuple[int, int]:
    """The speaking footage decides: 24 and 25 stay, and 50 halves. Anything else is 30."""
    f = takes[0]["fps"]
    if abs(f - 23.976) < .02 or abs(f - 24) < .02:
        return T.fps_of(f)
    if abs(f - 25) < .05 or abs(f - 50) < .05:
        return (25, 1)
    return (30000, 1001) if abs(f - 29.97) < .01 or abs(f - 59.94) < .01 else (30, 1)


def transcribe(audio: Path, out: Path, language: str | None) -> list[dict]:
    """Words with times, from Whisper on this computer. CUT_WORDS names a folder of ready-made files, for tests."""
    ready = os.environ.get("CUT_WORDS")
    if ready:
        f = Path(ready) / out.name
        return json.loads(f.read_text())["words"] if f.exists() else []
    if not which("uv"):
        raise Bad("uv is missing. It runs the transcription: https://docs.astral.sh/uv/")
    cmd = ["uv", "run", "--quiet", SCRIPTS_DIR / "transcribe_local.py", "--audio", audio, "--out", out]
    p = run(cmd + (["--language", language] if language else []), check=False)
    if p.returncode:
        raise Bad("transcription failed: " + p.stderr[-400:])
    return json.loads(out.read_text())["words"]


def find_shots(f: Path, out: Path, seconds: float) -> list[dict]:
    """PySceneDetect's shots. If it can't run, or takes over five minutes, ffmpeg's simpler scene check does it."""
    if which("uv") and not os.environ.get("CUT_WORDS"):
        print("  finding the shots (the first time downloads PySceneDetect)", file=sys.stderr)
        try:
            p = run(["uv", "run", "--quiet", SCRIPTS_DIR / "detect_scenes.py", "--video", f, "--out", out], check=False, timeout=300)
            if p.returncode == 0:
                return json.loads(out.read_text())["shots"]
        except subprocess.TimeoutExpired:
            pass
        print("  PySceneDetect didn't work, so ffmpeg found the shots. Check them.", file=sys.stderr)
    txt = ff("-i", f, "-vf", "scale=320:-2,select='gt(scene,0.25)',metadata=print:file=-", "-an", "-f", "null", "-")
    edges = [0.0]
    for t in re.findall(r"pts_time:([\d.]+)", txt):
        if float(t) - edges[-1] >= .5 and seconds - float(t) >= .2:
            edges.append(round(float(t), 3))
    return [{"id": f"s{i + 1:03d}", "start": a, "end": b} for i, (a, b) in enumerate(zip(edges, edges[1:] + [seconds]))]


def tone(s: dict) -> list[float]:
    """Average brightness and colour (Y, U, V) of a few frames."""
    vf = (TONEMAP + "," if s.get("hdr") else "") + "fps=1,scale=160:-2,format=yuv420p,signalstats,metadata=print:file=-"
    txt = ff("-i", s["path"], "-vf", vf, "-frames:v", 20, "-an", "-f", "null", "-")
    got = [[float(x) for x in re.findall(rf"signalstats\.{k}=([\d.]+)", txt)] for k in ("YAVG", "UAVG", "VAVG")]
    return [round(sum(g) / len(g), 1) if g else 0 for g in got]


def picture(s: dict, at: list[float], out: Path) -> None:
    """Frames at these seconds, side by side."""
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        for i, t in enumerate(at):
            seek = [] if s["photo"] else ["-ss", f"{max(0, t):.3f}"]
            vf = (TONEMAP + "," if s.get("hdr") else "") + "scale=360:360:force_original_aspect_ratio=decrease,pad=360:360:(ow-iw)/2:(oh-ih)/2,setsar=1"
            ff(*seek, "-i", s["path"], "-frames:v", 1, "-vf", vf, f"{tmp}/{i:02d}.png")
        n = len(list(Path(tmp).glob("*.png")))
        if n:
            ff("-i", f"{tmp}/%02d.png", "-frames:v", 1, "-update", 1, "-vf", f"tile={n}x1", out)


def new(name: str, files: list[str], away: list[str], music: str | None, script: str | None, language: str | None) -> dict:
    d = folder(name)
    if d.exists():
        raise Bad(f"{name!r} already exists in {d}. Pick another name.")
    paths = [Path(f).expanduser().resolve() for f in files + away + ([music] if music else []) + ([script] if script else [])]
    for p in paths:
        if not p.is_file():
            raise Bad(f"no file at {p}")
    found = [(probe(p), i >= len(files)) for i, p in enumerate(paths[:len(files) + len(away)])]
    for s, _ in found:
        if not s["video"]:
            raise Bad(f"{s['name']} has no picture. Separate sound files aren't supported here; the reel cutter's raw footage prep syncs them.")
    lines = [x.strip() for x in paths[-1].read_text(encoding="utf-8").splitlines() if x.strip()] if script else []
    track = probe(paths[len(files) + len(away)]) if music else None
    d.mkdir(parents=True)
    try:
        project = {"name": name, "language": language, "script": lines, "sources": {}, "music": track}
        count = {"t": 0, "c": 0}
        for s, is_away in found:
            print(f"reading {s['name']}", file=sys.stderr)
            words: list[dict] = []
            if s["audio"] and not is_away:
                # the sound is padded to start with the picture, so word times match both
                ff("-i", s["path"], "-vn", "-ac", 1, "-ar", 16000, "-af", "aresample=async=1:first_pts=0", d / "tmp.wav")
                words = transcribe(d / "tmp.wav", d / f"{Path(s['name']).stem}.words.json", language)
            kind = "t" if len(words) >= 3 else "c"
            count[kind] += 1
            sid = f"{kind}{count[kind]}"
            if kind == "t":
                (d / "tmp.wav").rename(d / f"{sid}.wav")
                s["words"] = words
                s["lines"] = sentences(words)
                s["loudness"] = loudness(d / f"{sid}.wav")
                s["tone"] = tone(s)
                picture(s, [s["seconds"] * k for k in (.1, .5, .9)], d / f"{sid}.png")
            else:
                s["shots"] = [] if s["photo"] else find_shots(Path(s["path"]), d / f"{sid}.shots.json", s["seconds"])
                mids = [(x["start"] + x["end"]) / 2 for x in s["shots"]] or [0]
                if len(mids) == 1 and not s["photo"]:
                    mids = [s["seconds"] * k for k in (.1, .5, .9)]
                picture(s, mids[:12], d / f"{sid}.png")
            project["sources"][sid] = s
        (d / "tmp.wav").unlink(missing_ok=True)
        if not count["t"]:
            raise Bad("no speech found in these files. This tool edits reels where somebody talks, on camera or as a voiceover.")
        project["fps"] = out_fps([s for k, s in project["sources"].items() if k[0] == "t"])
        write(d / "project.json", project)
    except BaseException:
        shutil.rmtree(d)
        raise
    return project


def loudness(f: Path) -> float | None:
    m = measure_loudness(f)
    v = float(m["input_i"]) if m else -math.inf
    return round(v, 1) if v > -70 else None


def sentences(words: list[dict]) -> list[dict]:
    out, i = [], 0
    for s in prep.sentences(words):
        n = len(s["text"].split(" "))
        n = next((k for k in range(1, len(words) - i + 1) if " ".join(w["w"] for w in words[i:i + k]) == s["text"]), n)
        out.append({"a": i, "b": i + n, "start": s["start"], "end": s["end"], "text": s["text"]})
        i += n
    return out


def tokens(text: str) -> list[str]:
    return [t for t in (prep.norm(x) for x in text.split()) if t]


def alike(a: str, b: str) -> float:
    """1 is the same words. A run of three or more words also counts: transcripts often split a line in the wrong place."""
    x, y = tokens(a), tokens(b)
    m = difflib.SequenceMatcher(None, x, y, autojunk=False)
    run_ = m.find_longest_match(0, len(x), 0, len(y)).size
    return max(m.ratio(), run_ / min(len(x), len(y)) if run_ >= 3 else 0)


def all_lines(p: dict) -> list[tuple[str, dict]]:
    return [(f"{k}.{i}", s) for k, src in p["sources"].items() for i, s in enumerate(src.get("lines", []), 1)]


def takes(p: dict) -> list[list[str]]:
    """Lines said more than once, grouped. Compared by words only."""
    groups: list[list[tuple[str, str]]] = []
    for lid, s in all_lines(p):
        if len(tokens(s["text"])) < 3:
            continue
        best = max(groups, key=lambda g: alike(g[0][1], s["text"]), default=None)
        if best and alike(best[0][1], s["text"]) >= SAME_LINE:
            best.append((lid, s["text"]))
        else:
            groups.append([(lid, s["text"])])
    return [[x[0] for x in g] for g in groups if len(g) > 1]


def pack(p: dict) -> str:
    d, out = folder(p["name"]), [f"# {p['name']}"]
    for k, s in p["sources"].items():
        out.append(f"\n## {k} {s['name']} · {s['seconds']:.1f} s · {s['width']}x{s['height']}{' · HDR' if s.get('hdr') else ''}\nLook at {d / (k + '.png')}")
        if k[0] == "t":
            out.append(f"loudness {s['loudness']} LUFS · brightness and colour {s['tone']}")
            prev = 0.0
            for i, x in enumerate(s["lines"], 1):
                gap = x["start"] - prev
                out.append(f"{k}.{i} [{x['start']:.1f}-{x['end']:.1f}]{f' (after {gap:.1f} s of quiet)' if gap > 1 else ''} {x['text']}")
                prev = x["end"]
        elif s["photo"]:
            out.append("photo")
        else:
            out += [f"shot {i}: {x['start']:.1f}-{x['end']:.1f}" for i, x in enumerate(s["shots"], 1)]
    same = takes(p)
    if same:
        out.append("\n## Said more than once\n" + "\n".join(" / ".join(g) for g in same))
    if p["script"]:
        out.append("\n## Script, and the closest line for each")
        for t in p["script"]:
            near = sorted(((alike(t, s["text"]), lid) for lid, s in all_lines(p)), reverse=True)[:3]
            hit = ", ".join(lid for r, lid in near if r >= .5)
            out.append(f"- {t} -> {hit or 'not found: maybe not filmed, split across lines, or said differently'}")
    if p["music"]:
        out.append(f"\n## Music\n{p['music']['name']} · {p['music']['seconds']:.0f} s (not used unless the plan asks for it)")
    return "\n".join(out)


# ---------------------------------------------------------------- the edit

def quietest(wav: Path, a: float, b: float) -> float:
    """The quietest 20 ms between two moments, so a cut doesn't land in a breath or a word's tail."""
    with wave.open(str(wav)) as w:
        sr, total = w.getframerate(), w.getnframes()
        i, j = max(0, int(a * sr)), min(total, int(b * sr))
        step = sr // 50
        if j - i < step * 2:
            return max(0.0, (a + b) / 2)
        w.setpos(i)
        x = array.array("h", w.readframes(j - i))
    power = [(sum(v * v for v in x[k:k + step]), k) for k in range(0, len(x) - step + 1, step)]
    return (i + min(power)[1] + step / 2) / sr


def number(v, what: str, low: float, high: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        raise Bad(f"{what} must be a number from {low:g} to {high:g}")
    return float(v)


def build(p: dict, plan: dict) -> dict:
    """Turn a plan into clips on a frame grid. Raises Bad with every problem it finds."""
    errs: list[str] = []
    if not isinstance(plan, dict) or not isinstance(plan.get("lines"), list) or not plan["lines"]:
        raise Bad("the plan needs a list of lines")
    errs += [f"unknown setting {k!r}" for k in sorted(set(plan) - PLAN_KEYS)]
    d, src, fps = folder(p["name"]), p["sources"], p["fps"]
    F = fps[0] / fps[1]
    ids = dict(all_lines(p))
    clips, removed, tight, used, at = [], [], [], set(), 0

    def add(k: str, a: float, b: float, i: int, j: int, line: int) -> None:
        nonlocal at
        n = max(1, round((b - a) * F))
        clips.append({"src": k, "a": round(a, 3), "n": n, "at": at, "words": [i, j], "line": line})
        at += n

    for num, ln in enumerate(plan["lines"], 1):
        if not isinstance(ln, dict) or set(ln) - LINE_KEYS:
            errs.append(f"line {num}: only {sorted(LINE_KEYS)} are allowed")
            continue
        f, t = ln.get("from"), ln.get("to") or ln.get("from")
        if f not in ids or t not in ids:
            errs.append(f"line {num}: {f if f not in ids else t!r} is not a line in the footage")
            continue
        k, m = f.split(".")
        if t.split(".")[0] != k or int(t.split(".")[1]) < int(m):
            errs.append(f"line {num}: from {f} to {t} must go forward inside one file")
            continue
        words = src[k]["words"]
        i, j = ids[f]["a"], ids[t]["b"]
        try:
            lo = int(number(ln.get("first_word", 1), "first_word", 1, j - i))
            hi = int(number(ln.get("last_word", j - ids[t]["a"]), "last_word", 1, j - ids[t]["a"]))
        except Bad as e:
            errs.append(f"line {num}: {e}")
            continue
        i, j = i + lo - 1, ids[t]["a"] + hi
        if i >= j:
            errs.append(f"line {num}: nothing left after first_word and last_word")
            continue
        twice = used & {(k, w) for w in range(i, j)}
        if twice:
            errs.append(f"line {num}: uses words that another line already uses")
        used |= {(k, w) for w in range(i, j)}
        wav = d / f"{k}.wav"
        # Cut in the quiet just outside the first and last word, which keeps the breath when there is one.
        before = words[i - 1]["end"] if i else 0.0
        after = words[j]["start"] if j < len(words) else src[k]["seconds"]
        # Words that run together leave no gap, and Whisper's times can be off by a tenth, so look around the border.
        s0, e0 = words[i]["start"], words[j - 1]["end"]
        a = quietest(wav, s0 - .08, s0 + .06) if i and s0 - before < .05 else quietest(wav, max(before, s0 - .45), max(before, s0 - .04))
        b = quietest(wav, e0 - .06, e0 + .08) if j < len(words) and after - e0 < .05 else quietest(wav, min(after, e0 + .06), min(after, e0 + .45))
        if b - a < .1:
            errs.append(f"line {num}: too short to cut cleanly")
            continue
        if i and s0 - before < .05:
            tight.append(f"\"{words[i - 1]['w']} {words[i]['w']}\"")
        if j < len(words) and after - e0 < .05:
            tight.append(f"\"{words[j - 1]['w']} {words[j]['w']}\"")
        first = i
        for w in range(i, j - 1):
            gap = words[w + 1]["start"] - words[w]["end"]
            if gap > LONG_PAUSE:
                cut_a, cut_b = words[w]["end"] + KEPT_PAUSE * .55, words[w + 1]["start"] - KEPT_PAUSE * .45
                add(k, a, cut_a, first, w + 1, num)
                removed.append(f"{gap - KEPT_PAUSE:.1f} s of a {gap:.1f} s pause after \"{words[w]['w']}\" ({k})")
                a, first = cut_b, w + 1
        add(k, a, b, first, j, num)

    def said_at(lid: str) -> int | None:
        k, s = lid.split(".")[0], ids[lid]
        for c in clips:
            if c["src"] == k and c["words"][0] < s["b"] and c["words"][1] > s["a"]:
                w = max(c["words"][0], s["a"])
                return c["at"] + max(0, round((src[k]["words"][w]["start"] - c["a"]) * F))
        return None

    aways = []
    for num, c in enumerate(plan.get("cutaways") or [], 1):
        try:
            if not isinstance(c, dict) or set(c) - AWAY_KEYS:
                raise Bad(f"only {sorted(AWAY_KEYS)} are allowed")
            s = src.get(c.get("src"))
            if not s:
                raise Bad(f"no file {c.get('src')!r}")
            if not str(c.get("why") or "").strip():
                raise Bad("say why it's there. A cutaway with no reason is left out")
            if c.get("over") not in ids or said_at(c["over"]) is None:
                raise Bad(f"over {c.get('over')!r} is not a line in this edit")
            n = round(number(c.get("seconds"), "seconds", .5, 20) * F)
            start = number(c.get("in", 0), "in", 0, 1e5)
            begin = said_at(c["over"]) + round(number(c.get("delay", 0), "delay", -5, 20) * F)
            if begin < 0 or begin + n > at:
                raise Bad("it runs outside the reel")
            if not s["photo"] and start + n / F > s["seconds"] + .05:
                raise Bad(f"{s['name']} is only {s['seconds']:.1f} s long")
            if c.get("fit", "fill") not in ("fill", "whole"):
                raise Bad("fit is fill or whole")
            if c.get("sound") and not s["audio"]:
                raise Bad(f"{s['name']} has no sound")
            aways.append({"src": c["src"], "a": start, "n": n, "at": begin, "why": c["why"], "fit": c.get("fit", "fill"),
                          "sound": bool(c.get("sound")), "crop": number(c.get("crop", .5), "crop", 0, 1), "over": c["over"]})
        except Bad as e:
            errs.append(f"cutaway {num}: {e}")
    aways.sort(key=lambda c: c["at"])
    errs += [f"cutaways over {x['over']} and {y['over']} overlap" for x, y in zip(aways, aways[1:]) if x["at"] + x["n"] > y["at"]]
    if plan.get("music") and not p["music"]:
        errs.append("no music file was given to ./cut new")
    fix = plan.get("fix") or {}
    if not isinstance(fix, dict) or not all(isinstance(v, str) for v in fix.values()):
        errs.append('fix is a list of corrections like {"heard": "right"}')
        fix = {}
    crop = plan.get("crop") or {}
    try:
        crop = {k: number(v, "crop", 0, 1) for k, v in crop.items()}
    except (Bad, AttributeError):
        errs.append('crop is like {"t1": 0.4}, from 0 (left) to 1 (right)')
    said = {prep.norm(src[c["src"]]["words"][w]["w"]) for c in clips for w in range(*c["words"])}
    errs += [f"fix: nobody says {k!r} in this edit" for k in fix if prep.norm(k) not in said]
    if errs:
        raise Bad("the plan has problems:\n- " + "\n- ".join(errs))
    edit = {"clips": clips, "cutaways": aways, "frames": at, "fps": fps, "removed": removed, "tight": tight, "fix": fix, "crop": crop,
            "captions": plan.get("captions", True) is not False, "music": bool(plan.get("music")),
            "clean_sound": bool(plan.get("clean_sound")), "match_light": bool(plan.get("match_light"))}
    edit["cues"] = cues(p, edit)
    return edit


def cues(p: dict, e: dict) -> list[list]:
    """Captions as whole phrases, up to six words, broken at pauses and full stops."""
    F, fix = e["fps"][0] / e["fps"][1], {prep.norm(k): v for k, v in e["fix"].items()}
    words = []
    for c in e["clips"]:
        for w in p["sources"][c["src"]]["words"][slice(*c["words"])]:
            text = w["w"]
            if prep.norm(text) in fix:
                lead, tail = re.match(r"^\W*", text)[0], re.search(r"\W*$", text)[0]
                text = lead + fix[prep.norm(text)] + tail
            if not words or words[-1][3] != c["line"]:
                text = text[:1].upper() + text[1:]           # a trimmed line can start in the middle of a sentence
            a, b = (c["at"] / F + min(max(0, t - c["a"]), c["n"] / F) for t in (w["start"], w["end"]))
            words.append((a, b, text, c["line"]))
    phrases: list[list] = []
    for w in words:
        last = phrases[-1][-1] if phrases else None
        if not last or w[3] != last[3] or w[0] - last[1] > .5 and len(phrases[-1]) > 1 or re.search(r"[.?!।,;:]$", last[2]) and len(phrases[-1]) > 2 or re.search(r"[.?!।]$", last[2]):
            phrases.append([])
        phrases[-1].append(w)
    out = []
    for ph in phrases:
        parts = math.ceil(len(ph) / 6)
        for i in range(parts):
            x = ph[len(ph) * i // parts:len(ph) * (i + 1) // parts]
            out.append([x[0][0], x[-1][1], " ".join(w[2] for w in x)])
    end = e["frames"] / F
    for i, c in enumerate(out):                      # hold each one a little, and never over the next
        nxt = out[i + 1][0] if i + 1 < len(out) else end
        c[1] = nxt if nxt - c[1] < .4 else c[1] + .3
        c[0], c[1] = round(c[0], 3), round(min(c[1], end), 3)
    return out


def pieces(e: dict) -> list[dict]:
    """What is on screen from start to end: the speaker, with the cutaways laid over."""
    out = []
    for c in e["clips"]:
        out.append({**c, "kind": "talk"})
    for x in e["cutaways"]:
        new_, a, b = [], x["at"], x["at"] + x["n"]
        for q in out:
            qa, qb = q["at"], q["at"] + q["n"]
            if q["kind"] != "talk" or qb <= a or qa >= b:
                new_.append(q)
                continue
            F = e["fps"][0] / e["fps"][1]
            if qa < a:
                new_.append({**q, "n": a - qa})
            if qb > b:
                new_.append({**q, "at": b, "n": qb - b, "a": q["a"] + (b - qa) / F})
        out = new_ + [{**x, "kind": "cutaway"}]
    return sorted(out, key=lambda q: q["at"])


def notes(p: dict, e: dict) -> list[str]:
    """Things that often make an edit feel made by a machine. Questions, not a score."""
    F, out, ps = e["fps"][0] / e["fps"][1], [], pieces(e)
    starts = [c["at"] / F for c in e["cutaways"]]
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    if len(gaps) >= 3:
        mean = sum(gaps) / len(gaps)
        if math.sqrt(sum((g - mean) ** 2 for g in gaps) / len(gaps)) / mean < .15:
            out.append(f"The cutaways come every {mean:.1f} s, like a clock. Put them where there's something to see.")
    if len(ps) >= 5 and e["frames"] / F / len(ps) < 1.5:
        out.append(f"The picture changes every {e['frames'] / F / len(ps):.1f} s on average. Can a shot stay longer?")
    for c, n in zip(e["clips"], e["clips"][1:]):
        if c["src"] == n["src"] and not any(x["at"] < n["at"] < x["at"] + x["n"] for x in e["cutaways"]):
            word = p["sources"][n["src"]]["words"][n["words"][0]]["w"]
            out.append(f"Jump cut at {n['at'] / F:.1f} s, before \"{word}\". Fine if you like it; a cutaway would hide it.")
    if e["tight"]:
        out.append("These cuts split words that run together: " + ", ".join(e["tight"]) + ". Listen to them, or cut somewhere with a gap.")
    tones = {c["src"]: p["sources"][c["src"]]["tone"] for c in e["clips"]}
    base = tones[e["clips"][0]["src"]]
    for k, t in tones.items():
        if not e["match_light"] and max(abs(x - y) for x, y in zip(t, base)) > 10:
            out.append(f"{k} is lit differently from the first clip. Look at both pictures; match_light can move it a little closer.")
    return out


def describe(p: dict, e: dict, plan: dict) -> str:
    F, out = e["fps"][0] / e["fps"][1], [f"{e['frames'] / e['fps'][0] * e['fps'][1]:.1f} seconds, {len(e['clips'])} spoken clips, {len(e['cutaways'])} cutaways\n"]
    for num, ln in enumerate(plan["lines"], 1):
        cs = [c for c in e["clips"] if c["line"] == num]
        words = p["sources"][cs[0]["src"]]["words"][cs[0]["words"][0]:cs[-1]["words"][1]]
        out.append(f"{cs[0]['at'] / F:5.1f}  {' '.join(w['w'] for w in words)}   [{ln['from']}{', ' + ln['why'] if ln.get('why') else ''}]")
        end = cs[-1]["at"] + cs[-1]["n"]
        out += [f"{x['at'] / F:5.1f}    picture: {p['sources'][x['src']]['name']} for {x['n'] / F:.1f} s, {x['why']}" for x in e["cutaways"] if cs[0]["at"] <= x["at"] < end]
    kept = {(c["src"], w) for c in e["clips"] for w in range(*c["words"])}
    left = [f"{lid} {s['text']}" for lid, s in all_lines(p) if not any((lid.split('.')[0], w) in kept for w in range(s["a"], s["b"]))]
    part = [f"{lid} {' '.join(p['sources'][lid.split('.')[0]]['words'][w]['w'] for w in range(s['a'], s['b']) if (lid.split('.')[0], w) not in kept)}"
            for lid, s in all_lines(p) if 0 < sum((lid.split('.')[0], w) in kept for w in range(s["a"], s["b"])) < s["b"] - s["a"]]
    for head, items in (("Left out", left), ("Words trimmed", part), ("Pauses shortened", e["removed"]), ("Worth a look", notes(p, e))):
        if items:
            out.append(f"\n{head}:\n- " + "\n- ".join(items))
    on = [n for n, k in (("captions", "captions"), ("music under the voice", "music"), ("noise cleanup", "clean_sound"), ("light matching", "match_light")) if e[k]]
    out.append("\nOn: " + (", ".join(on) or "nothing extra"))
    if e["captions"]:
        out.append("Captions: " + " | ".join(c[2] for c in e["cues"]))
    return "\n".join(out)


# ---------------------------------------------------------------- making the file

def captions_file(e: dict, size: tuple[int, int], out: Path) -> None:
    w, h = size

    def t(x: float) -> str:
        cs = round(x * 100)
        return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\n"
            f"Style: C,Helvetica,{h * .036:.0f},&H00FFFFFF,&H00202020,&H00000000,1,1,{h * .0018:.1f},0,2,{w * .12:.0f},{w * .12:.0f},{h * .24:.0f}\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Text\n")
    rows = []
    for a, b, text in e["cues"]:
        text = text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")
        rows.append(f"Dialogue: 0,{t(a)},{t(b)},C,{text}")
    out.write_text(head + "\n".join(rows) + "\n", encoding="utf-8")


def look(s: dict, q: dict, e: dict, size: tuple[int, int], p: dict) -> str:
    w, h = size
    vf = [TONEMAP] if s.get("hdr") else []
    if e["match_light"] and q["kind"] == "talk":
        base = p["sources"][e["clips"][0]["src"]]["tone"]
        dy, du, dv = (max(-m, min(m, round(b - t))) for b, t, m in zip(base, s["tone"], (12, 6, 6)))
        if dy or du or dv:
            vf.append(f"format=yuv420p,lutyuv=y=clip(val+({dy})\\,16\\,235):u=clip(val+({du})\\,16\\,240):v=clip(val+({dv})\\,16\\,240)")
    F = f"{e['fps'][0]}/{e['fps'][1]}"
    if not s["photo"]:
        vf.append(f"fps={F}:start_time=0")
    if q.get("fit") == "whole":
        vf.append(f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black")
    else:
        x = q.get("crop", e["crop"].get(q["src"], .5))
        vf.append(f"scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={w}:{h}:(iw-ow)*{x}:(ih-oh)/2")
    return ",".join(vf + ["setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration=1"])


def voice(p: dict, e: dict, out: Path, tmp: Path) -> None:
    """The spoken clips joined to the exact sample, each file brought to the same loudness first."""
    F, total = e["fps"][0] / e["fps"][1], 0
    with wave.open(str(out), "wb") as joined:
        joined.setnchannels(1), joined.setsampwidth(2), joined.setframerate(RATE)
        for i, c in enumerate(e["clips"]):
            s = p["sources"][c["src"]]
            n = round((c["at"] + c["n"]) / F * RATE) - total
            total += n
            gain = max(-15, min(15, VOICE_LUFS - 4 - s["loudness"])) if s["loudness"] is not None else 0
            clean = "highpass=f=80,afftdn=nr=8:nf=-40," if e["clean_sound"] else ""
            end = n / RATE
            # decode from a little earlier and trim, so noise cleanup has settled before the first word
            lead = min(c["a"], .5)
            ff("-ss", f"{c['a'] - lead:.3f}", "-i", s["path"], "-t", f"{end + lead + .2:.3f}", "-vn", "-ac", 1, "-af",
               f"aresample={RATE}:async=1:first_pts=0,{clean}volume={gain:.1f}dB,atrim=start={lead + (CLEAN_LAG if clean else 0):.3f},asetpts=PTS-STARTPTS,apad,atrim=end_sample={n},"
               f"afade=t=in:d=0.01,afade=t=out:st={max(0, end - .015):.4f}:d=0.015", "-c:a", "pcm_s16le", tmp / "a.wav")
            with wave.open(str(tmp / "a.wav")) as w:
                if w.getnframes() != n:
                    raise Bad(f"the sound of {c['src']} came out the wrong length")
                joined.writeframes(w.readframes(n))


def mix(p: dict, e: dict, tmp: Path) -> Path:
    F = e["fps"][0] / e["fps"][1]
    ins, graph, tags = ["-i", tmp / "voice.wav"], [], []
    for x in e["cutaways"]:
        if x["sound"]:
            i = len(tags) + 1
            ins += ["-ss", f"{x['a']:.3f}", "-t", f"{x['n'] / F:.3f}", "-i", p["sources"][x["src"]]["path"]]
            graph.append(f"[{i}:a:0]aresample={RATE},aformat=channel_layouts=mono,volume=-12dB,afade=t=in:d=0.05,adelay={round(x['at'] / F * 1000)}:all=1[s{i}]")
            tags.append(f"[s{i}]")
    first = "[0:a]"
    if e["music"]:
        i = len(tags) + 1
        ins += ["-stream_loop", "-1", "-i", p["music"]["path"]]
        m = loudness(Path(p["music"]["path"]))
        gain = (VOICE_LUFS - 4 + MUSIC_UNDER) - (m if m is not None else -14)
        end = e["frames"] / F
        graph += ["[0:a]asplit=2[v][key]", f"[{i}:a:0]aresample={RATE},aformat=channel_layouts=mono,atrim=end={end:.3f},volume={gain:.1f}dB,afade=t=in:d=0.3,afade=t=out:st={max(0, end - 1):.3f}:d=1[mu]",
                  "[mu][key]sidechaincompress=threshold=0.03:ratio=3:attack=30:release=500[duck]"]
        first = "[v]"
        tags.append("[duck]")
    if not tags:
        return tmp / "voice.wav"
    graph.append(first + "".join(tags) + f"amix=inputs={len(tags) + 1}:duration=first:normalize=0[out]")
    ff(*ins, "-filter_complex", ";".join(graph), "-map", "[out]", "-c:a", "pcm_s16le", tmp / "mix.wav")
    return tmp / "mix.wav"


def digest(d: Path) -> str:
    return hashlib.sha256((d / "plan.json").read_bytes()).hexdigest()


def current(name: str) -> tuple[dict, dict, dict]:
    p, d = load(name), folder(name)
    if not (d / "plan.json").exists():
        raise Bad(f"no edit yet. Write one and run ./cut plan {name} --file plan.json")
    gone = [s["name"] for s in p["sources"].values() if not Path(s["path"]).is_file()]
    if gone:
        raise Bad("these files have moved or been deleted: " + ", ".join(gone))
    plan = json.loads((d / "plan.json").read_text(encoding="utf-8"))
    return p, plan, build(p, plan)


def render(name: str, draft: bool) -> dict:
    p, _, e = current(name)
    d = folder(name)
    if not draft and ((d / "approved").read_text() if (d / "approved").exists() else "") != digest(d):
        raise Bad(f"this edit isn't approved. Show it to the person first, then run ./cut approve {name}")
    size = (540, 960) if draft else (1080, 1920)
    secs = e["frames"] * e["fps"][1] / e["fps"][0]
    need = (2 if draft else 8) * secs + 100
    free = shutil.disk_usage(d).free / 1e6
    if free < need:
        raise Bad(f"this needs about {need:.0f} MB of free disk and you have {free:.0f} MB")
    F, out = f"{e['fps'][0]}/{e['fps'][1]}", d / ("draft.mp4" if draft else f"{name}.mp4")
    ps = pieces(e)
    with tempfile.TemporaryDirectory(dir=d) as t:
        tmp = Path(t)
        for i, q in enumerate(ps):
            print(f"\rpicture {i + 1} of {len(ps)}", end="", file=sys.stderr)
            s = p["sources"][q["src"]]
            src = ["-loop", 1, "-framerate", F, "-i", s["path"]] if s["photo"] else ["-ss", f"{q['a']:.3f}", "-i", s["path"]]
            ff(*src, "-an", "-vf", look(s, q, e, size, p), "-frames:v", q["n"], "-r", F, "-c:v", "libx264", "-preset", "veryfast",
               "-crf", 26 if draft else 15, "-video_track_timescale", 90000, tmp / f"{i:03d}.mp4")
        print("", file=sys.stderr)
        (tmp / "list.txt").write_text("".join(f"file '{i:03d}.mp4'\n" for i in range(len(ps))))
        voice(p, e, tmp / "voice.wav", tmp)
        sound = mix(p, e, tmp)
        vf = []
        if e["captions"] and e["cues"]:
            captions_file(e, size, tmp / "c.ass")
            vf = ["-vf", ass_filter(tmp / "c.ass")]
        ff("-f", "concat", "-safe", 0, "-i", tmp / "list.txt", "-i", sound, "-map", "0:v", "-map", "1:a", *vf,
           "-c:v", "libx264", "-preset", "veryfast" if draft else "medium", "-crf", 26 if draft else 19, "-pix_fmt", "yuv420p",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
           "-frames:v", e["frames"], "-c:a", "pcm_s16le", "-ac", 2, tmp / "full.mov")
        normalise(tmp / "full.mov", tmp / "done.mp4", two_pass=True)
        got = check(tmp / "done.mp4", e, size)
        os.replace(tmp / "done.mp4", out)
    marks = [q["at"] + min(2, q["n"] - 1) for q in ps][:24]
    cols = min(6, len(marks))
    ff("-i", out, "-vf", "select='" + "+".join(f"eq(n,{m})" for m in marks) + f"',scale=270:-2,tile={cols}x{math.ceil(len(marks) / cols)}",
       "-fps_mode", "vfr", "-frames:v", 1, "-update", 1, d / "cuts.png")
    return {"file": str(out), "look_at": str(d / "cuts.png"), **got}


def check(f: Path, e: dict, size: tuple[int, int]) -> dict:
    """Read the finished file back. A wrong size, length or silent track stops here."""
    r = json.loads(run(["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=codec_type,width,height,nb_read_frames,duration", "-of", "json", f]).stdout)["streams"]
    v, a = (next((s for s in r if s["codec_type"] == k), None) for k in ("video", "audio"))
    if not v or not a:
        raise Bad("the finished file is missing its picture or its sound")
    secs, lufs = e["frames"] * e["fps"][1] / e["fps"][0], loudness(f)
    if (v["width"], v["height"]) != size or int(v["nb_read_frames"]) != e["frames"]:
        raise Bad(f"the finished file is {v['width']}x{v['height']} with {v['nb_read_frames']} frames; expected {size[0]}x{size[1]} with {e['frames']}")
    if abs(float(a["duration"]) - secs) > .1 or lufs is None:
        raise Bad("the finished file's sound is silent or the wrong length")
    return {"seconds": round(secs, 1), "size": f"{size[0]}x{size[1]}", "loudness_lufs": lufs}


def listen(name: str) -> dict:
    p, _, e = current(name)
    d = folder(name)
    f = d / f"{name}.mp4"
    f = f if f.exists() else d / "draft.mp4"
    if not f.exists():
        raise Bad("nothing rendered yet")
    with tempfile.TemporaryDirectory(dir=d) as tmp:
        ff("-i", f, "-vn", "-ac", 1, "-ar", 16000, f"{tmp}/x.wav")
        heard = [prep.norm(w["w"]) for w in transcribe(Path(tmp) / "x.wav", Path(tmp) / "finished.words.json", p["language"])]
    want = [prep.norm(w["w"]) for c in e["clips"] for w in p["sources"][c["src"]]["words"][slice(*c["words"])]]
    diff = [{"planned": " ".join(want[a:b]), "heard": " ".join(heard[x:y])}
            for op, a, b, x, y in difflib.SequenceMatcher(None, want, heard, autojunk=False).get_opcodes() if op != "equal"]
    return {"file": str(f), "words": len(want), "differences": diff}


def export(name: str, verify: bool) -> dict:
    p, _, e = current(name)
    d, fps = folder(name) / "timeline", tuple(e["fps"])
    F = fps[0] / fps[1]
    d.mkdir(exist_ok=True)
    tl = T.Timeline(name, fps=fps, width=1080, height=1920)
    photos = [x for x in e["cutaways"] if p["sources"][x["src"]]["photo"]]
    aways = [x for x in e["cutaways"] if x not in photos]
    for k in dict.fromkeys([c["src"] for c in e["clips"]] + [x["src"] for x in aways]):
        s = p["sources"][k]
        tl.sources[k] = T.Source(s["path"], s["seconds"], T.fps_of(s["fps"]), s["width"], s["height"], True, s["audio"], s.get("channels", 2), name=s["name"])
    item = lambda c, **kw: T.Item(c["src"], c["a"], c["a"] + c["n"] / F, c["at"] / F, **kw)
    tl.tracks = [T.Track("V1", "video", [item(c) for c in e["clips"]])]
    if aways:
        tl.tracks.append(T.Track("V2 cutaways", "video", [item(x, video_only=not x["sound"]) for x in aways]))
    tl.markers = [T.Marker(x["at"] / F, "photo: " + p["sources"][x["src"]]["name"], f"{x['n'] / F:.1f} s, {x['why']}") for x in photos]
    if e["music"]:
        tl.markers.append(T.Marker(0, "music: " + p["music"]["name"], "add it under the voice"))
    (d / "timeline.fcpxml").write_text(T.to_fcpxml(tl), encoding="utf-8")
    (d / "timeline.xml").write_text(T.to_xmeml(tl), encoding="utf-8")
    (d / "captions.srt").write_text(T.to_srt([tuple(c) for c in e["cues"]]), encoding="utf-8")
    out = {"folder": str(d), "resolve": "timeline.fcpxml", "premiere": "timeline.xml", "by_hand": [m.name for m in tl.markers]}
    if verify:
        from reel.shoot import verify_files
        (d / "expected.json").write_text(json.dumps(T.summary(tl)))
        out["read_back"] = verify_files(d / "expected.json", [d / "timeline.fcpxml", d / "timeline.xml"])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="./cut", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    x = sub.add_parser("new")
    x.add_argument("name"), x.add_argument("files", nargs="+")
    x.add_argument("--cutaway", nargs="+", default=[]), x.add_argument("--music"), x.add_argument("--script"), x.add_argument("--language")
    for c in ("pack", "plan", "approve", "render", "listen", "export"):
        x = sub.add_parser(c)
        x.add_argument("name")
        if c == "plan":
            x.add_argument("--file", required=True)
        if c == "render":
            x.add_argument("--draft", action="store_true")
        if c == "export":
            x.add_argument("--verify", action="store_true", help="read the timeline back with a separate program (downloads it once)")
    a = ap.parse_args(argv)
    try:
        use_full_ffmpeg()
        for tool in ("ffmpeg", "ffprobe"):
            if not which(tool):
                raise Bad("ffmpeg is missing. On a Mac, run: brew install ffmpeg-full. Otherwise: https://ffmpeg.org/download.html")
        missing = use_full_ffmpeg() if a.cmd in ("new", "render") else []
        if missing:
            raise Bad(ffmpeg_help(missing))
        if a.cmd == "new":
            print(pack(new(a.name, a.files, a.cutaway, a.music, a.script, a.language)))
        elif a.cmd == "pack":
            print(pack(load(a.name)))
        elif a.cmd == "plan":
            p = load(a.name)
            try:
                plan = json.loads(Path(a.file).expanduser().read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as err:
                raise Bad(f"can't read {a.file}: {err}") from None
            e = build(p, plan)
            write(folder(a.name) / "plan.json", plan)
            print(describe(p, e, plan))
        elif a.cmd == "approve":
            current(a.name)
            (folder(a.name) / "approved").write_text(digest(folder(a.name)))
            print("Approved. Any change to the edit needs a new yes.")
        else:
            r = render(a.name, a.draft) if a.cmd == "render" else listen(a.name) if a.cmd == "listen" else export(a.name, a.verify)
            print(json.dumps(r, ensure_ascii=False, indent=1))
    except (Bad, RuntimeError) as err:
        print(err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
