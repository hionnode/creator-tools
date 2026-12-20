"""The prep on a shoot: speech, picture, angles, CFR mezzanines — the chopping before the export.

    reel.py shoot prep <id> [--speech] [--pictures] [--angles] [--mezzanines] [--language en]

Everything here is mechanical and reversible; judgement stays with the agent through two hand-offs:
    shoot pack <id>                      the transcript by sentence + the shot frames, as markdown
    shoot chapters <id> --file f.json    [{"at": 21.5, "title": "…"}]   → validated: `at` on a sentence start
    shoot tags <id> --file f.json        {"s004/003": {"desc": "…", "tags": [..]}}   → validated: known shots

Times in `shoot.json` are on the shoot's timeline (the reference source at 0).

**Speech** — the best dialogue source (a mic, else the main camera) is transcribed (faster-whisper via
`scripts/transcribe_local.py`); sentences split on end punctuation or a ≥ 0.7 s pause.
  - *retake*: a sentence whose opening (up to 4 words) is repeated by one of the next three sentences within 45 s —
    the earlier take goes, the later stays (the last clean take wins);
  - *false start*: a sentence of ≤ 5 words that the next sentence restarts (same first two words);
  - *pause*: a gap > 1.0 s between kept words is tightened to 0.25 s on each side;
  - chapter candidates at gaps ≥ 2 s; the chapters themselves are the agent's (`shoot chapters`).
**Picture** — each b-roll clip gets a 540p proxy, PySceneDetect shots (`scripts/detect_scenes.py`), one frame and
a brightness per shot; the agent describes and tags the frames (`shoot tags`).
**Angles** — two or more mics (separate files, or channels of one recorder file): per-mic energy in 100 ms windows
(`scripts/mic_turns.py`) gives exact turns; each mic maps to a camera angle (`shoot angles --map`, else a guess the
README flags); turns shorter than 1.5 s never switch the picture.
**Mezzanines** — a constant-frame-rate H.264 copy of every VFR source (Resolve drifts on VFR); the export can link them.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .workspace import SCRIPTS_DIR, run, which

END = re.compile(r"[.?!।]$")
PAUSE_SENT = 0.7
PAUSE_CUT = 1.0
PAUSE_KEEP = 0.25
CHAPTER_GAP = 2.0
RETAKE_LOOK = 3
RETAKE_WINDOW = 45.0
MIN_TURN = 1.5


def norm(w: str) -> str:
    return re.sub(r"[^\w]+", "", w.lower(), flags=re.UNICODE)


# -------- speech -----------------------------------------------------------------


def speech_source(data: dict) -> dict | None:
    """The mic when there is one (the longest dialogue source), else the main camera."""
    srcs = [s for s in data["sources"] if s.get("start") is not None]
    mics = sorted((s for s in srcs if s["role"] == "dialogue"), key=lambda s: -s["duration"])
    return mics[0] if mics else next((s for s in srcs if s["role"] == "main"), None)


def transcribe(d: Path, s: dict, language: str | None, model: str, say=print) -> list[dict]:
    wav = d / "audio" / f"{s['id']}.wav"
    if not wav.exists():
        wav.parent.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-y", "-v", "error", "-i", s["path"], "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
    out = d / "speech" / f"{s['id']}.words.json"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        if not which("uv"):
            raise RuntimeError("uv is needed for local transcription")
        say(f"transcribing {s['name']} (faster-whisper {model})")
        cmd = ["uv", "run", "--quiet", str(SCRIPTS_DIR / "transcribe_local.py"), "--audio", str(wav), "--out", str(out), "--model", model]
        if language:
            cmd += ["--language", language]
        proc = run(cmd, check=False, timeout=6 * 3600)
        if proc.returncode != 0:
            raise RuntimeError("transcription failed: " + proc.stderr[-400:])
    return json.loads(out.read_text())["words"]


def sentences(words: list[dict]) -> list[dict]:
    out, cur = [], []
    for i, w in enumerate(words):
        if cur and w["start"] - words[i - 1]["end"] >= PAUSE_SENT:
            out.append(cur)
            cur = []
        cur.append(w)
        if END.search(w["w"].strip()):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [{"start": ws[0]["start"], "end": ws[-1]["end"], "text": " ".join(w["w"] for w in ws),
             "tokens": [t for t in (norm(w["w"]) for w in ws) if t]} for ws in out]


def find_removals(sents: list[dict], words: list[dict]) -> list[dict]:
    removed = []
    for i, s in enumerate(sents):
        tok = s["tokens"]
        if len(tok) < 2:
            continue
        for j in range(i + 1, min(len(sents), i + 1 + RETAKE_LOOK)):
            nxt = sents[j]
            if nxt["start"] - s["end"] > RETAKE_WINDOW:
                break
            k = min(4, len(tok), len(nxt["tokens"]))
            same_open = k >= 2 and tok[:k] == nxt["tokens"][:k]
            false_start = len(tok) <= 5 and nxt["tokens"][:2] == tok[:2]
            if same_open or false_start:
                # the take and the gap after it, keeping a breath before the next sentence; what sits between stays
                end = max(s["end"], sents[i + 1]["start"] - 0.15)
                start = s["start"] - 0.05
                if i > 0:
                    start = min(start, max(sents[i - 1]["end"] + PAUSE_KEEP, start - 10))
                removed.append({"a": round(start, 3), "b": round(end, 3), "kind": "retake" if same_open else "false start",
                                "text": s["text"], "kept_at": round(nxt["start"], 3)})
                break
    gone = [(r["a"], r["b"]) for r in removed]
    kept_words = [w for w in words if not any(a - 0.01 <= w["start"] < b for a, b in gone)]
    for a, b in zip(kept_words, kept_words[1:]):
        gap = b["start"] - a["end"]
        if gap > PAUSE_CUT and not any(a["end"] <= y and x <= b["start"] for x, y in gone):   # a gap around a removed take is that take's
            removed.append({"a": round(a["end"] + PAUSE_KEEP, 3), "b": round(b["start"] - PAUSE_KEEP, 3), "kind": "pause",
                            "text": f"{gap:.1f} s pause", "kept_at": round(b["start"], 3)})
    return sorted(removed, key=lambda r: r["a"])


def kept_ranges(words: list[dict], removed: list[dict]) -> list[list[float]]:
    if not words:
        return []
    a0, b0 = words[0]["start"] - 0.25, words[-1]["end"] + 0.35
    out, cur = [], a0
    for r in removed:
        if r["a"] > cur:
            out.append([round(cur, 3), round(r["a"], 3)])
        cur = max(cur, r["b"])
    if cur < b0:
        out.append([round(cur, 3), round(b0, 3)])
    return [x for x in out if x[1] - x[0] > 0.1]


def speech_prep(d: Path, data: dict, language: str | None = None, model: str = "small", say=print) -> dict:
    src = speech_source(data)
    if not src:
        raise ValueError("no speech source (no mic and no main camera) to transcribe")
    raw = transcribe(d, src, language, model, say)
    words = [{**w, "start": round(w["start"] + src["start"], 3), "end": round(w["end"] + src["start"], 3)} for w in raw]
    sents = sentences(words)
    removed = find_removals(sents, words)
    kept = kept_ranges(words, removed)
    cands = [round(b["start"], 3) for a, b in zip(sents, sents[1:]) if b["start"] - a["end"] >= CHAPTER_GAP]
    speech = {"source": src["id"], "language": language, "model": model, "words": words,
              "sentences": [{k: s[k] for k in ("start", "end", "text")} for s in sents],
              "removed": removed, "kept": kept, "chapter_candidates": cands,
              "chapters": (data.get("speech") or {}).get("chapters", [])}
    data["speech"] = speech
    raw_len = (words[-1]["end"] - words[0]["start"]) if words else 0
    say(f"speech: {len(words)} words · {sum(1 for r in removed if r['kind'] != 'pause')} retakes/false starts · "
        f"{sum(1 for r in removed if r['kind'] == 'pause')} pauses tightened · {raw_len:.1f} s → {sum(b - a for a, b in kept):.1f} s")
    return speech


def save_chapters(data: dict, chapters: list[dict]) -> list[str]:
    sp = data.get("speech")
    if not sp:
        return ["run `shoot prep --speech` first"]
    starts = [s["start"] for s in sp["sentences"]]
    errs, ok = [], []
    for i, ch in enumerate(chapters):
        try:
            at, title = float(ch["at"]), str(ch["title"]).strip()
        except (KeyError, TypeError, ValueError):
            errs.append(f"chapter {i + 1}: needs at and title")
            continue
        near = min(starts, key=lambda x: abs(x - at)) if starts else None
        if near is None or abs(near - at) > 0.3:
            errs.append(f"chapter {i + 1} at {at}: not on a sentence start (nearest {near})")
        elif not title or len(title) > 80:
            errs.append(f"chapter {i + 1}: title must be 1–80 characters")
        else:
            ok.append({"at": near, "title": title})
    if not errs:
        sp["chapters"] = sorted(ok, key=lambda c: c["at"])
    return errs


def captions(data: dict, ranges: list | None = None, per_cue: int = 3) -> list[tuple[float, float, str]]:
    """Cues on the *cut* selects timeline: words inside the kept ranges, chunked like the reel captions."""
    sp = data.get("speech") or {}
    out, acc = [], 0.0
    for a, b in ranges if ranges is not None else sp.get("kept", []):
        seg = [w for w in sp.get("words", []) if w["start"] >= a - 0.01 and w["end"] <= b + 0.01]
        cur: list[dict] = []
        for w in seg + [None]:
            if cur and (w is None or len(cur) >= per_cue or w["start"] - cur[-1]["end"] > 0.25 or END.search(cur[-1]["w"])):
                out.append((acc + cur[0]["start"] - a, acc + max(cur[-1]["end"], cur[0]["start"] + 0.1) - a, " ".join(x["w"] for x in cur)))
                cur = []
            if w is not None:
                cur.append(w)
        acc += b - a
    return out


# -------- picture ------------------------------------------------------------------


def proxy(d: Path, s: dict) -> Path:
    side = (s.get("sidecar") or {}).get("proxy")
    if side and Path(side).exists():
        return Path(side)
    out = d / "proxies" / f"{s['id']}.mp4"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-y", "-v", "error", "-i", s["path"], "-vf", "scale=-2:540", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "26", "-an", str(out)], check=True)
    return out


def brightness(video: Path, t: float) -> int:
    """The mean luma (0–255) of one frame, by letting ffmpeg shrink it to one grey pixel."""
    proc = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                          "-vf", "scale=1:1:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    return proc.stdout[0] if proc.stdout else 0


def picture_prep(d: Path, data: dict, say=print) -> dict:
    pics = data.get("pictures") or {}
    for s in data["sources"]:
        if s["role"] != "broll" or s["kind"] != "video":
            continue
        px = proxy(d, s)
        shots_json = d / "pictures" / f"{s['id']}.shots.json"
        shots_json.parent.mkdir(parents=True, exist_ok=True)
        if not shots_json.exists() and which("uv"):
            run(["uv", "run", "--quiet", str(SCRIPTS_DIR / "detect_scenes.py"), "--video", str(px), "--out", str(shots_json)],
                check=False, timeout=3600)
        raw = json.loads(shots_json.read_text()).get("shots", []) if shots_json.exists() else []
        if not raw:
            raw = [{"id": "s001", "start": 0.0, "end": s["duration"]}]
        prev = {x["id"]: x for x in (pics.get(s["id"]) or {}).get("shots", [])}
        shots = []
        for i, sh in enumerate(raw, start=1):
            sid = f"{i:03d}"
            mid = (sh["start"] + sh["end"]) / 2
            frame = d / "pictures" / f"{s['id']}_{sid}.jpg"
            if not frame.exists():
                run(["ffmpeg", "-y", "-v", "error", "-ss", f"{mid:.3f}", "-i", str(px), "-frames:v", "1", "-vf", "scale=-2:360",
                     "-q:v", "4", str(frame)], check=False)
            y = brightness(px, mid)
            dur = sh["end"] - sh["start"]
            score = round((1.0 if 1.5 <= dur <= 8 else 0.6) * (1.0 if 40 <= y <= 215 else 0.5), 2)
            old = prev.get(sid, {})
            shots.append({"id": sid, "start": round(sh["start"], 3), "end": round(sh["end"], 3), "frame": str(frame),
                          "luma": y, "score": score, "desc": old.get("desc", ""), "tags": old.get("tags", [])})
        pics[s["id"]] = {"proxy": str(px), "shots": shots}
        say(f"picture: {s['name']} · {len(shots)} shot(s)")
    data["pictures"] = pics
    return pics


def save_tags(data: dict, tags: dict) -> list[str]:
    pics = data.get("pictures") or {}
    errs = []
    for key, v in tags.items():
        src, _, shot = key.partition("/")
        target = next((x for x in (pics.get(src) or {}).get("shots", []) if x["id"] == shot), None)
        if not target:
            errs.append(f"{key}: no such shot (keys are <source id>/<shot id>, from `shoot pack`)")
            continue
        tg = [str(t).strip().lower() for t in (v.get("tags") or []) if str(t).strip()]
        desc = str(v.get("desc") or "").strip()
        if len(tg) > 8 or len(desc) > 140:
            errs.append(f"{key}: at most 8 tags and a 140-character description")
            continue
        target["tags"], target["desc"] = tg, desc
    return errs


# -------- angles ----------------------------------------------------------------------


def mics(data: dict) -> list[dict]:
    """Every mic: each dialogue file's channels (a multitrack recorder has one mic per channel)."""
    out = []
    for s in data["sources"]:
        if s["role"] == "dialogue" and s.get("start") is not None:
            for ch in range(max(1, s["audio_channels"] or 1)):
                out.append({"id": f"{s['id']}:{ch}", "src": s["id"], "channel": ch, "name": f"{s['name']}" + (f" ch{ch + 1}" if s["audio_channels"] > 1 else ""),
                            "start": s["start"]})
    return out


def angles_prep(d: Path, data: dict, mapping: dict | None = None, say=print) -> dict:
    ms = mics(data)
    views = [s for s in data["sources"] if s["role"] in ("main", "angle")]
    if len(ms) < 2 or len(views) < 2:
        data["angles"] = {"mics": ms, "turns": [], "map": {}, "why": "needs 2+ mics and 2+ camera angles"}
        return data["angles"]
    wavs = {}
    for m in ms:
        src = next(s for s in data["sources"] if s["id"] == m["src"])
        w = d / "audio" / f"{m['src']}_ch{m['channel']}.wav"
        if not w.exists():
            w.parent.mkdir(parents=True, exist_ok=True)
            run(["ffmpeg", "-y", "-v", "error", "-i", src["path"], "-vn", "-af", f"pan=mono|c0=c{m['channel']}", "-ar", "16000", str(w)], check=True)
        wavs[m["id"]] = {"path": str(w), "start": m["start"]}
    proc = run(["uv", "run", "--quiet", str(SCRIPTS_DIR / "mic_turns.py"), json.dumps({"mics": wavs, "min_turn": MIN_TURN})], check=False, timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError("mic turns failed: " + proc.stderr[-400:])
    turns = json.loads(proc.stdout)["turns"]
    main = next(s for s in views if s["role"] == "main")
    others = sorted((s for s in views if s["role"] == "angle"), key=lambda s: s["name"])
    old = (data.get("angles") or {}).get("map") or {}
    guess = {m["id"]: (others[i]["id"] if i < len(others) else main["id"]) for i, m in enumerate(ms)}
    amap = {**guess, **old, **(mapping or {})}
    guessed = not (old or mapping)
    data["angles"] = {"mics": ms, "turns": turns, "map": amap, "wide": main["id"], "guessed": guessed}
    say(f"angles: {len(ms)} mics · {len(turns)} turns · map {'guessed — set it with shoot angles --map' if guessed else 'set'}")
    return data["angles"]


def angle_at(data: dict, t: float) -> str | None:
    an = data.get("angles") or {}
    for tr in an.get("turns", []):
        if tr["a"] <= t < tr["b"]:
            return an["map"].get(tr["mic"]) if tr["mic"] != "overlap" else an.get("wide")
    return an.get("wide")


# -------- mezzanines -------------------------------------------------------------------


def mezzanines(d: Path, data: dict, say=print) -> int:
    n = 0
    for s in data["sources"]:
        if not s.get("vfr") or s["kind"] != "video":
            continue
        out = d / "mezzanine" / (Path(s["name"]).stem + "_cfr.mp4")
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            say(f"CFR mezzanine for {s['name']} ({s['fps'][0]}/{s['fps'][1]})")
            run(["ffmpeg", "-y", "-v", "error", "-i", s["path"], "-vf", f"fps={s['fps'][0]}/{s['fps'][1]}", "-c:v", "libx264", "-preset", "medium",
                 "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-af", "aresample=async=1", str(out)], check=True)
        s["mezzanine"] = str(out)
        n += 1
    return n


# -------- the agent's pack -------------------------------------------------------------


def pack(data: dict) -> str:
    lines = [f"# Shoot pack — {data['name']}", "", f"kind: {data.get('kind')} · timeline {data['fps'][0]}/{data['fps'][1]} fps", ""]
    sp = data.get("speech")
    if sp:
        lines += ["## Speech — sentences (shoot seconds)", "",
                  f"Removed by the prep: {len(sp['removed'])} ({', '.join(sorted({r['kind'] for r in sp['removed']})) or 'none'}). "
                  f"Chapter candidates (gaps ≥ {CHAPTER_GAP} s): {sp['chapter_candidates']}.",
                  "Write chapters as `[{\"at\": <a sentence start below>, \"title\": \"…\"}]` → `reel.py shoot chapters <id> --file f.json`.", ""]
        gone = [(r["a"], r["b"]) for r in sp["removed"] if r["kind"] != "pause"]
        for s in sp["sentences"]:
            cut = any(a - 0.01 <= s["start"] < b for a, b in gone)
            lines.append(f"`[{s['start']:.2f}]` {'~~' if cut else ''}{s['text']}{'~~ (removed)' if cut else ''}")
        lines.append("")
    pics = data.get("pictures") or {}
    if pics:
        lines += ["## Picture — one frame per shot", "", "Open each frame and write `{\"<source>/<shot>\": {\"desc\": \"one line\", \"tags\": [\"subject\", \"place\", \"motion\", \"mood\"]}}` → `reel.py shoot tags <id> --file f.json`.", ""]
        names = {s["id"]: s["name"] for s in data["sources"]}
        for sid, p in pics.items():
            for sh in p["shots"]:
                lines.append(f"- `{sid}/{sh['id']}` {names.get(sid)} {sh['start']:.1f}–{sh['end']:.1f} s · luma {sh['luma']} · `{sh['frame']}`"
                             + (f" · **{sh['desc']}** {sh['tags']}" if sh["desc"] else ""))
    return "\n".join(lines) + "\n"
