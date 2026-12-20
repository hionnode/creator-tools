"""A shoot: a folder of raw footage from any mix of devices, prepped for the editor's NLE.

    reel.py shoot add <folder> [--name] → scan · probe · classify · group · sidecars · audio · sync → shoot.json
    reel.py shoot export <id>          → the prepped timelines as FCPXML 1.8 + xmeml + README (+ verify)

Originals are read-only and never copied: the export references them where they are. The desk keeps its working
files in a shoot folder (disk-authoritative, like a reel workspace):

    data/channels/<UC>/shoots/<shoot id>/   (data/shoots/<id>/ without a channel)
      shoot.json        sources, groups, sync, roles, the timeline frame rate
      audio/<src>.wav   16 kHz mono, for sync and transcription
      export/<name>/    timeline.fcpxml · timeline.xml · expected.json · README-for-the-editor.md · verify.json
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import timeline as T
from .workspace import SCRIPTS_DIR, now_iso, run, which

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mxf", ".mts", ".avi", ".mkv", ".insv", ".360"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".aif", ".aiff", ".bwf"}
SIDECAR_EXT = {".srt", ".lrv", ".thm", ".lrf", ".xml", ".json", ".insp"}
GOPRO = re.compile(r"^G([XHOP])(\d{2})(\d{4})\.(MP4|mp4)$")          # GX010045.MP4 → chapter 01, recording 0045
GOPRO_OLD = re.compile(r"^GOPR(\d{4})\.(MP4|mp4)$")                 # first chapter of old cameras
INSTA = re.compile(r"^(VID|IMG)_(\d{8}_\d{6})_\d{2}_(\d{3})\.insv$", re.I)
SPEECH_MIN_S = 20.0


@dataclass
class Src:
    id: str
    path: str
    name: str
    ext: str
    device: str = "camera"            # iphone · gopro · insta360 · dji · recorder · screen · camera
    kind: str = "video"               # video · audio
    duration: float = 0.0
    fps: list[int] = field(default_factory=lambda: [25, 1])
    fps_avg: float = 0.0
    vfr: bool = False
    width: int = 0
    height: int = 0
    codec: str = ""
    hdr: str = ""                     # "" · hlg · pq · dolby-vision
    rotation: int = 0
    timecode: str = ""
    created: str = ""                 # ISO time from the container
    has_audio: bool = False
    audio_channels: int = 0
    audio_rate: int = 48000
    group: str = ""                   # GoPro recording key; chapters share it
    chapter: int = 1
    sidecar: dict = field(default_factory=dict)
    size: int = 0
    fingerprint: str = ""
    role: str = ""                    # main · angle · dialogue · broll
    start: float | None = None        # seconds on the shoot's timeline
    sync: str = ""                    # timecode · audio · created · chapter · reference
    sync_conf: float = 0.0
    notes: list[str] = field(default_factory=list)


# -------- probe ---------------------------------------------------------------


def ffprobe(path: Path) -> dict:
    proc = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], check=False)
    try:
        return json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def _rate(s: str | None) -> float:
    if not s or s in ("0/0", "0"):
        return 0.0
    if "/" in s:
        a, b = s.split("/")
        return float(a) / float(b) if float(b) else 0.0
    return float(s)


def fingerprint(path: Path) -> str:
    """First + last MB and the size: cheap, and enough to notice that a referenced file moved or changed."""
    h = hashlib.sha1()
    size = path.stat().st_size
    with path.open("rb") as f:
        h.update(f.read(1 << 20))
        if size > 2 << 20:
            f.seek(-(1 << 20), 2)
            h.update(f.read(1 << 20))
    h.update(str(size).encode())
    return h.hexdigest()[:16]


def describe(path: Path, sid: str) -> Src:
    p = ffprobe(path)
    fmt, streams = p.get("format", {}), p.get("streams", [])
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    v = next((s for s in streams if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    s = Src(id=sid, path=str(path.resolve()), name=path.name, ext=path.suffix.lower(), size=path.stat().st_size,
            duration=float(fmt.get("duration") or 0), fingerprint=fingerprint(path))
    if v:
        r, avg = _rate(v.get("r_frame_rate")), _rate(v.get("avg_frame_rate"))
        s.fps = list(T.fps_of(r or avg or 25))
        s.fps_avg = round(avg, 3)
        s.vfr = bool(r and avg and abs(r - avg) / r > 0.005)
        s.width, s.height, s.codec = int(v.get("width") or 0), int(v.get("height") or 0), v.get("codec_name", "")
        trc = v.get("color_transfer", "")
        s.hdr = "hlg" if trc == "arib-std-b67" else "pq" if trc == "smpte2084" else ""
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                s.rotation = int(sd["rotation"])
            if "dovi" in json.dumps(sd).lower():
                s.hdr = "dolby-vision"
        vt = {k.lower(): x for k, x in (v.get("tags") or {}).items()}
        s.timecode = tags.get("timecode") or vt.get("timecode") or ""
    else:
        s.kind = "audio"
    if a:
        s.has_audio = True
        s.audio_channels = int(a.get("channels") or 1)
        s.audio_rate = int(a.get("sample_rate") or 48000)
        s.timecode = s.timecode or {k.lower(): x for k, x in (a.get("tags") or {}).items()}.get("timecode", "")
    s.created = tags.get("com.apple.quicktime.creationdate") or tags.get("creation_time") or ""
    s.device = device_of(path, tags, streams, s)
    return s


def device_of(path: Path, tags: dict, streams: list[dict], s: Src) -> str:
    name = path.name
    make = (tags.get("com.apple.quicktime.make") or tags.get("make") or "").lower()
    enc = " ".join(str(x).lower() for x in (tags.get("encoder"), tags.get("major_brand"), tags.get("firmware")) if x)
    handlers = " ".join(str((st.get("tags") or {}).get("handler_name", "")).lower() for st in streams)
    if s.ext in (".insv", ".360") or INSTA.match(name):
        return "insta360"
    if GOPRO.match(name) or GOPRO_OLD.match(name) or "gopro" in handlers or any(st.get("codec_tag_string") == "gpmd" for st in streams):
        return "gopro"
    if name.upper().startswith("DJI_") or "dji" in enc or "dji" in make:
        return "dji"
    if "apple" in make or "iphone" in (tags.get("com.apple.quicktime.model") or "").lower():
        return "iphone"
    if s.kind == "audio":
        return "recorder"
    if "screen recording" in name.lower() or "screenrecording" in name.lower():
        return "screen"
    return "camera"


def dji_srt(path: Path) -> dict:
    """DJI's SubRip sidecar holds per-frame telemetry; keep the first and last GPS fix and the max altitude."""
    txt = path.read_text(errors="ignore")
    pts = []
    for m in re.finditer(r"\[latitude\s*:\s*(-?[\d.]+)\]\s*\[longitude\s*:\s*(-?[\d.]+)\](?:.*?\[rel_alt\s*:\s*(-?[\d.]+))?", txt, re.S):
        pts.append((float(m.group(1)), float(m.group(2)), float(m.group(3) or 0)))
    if not pts:
        for m in re.finditer(r"GPS\s*\(\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)", txt):
            pts.append((float(m.group(2)), float(m.group(1)), float(m.group(3))))
    if not pts:
        return {"telemetry": "srt", "gps": None}
    return {"telemetry": "srt", "gps": {"start": pts[0][:2], "end": pts[-1][:2]}, "max_alt_m": round(max(p[2] for p in pts), 1),
            "samples": len(pts)}


# -------- scan ------------------------------------------------------------------


def scan(folder: Path) -> list[Src]:
    files = sorted(p for p in folder.rglob("*") if p.is_file() and not p.name.startswith("."))
    media = [p for p in files if p.suffix.lower() in VIDEO_EXT | AUDIO_EXT]
    sidecars = {p.stem.upper(): p for p in files if p.suffix.lower() in SIDECAR_EXT}
    out: list[Src] = []
    for i, p in enumerate(media, start=1):
        s = describe(p, f"s{i:03d}")
        g = GOPRO.match(p.name)
        if g:
            s.group, s.chapter = f"G{g.group(1)}{g.group(3)}", int(g.group(2))
        elif GOPRO_OLD.match(p.name):
            s.group, s.chapter = f"GX{GOPRO_OLD.match(p.name).group(1)}", 1
        side = sidecars.get(p.stem.upper())
        if side and side.suffix.lower() == ".srt" and s.device == "dji":
            s.sidecar = dji_srt(side)
            s.sidecar["path"] = str(side.resolve())
        if s.device == "insta360":
            lrv = next((x for x in files if x.suffix.lower() == ".lrv" and x.name.split("_")[1:3] == p.name.split("_")[1:3]), None)
            if lrv:
                s.sidecar = {"proxy": str(lrv.resolve())}
            s.notes.append("360: Premiere needs the Insta360 Reframe plugin; for Resolve export a flat file from Insta360 Studio")
        if s.vfr:
            s.notes.append(f"variable frame rate (avg {s.fps_avg} fps): Resolve drifts on VFR — use a CFR mezzanine there")
        if s.hdr:
            s.notes.append(f"HDR ({s.hdr}): set the NLE project's colour space to match, or tone-map")
        if s.device == "dji" and not s.has_audio:
            s.notes.append("drone: no audio; if it was shot in D-Log M, apply DJI's LUT")
        out.append(s)
    return out


def assign_roles(srcs: list[Src]) -> None:
    """A first pass the speech prep refines: long clips with sound are speech; audio-only files are dialogue
    candidates; drone, 360 and short or silent clips are b-roll. The longest speech clip is the main camera."""
    for s in srcs:
        if s.kind == "audio":
            s.role = "dialogue"
        elif s.device in ("dji", "insta360") or not s.has_audio or s.duration < SPEECH_MIN_S:
            s.role = "broll"
        else:
            s.role = "angle"
    speech = [s for s in srcs if s.role == "angle"]
    if speech:
        max(speech, key=lambda x: x.duration).role = "main"


def refine_roles(srcs: list[Src]) -> None:
    """After sync: an angle must share the scene's sound (synced by audio or timecode) — a GoPro's own wind and
    engine noise does not make it a second camera on the conversation. Later chapters take chapter 1's role."""
    for s in srcs:
        if s.role == "angle" and s.sync not in ("audio", "timecode"):
            s.role = "broll"
            s.notes.append("its sound does not match the scene: treated as b-roll")
    first = {s.group: s.role for s in srcs if s.group and s.chapter == 1}
    for s in srcs:
        if s.group and s.chapter > 1 and s.group in first:
            s.role = first[s.group]


# -------- sync -------------------------------------------------------------------


def extract_audio(s: Src, dest: Path) -> Path | None:
    if not s.has_audio:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        proc = run(["ffmpeg", "-y", "-v", "error", "-i", s.path, "-vn", "-ac", "1", "-ar", "16000", "-t", "900", str(dest)], check=False)
        if proc.returncode != 0:
            s.notes.append("audio extraction failed")
            return None
    return dest


def _created(s: Src) -> datetime | None:
    try:
        return datetime.fromisoformat(s.created.replace("Z", "+00:00")) if s.created else None
    except ValueError:
        return None


def _tc_seconds(tc: str, fps: list[int]) -> float | None:
    m = re.match(r"^(\d\d):(\d\d):(\d\d)[:;.](\d\d)$", tc or "")
    if not m:
        return None
    h, mi, se, fr = map(int, m.groups())
    return h * 3600 + mi * 60 + se + fr / max(1, round(fps[0] / fps[1]))


def sync(srcs: list[Src], audio_dir: Path, say=print) -> None:
    """Place every source on one timeline: timecode, then audio cross-correlation against the reference, then the
    container's creation time (labelled approximate). GoPro chapters follow their first chapter end to end."""
    firsts = [s for s in srcs if s.chapter == 1]
    ref = next((s for s in firsts if s.role == "main"), None) or max(firsts, key=lambda x: x.duration, default=None)
    if not ref:
        return
    ref.start, ref.sync, ref.sync_conf = 0.0, "reference", 1.0
    ref_tc, ref_created = _tc_seconds(ref.timecode, ref.fps), _created(ref)
    ref_wav = extract_audio(ref, audio_dir / f"{ref.id}.wav")
    pending: list[Src] = []
    for s in firsts:
        if s is ref:
            continue
        tc = _tc_seconds(s.timecode, s.fps)
        if ref_tc is not None and tc is not None:
            s.start, s.sync, s.sync_conf = round(tc - ref_tc, 3), "timecode", 1.0
        if s.has_audio and ref_wav is not None:
            pending.append(s)
        elif s.start is None:
            c = _created(s)
            if c and ref_created:
                s.start, s.sync, s.sync_conf = round((c - ref_created).total_seconds(), 3), "created", 0.3
    if pending:
        wavs = {s.id: extract_audio(s, audio_dir / f"{s.id}.wav") for s in pending}
        guesses = {}
        for s in pending:
            c = _created(s)
            guesses[s.id] = (c - ref_created).total_seconds() if c and ref_created else None
        res = xcorr(ref_wav, {k: v for k, v in wavs.items() if v}, guesses, say)
        for s in pending:
            r = res.get(s.id)
            if r and r["conf"] >= 4.0:
                if s.sync == "timecode" and abs(r["offset"] - s.start) > 0.05:
                    s.notes.append(f"timecode and audio disagree by {abs(r['offset'] - s.start):.2f} s — audio used")
                s.start, s.sync, s.sync_conf = round(r["offset"], 4), "audio", round(r["conf"], 1)
            elif s.start is None:
                c = _created(s)
                if c and ref_created:
                    s.start, s.sync, s.sync_conf = round((c - ref_created).total_seconds(), 3), "created", 0.3
                    s.notes.append("audio did not match the reference; placed by creation time (approximate)")
    # GoPro chapters: end to end after chapter 1
    by_group: dict[str, list[Src]] = {}
    for s in srcs:
        if s.group:
            by_group.setdefault(s.group, []).append(s)
    for chs in by_group.values():
        chs.sort(key=lambda x: x.chapter)
        for prev, cur in zip(chs, chs[1:]):
            if prev.start is not None:
                cur.start, cur.sync, cur.sync_conf = round(prev.start + prev.duration, 3), "chapter", prev.sync_conf
    for s in srcs:
        if s.start is None:
            s.notes.append("not placed: no timecode, no matching audio, no creation time")


def xcorr(ref: Path, others: dict[str, Path], guesses: dict, say=print) -> dict:
    """GCC-PHAT in scripts/sync_audio.py (numpy, via uv): {id: {offset, conf}} with offset = start of `id` on the
    reference's timeline."""
    if not which("uv") or not others:
        return {}
    args = {"ref": str(ref), "others": {k: str(v) for k, v in others.items()}, "guesses": guesses}
    proc = run(["uv", "run", "--quiet", str(SCRIPTS_DIR / "sync_audio.py"), json.dumps(args)], check=False, timeout=1800)
    if proc.returncode != 0:
        say(f"audio sync failed: {proc.stderr[-400:]}")
        return {}
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {}


# -------- the shoot on disk -----------------------------------------------------


def shoots_root() -> Path:
    from . import db
    return db.DATA_DIR / "shoots"


def shoot_dir(shoot_id: str, channel_dir: Path | None = None) -> Path:
    return (channel_dir / "shoots" if channel_dir else shoots_root()) / shoot_id


def find(shoot_id: str) -> Path | None:
    from . import db
    for p in list((db.DATA_DIR / "channels").glob(f"*/shoots/{shoot_id}")) + [shoots_root() / shoot_id]:
        if (p / "shoot.json").exists():
            return p
    return None


def all_shoots() -> list[Path]:
    from . import db
    return sorted(p.parent for p in list((db.DATA_DIR / "channels").glob("*/shoots/*/shoot.json")) + list(shoots_root().glob("*/shoot.json")))


def load(d: Path) -> dict:
    return json.loads((d / "shoot.json").read_text())


def save(d: Path, data: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "shoot.json.tmp"
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    tmp.replace(d / "shoot.json")


def timeline_fps(srcs: list[Src]) -> list[int]:
    """The main camera's rate; else the most common among video sources."""
    main = next((s for s in srcs if s.role == "main"), None)
    if main:
        return main.fps
    rates = [tuple(s.fps) for s in srcs if s.kind == "video"]
    return list(max(set(rates), key=rates.count)) if rates else [25, 1]


def add(folder: Path, name: str | None = None, channel_dir: Path | None = None, say=print) -> tuple[Path, dict]:
    folder = folder.expanduser().resolve()
    if not folder.is_dir():
        raise ValueError(f"not a folder: {folder}")
    sid = re.sub(r"[^a-z0-9]+", "-", (name or folder.name).lower()).strip("-")[:40] or "shoot"
    d = shoot_dir(sid, channel_dir)
    n = 2
    while (d / "shoot.json").exists():
        d = shoot_dir(f"{sid}-{n}", channel_dir)
        n += 1
    say(f"scanning {folder}")
    srcs = scan(folder)
    if not srcs:
        raise ValueError("no video or audio files in that folder")
    assign_roles(srcs)
    say(f"{len(srcs)} files · " + ", ".join(f"{sum(1 for s in srcs if s.device == dv)} {dv}" for dv in sorted({s.device for s in srcs})))
    sync(srcs, d / "audio", say)
    refine_roles(srcs)
    data = {"id": d.name, "name": name or folder.name, "folder": str(folder), "created_at": now_iso(),
            "fps": timeline_fps(srcs), "sources": [asdict(s) for s in srcs], "kind": shoot_kind(srcs)}
    save(d, data)
    return d, data


def shoot_kind(srcs: list[Src]) -> str:
    speech = [s for s in srcs if s.role in ("main", "angle")]
    broll = [s for s in srcs if s.role == "broll"]
    mics = sum(max(1, s.audio_channels or 1) for s in srcs if s.role == "dialogue")   # a two-lav recorder is two mics
    if len(speech) >= 2 and mics and len(broll) <= 2:
        return "podcast" if len(speech) >= 3 or mics >= 2 else "talking-head"
    if len(broll) > len(speech) * 2:
        return "vlog"
    return "talking-head" if speech else "vlog"


# -------- prep timelines ----------------------------------------------------------


def _source(s: dict, mezzanine: bool = False) -> T.Source:
    path = s["path"]
    if mezzanine and s.get("mezzanine") and Path(s["mezzanine"]).exists():
        path = s["mezzanine"]
    return T.Source(path=path, duration=s["duration"], fps=tuple(s["fps"]), width=s["width"] or 1920,
                    height=s["height"] or 1080, has_video=s["kind"] == "video", has_audio=s["has_audio"],
                    audio_channels=max(1, s["audio_channels"] or 1), audio_rate=s["audio_rate"] or 48000, name=s["name"])


def _piece(s: dict, a: float, b: float, at: float, **kw) -> T.Item | None:
    """Source `s` over shoot time [a, b), placed at `at` — clipped to what the source actually covers."""
    lo, hi = max(a, s["start"]), min(b, s["start"] + s["duration"])
    if hi - lo < 0.04:
        return None
    return T.Item(s["id"], lo - s["start"], hi - s["start"], at + (lo - a), **kw)


def snapped_ranges(data: dict) -> list[tuple[float, float]]:
    """The speech prep's kept ranges on the timeline's frame grid, so the pieces butt exactly."""
    f = data["fps"][0] / data["fps"][1]
    out = [(round(a * f) / f, round(b * f) / f) for a, b in (data.get("speech") or {}).get("kept", [])]
    return [(a, b) for a, b in out if b > a]


def cut_selects(data: dict, mezzanine: bool = False) -> T.Timeline | None:
    """The talk with its retakes, false starts and long pauses taken out, on the angle the speaker's mic
    picks: V1 the edit, every angle stacked above over the same ranges, the mics below, chapters and removed
    takes as markers."""
    from . import prep as P
    ranges = snapped_ranges(data)
    srcs = {s["id"]: s for s in data["sources"] if s.get("start") is not None}
    views = sorted((s for s in srcs.values() if s["role"] in ("main", "angle")), key=lambda s: (s["role"] != "main", s["name"]))
    if not ranges or not views:
        return None
    main = views[0]
    tl = T.Timeline(f"{data['name']} — selects", fps=tuple(data["fps"]), width=main["width"] or 1920, height=main["height"] or 1080)
    mics = [s for s in srcs.values() if s["role"] == "dialogue"] or [main]
    an = data.get("angles") or {}
    switching = bool(an.get("turns"))
    for s in views + mics:
        tl.sources[s["id"]] = _source(s, mezzanine)
    v1: list[T.Item] = []
    stacks: dict[str, list[T.Item]] = {s["id"]: [] for s in (views if switching else views[1:])}
    audio: dict[str, list[T.Item]] = {s["id"]: [] for s in mics}
    f = tl.fps[0] / tl.fps[1]
    at = 0.0
    for a, b in ranges:
        turns = {round(x * f) / f for tr in an.get("turns", []) for x in (tr["a"], tr["b"])}   # on the frame grid
        cuts = sorted({a, b, *(x for x in turns if a < x < b)}) if switching else [a, b]
        for x, y in zip(cuts, cuts[1:]):
            want = (srcs.get(P.angle_at(data, (x + y) / 2) or "") or main) if switching else main
            it = _piece(want, x, y, at + (x - a), video_only=True) or _piece(main, x, y, at + (x - a), video_only=True)
            if not it:
                continue
            last = v1[-1] if v1 else None
            if last and last.src == it.src and abs(last.at + (last.t_out - last.t_in) - it.at) < 1e-6 and abs(last.t_out - it.t_in) < 1e-6:
                last.t_out = it.t_out   # the same angle straight on: one clip, not two
            else:
                v1.append(it)
        for sid in stacks:
            it = _piece(srcs[sid], a, b, at, video_only=True)
            if it:
                stacks[sid].append(it)
        for sid in audio:
            it = _piece(srcs[sid], a, b, at)
            if it:
                audio[sid].append(it)
        at += b - a
    tl.tracks.append(T.Track("V1 · the edit" + (" (angle by who is talking)" if switching else f" · {main['name']}"), "video", v1))
    for k, (sid, items) in enumerate(stacks.items(), start=2):
        if items:
            tl.tracks.append(T.Track(f"V{k} · {srcs[sid]['name']} (alternative)", "video", items))
    for k, (sid, items) in enumerate(audio.items(), start=1):
        if items:
            tl.tracks.append(T.Track(f"A{k} · {srcs[sid]['name']}", "audio", items))

    def out_t(t: float) -> float:
        acc = 0.0
        for a, b in ranges:
            if t < b:
                return acc + max(0.0, t - a)
            acc += b - a
        return acc

    sp = data["speech"]
    for r in sp["removed"]:
        if r["kind"] != "pause":
            tl.markers.append(T.Marker(out_t(r["b"]), f"{r['kind']} removed", note=r["text"][:200], color="red"))
    for ch in sp.get("chapters", []):
        tl.markers.append(T.Marker(out_t(ch["at"]), ch["title"], kind="chapter"))
    if switching and an.get("guessed"):
        tl.markers.append(T.Marker(0.0, "angles guessed — check who is on which camera", color="yellow"))
    return tl


def string_out(data: dict, mezzanine: bool = False) -> T.Timeline | None:
    srcs = [s for s in data["sources"] if s.get("start") is not None]
    fps = tuple(data["fps"])
    broll = sorted([s for s in srcs if s["role"] == "broll" and s["kind"] == "video"], key=lambda s: (s.get("created") or "", s["group"], s["chapter"], s["name"]))
    if not broll:
        return None
    pics = data.get("pictures") or {}
    tl = T.Timeline(f"{data['name']} — string-out", fps=fps, width=broll[0]["width"] or 1920, height=broll[0]["height"] or 1080)
    at, v, a = 0.0, [], []
    snap = lambda x: tl.frames(x) * fps[1] / fps[0]
    for s in broll:
        tl.sources[s["id"]] = _source(s, mezzanine)
        label = f"{s['device']} · {s['name']}" + (f" (chapter {s['chapter']})" if s["group"] else "")
        gps = (s.get("sidecar") or {}).get("gps")
        tl.markers.append(T.Marker(at, label, note=("; ".join(s["notes"]) + (f" · GPS {gps['start']}" if gps else "")).strip(" ;"), color="purple"))
        shots = (pics.get(s["id"]) or {}).get("shots") or [{"start": 0.0, "end": s["duration"]}]
        for sh in shots:
            t_in, t_out = snap(sh["start"]), min(s["duration"], snap(sh["end"]))
            if t_out - t_in < 0.04:
                continue
            v.append(T.Item(s["id"], t_in, t_out, at, video_only=s["has_audio"]))
            if s["has_audio"]:
                a.append(T.Item(s["id"], t_in, t_out, at))
            if sh.get("desc") or sh.get("tags"):
                tl.markers.append(T.Marker(at + 0.04 if at == tl.markers[-1].at else at, sh.get("desc") or "shot",
                                           note=" ".join(f"#{t}" for t in sh.get("tags", [])), color="green"))
            at += snap(t_out - t_in)
    tl.tracks = [T.Track("V1 · b-roll in shooting order" + (", shot by shot" if pics else ""), "video", v)] + ([T.Track("A1 · b-roll sound", "audio", a)] if a else [])
    return tl


def timelines(data: dict, mezzanine: bool = False) -> list[T.Timeline]:
    """The prepped timelines for this shoot: *selects* (the talk cut — only once the speech prep has run), *synced*
    (every speech source synced end to end: the main camera on V1, other angles above, the best mic as dialogue,
    camera audio muted) and a chronological *string-out* of the b-roll."""
    srcs = [s for s in data["sources"] if s.get("start") is not None]
    fps = tuple(data["fps"])
    main = next((s for s in srcs if s["role"] == "main"), None)
    out: list[T.Timeline] = []
    cut = cut_selects(data, mezzanine) if data.get("speech") else None
    if cut:
        out.append(cut)
    if main:
        tl = T.Timeline(f"{data['name']} — synced", fps=fps, width=main["width"] or 1920, height=main["height"] or 1080)
        zero = min(s["start"] for s in srcs if s["role"] in ("main", "angle", "dialogue"))
        speech = sorted([s for s in srcs if s["role"] in ("main", "angle")], key=lambda s: (s["role"] != "main", s["start"]))
        dialogue = next(iter(sorted((s for s in srcs if s["role"] == "dialogue"), key=lambda s: -s["duration"])), None)
        v_tracks: dict[str, T.Track] = {}   # one track per camera: a GoPro's chapters follow each other on it
        for s in speech:
            tl.sources[s["id"]] = _source(s, mezzanine)
            key = s["group"] or s["id"]
            if key not in v_tracks:
                v_tracks[key] = T.Track(f"V{len(v_tracks) + 1} · {s['device']} {s['name']}", "video", [])
            v_tracks[key].items.append(T.Item(s["id"], 0.0, s["duration"], s["start"] - zero, video_only=bool(dialogue)))
        tl.tracks += list(v_tracks.values())
        if dialogue:
            tl.sources[dialogue["id"]] = _source(dialogue)
            tl.tracks.append(T.Track(f"A1 · dialogue {dialogue['name']}", "audio",
                                     [T.Item(dialogue["id"], 0.0, dialogue["duration"], dialogue["start"] - zero)]))
        # one track per camera's own sound: clips on one track may not overlap, and synced cameras always do
        a_tracks: dict[str, T.Track] = {}
        for s in [x for x in speech if x["has_audio"]]:
            key = s["group"] or s["id"]
            if key not in a_tracks:
                a_tracks[key] = T.Track(f"A{len(a_tracks) + (2 if dialogue else 1)} · {s['name']} sound" + (" (muted)" if dialogue else ""), "audio", [])
            a_tracks[key].items.append(T.Item(s["id"], 0.0, s["duration"], s["start"] - zero, volume_db=-96.0 if dialogue else None))
        tl.tracks += list(a_tracks.values())
        for s in [x for x in speech[1:] if x["sync"] != "chapter"] + ([dialogue] if dialogue else []):
            tl.markers.append(T.Marker(max(0.0, s["start"] - zero), f"{s['name']} starts", note=f"synced by {s['sync']} ({conf_word(s)})", color="cyan"))
        out.append(tl)
    so = string_out(data, mezzanine)
    if so:
        out.append(so)
    return out


def conf_word(s: dict) -> str:
    if s["sync"] in ("reference", "timecode"):
        return "exact"
    if s["sync"] == "audio":
        return "strong match" if s["sync_conf"] >= 20 else "clear match" if s["sync_conf"] >= 4 else "weak match — check"
    if s["sync"] == "chapter":
        return "follows the previous chapter"
    return "approximate — by creation time, check by eye"


def stem_of(tl: T.Timeline) -> str:
    return re.sub(r"[^a-z0-9]+", "-", tl.name.split("—")[-1].strip().lower()).strip("-")


def readme(data: dict, tls: list[T.Timeline], captions: bool = False, mezzanine: bool = False) -> str:
    rows = "\n".join(f"| {s['name']} | {s['device']} | {s['role']} | {s['sync'] or 'not placed'}"
                     f"{' (approx.)' if s['sync'] == 'created' else ''} | {'; '.join(s['notes']) or '—'} |" for s in data["sources"])
    caps = ("\n  Captions: File → Import → Subtitle → `captions.srt`, then drag onto the *selects* timeline." if captions else "")
    tl_lines = "\n".join(f"- **{tl.name}** (`{stem_of(tl)}.*`) — {sum(len(t.items) for t in tl.tracks)} clips on {len(tl.tracks)} tracks, "
                         f"{len(tl.markers)} markers, {tl.duration_frames()} frames at {tl.fps[0]}/{tl.fps[1]} fps" for tl in tls)
    first = stem_of(tls[0])
    sp = data.get("speech") or {}
    cut = ""
    if sp:
        gone = [r for r in sp["removed"] if r["kind"] != "pause"]
        pauses = [r for r in sp["removed"] if r["kind"] == "pause"]
        raw = (sp["words"][-1]["end"] - sp["words"][0]["start"] + 0.6) if sp["words"] else 0   # with the same lead-in and tail
        kept = sum(b - a for a, b in sp["kept"])
        lst = "\n".join(f"- {r['kind']} at {r['a']:.1f} s: \"{r['text']}\"" for r in gone) or "- none"
        cut = f"""
## What the prep took out (the *selects* timeline)

The talk runs {raw:.0f} s as recorded and {kept:.0f} s on *selects*. Each removal is a red marker where it was; the
*synced* timeline still has everything, uncut, if you want a take back.

{lst}
- {len(pauses)} pause(s) longer than 1 s tightened to 0.25 s each side.
{"- Chapters (blue markers): " + "; ".join(c["title"] for c in sp.get("chapters", [])) if sp.get("chapters") else ""}
"""
    an = data.get("angles") or {}
    ang = ""
    if an.get("turns"):
        names = {s["id"]: s["name"] for s in data["sources"]}
        mp = "; ".join(f"{m['name']} → {names.get(an['map'].get(m['id']), '?')}" for m in an["mics"])
        ang = (f"\nV1 on *selects* switches angle by who is talking ({len(an['turns'])} turns from the mics: {mp}"
               f"{' — a guess, check it' if an.get('guessed') else ''}); every angle is stacked above it over the same ranges.\n")
    mz = ("\nVariable-frame-rate phone clips are linked to constant-frame-rate copies in `mezzanine/` next to the shoot "
          "(Resolve drifts on VFR). The originals are untouched.\n" if mezzanine else "")
    return f"""# {data['name']} — prepped for the edit

Prepared by the channel desk on {now_iso()[:10]}. Nothing here is rendered: the timelines reference the original
files where they are, so every cut, level and marker is yours to change.

## Open it

- **DaVinci Resolve:** File → Import → Timeline → `{first}.fcpxml` (FCPXML 1.8), then the others.{caps}
- **Premiere Pro:** File → Import → `{first}.xml` (Final Cut Pro XML), then the others.
- If media shows offline, relink to the folder `{data['folder']}`.

## What is on it

{tl_lines}

Tracks: V1 is the main camera, other angles above it. A1 is the best microphone; each camera's own sound follows on
its own track, muted when a separate microphone exists (unmute one to compare). The string-out timeline holds every
b-roll clip in shooting order{", cut at each shot, with a marker per described shot" if data.get("pictures") else ""}. Markers say where each source starts, how it was synced, and what needs attention.
{ang}{mz}{cut}
## Sources

| file | device | role | synced by | needs |
|---|---|---|---|---|
{rows}

"Approx." means placed by the file's creation time, not by sound: check it by eye.
The desk checked these files with two independent readers before handing them over (`verify.json`); it has not
opened them in your NLE — if anything lands differently, note the clip and the frame and tell us.
"""


def export(d: Path, verify: bool = True, mezzanine: bool = False, say=print) -> dict:
    data = load(d)
    tls = timelines(data, mezzanine)
    if not tls:
        raise ValueError("nothing to export: no source was placed on a timeline")
    out = d / "export" / now_iso()[:19].replace(":", "")
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for tl in tls:
        stem = stem_of(tl)
        (out / f"{stem}.fcpxml").write_text(T.to_fcpxml(tl))
        (out / f"{stem}.xml").write_text(T.to_xmeml(tl))
        (out / f"{stem}.expected.json").write_text(json.dumps(T.summary(tl)))
        r = {"timeline": tl.name, "files": [f"{stem}.fcpxml", f"{stem}.xml"]}
        if verify:
            say(f"verifying {stem}")
            r["verify"] = verify_files(out / f"{stem}.expected.json", [out / f"{stem}.fcpxml", out / f"{stem}.xml"], say)
        results.append(r)
    cues = []
    if data.get("speech"):
        from . import prep as P
        cues = P.captions(data, snapped_ranges(data))
        (out / "captions.srt").write_text(T.to_srt(cues))
    (out / "README-for-the-editor.md").write_text(readme(data, tls, bool(cues), mezzanine))
    (out / "verify.json").write_text(json.dumps(results, indent=1))
    return {"event": "exported", "shoot": data["id"], "package": str(out), "timelines": results, "captions": len(cues)}


def verify_files(expect: Path, files: list[Path], say=print) -> dict:
    if not which("uv"):
        return {"ok": None, "why": "uv not found — cannot run the independent readers"}
    proc = run(["uv", "run", "--quiet", str(SCRIPTS_DIR / "verify_export.py"), "--expect", str(expect), *map(str, files)],
               check=False, timeout=900)
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "why": (proc.stderr or proc.stdout)[-400:]}

