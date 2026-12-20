"""Stage 1 — ingest: download, proxy, transcript, signals, waveform, shots.

Mechanical and idempotent: every step checks for its own output first, so a
re-run after a failure picks up where it stopped. Progress goes through a
callback so the same code drives both the CLI and the UI's progress screen.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Callable

from . import transcript as T
from .workspace import (
    DEFAULT_ROOT, MIN_FREE_GB, SCRIPTS_DIR, Workspace, free_gb, human_duration, probe_video,
    require_binary, run, video_id_from_url, which,
)

Progress = Callable[[str, str], None]  # (step, message)

INFO_KEYS = (
    "id", "title", "description", "channel", "channel_id", "uploader", "upload_date",
    "duration", "webpage_url", "chapters", "tags", "view_count", "like_count",
    "comment_count", "language", "heatmap", "width", "height", "fps",
)
PLAYER_CLIENTS = (None, "android", "ios", "web_safari")
MAX_COMMENTS = 500
PROXY_HEIGHT = 720


def _noop(step: str, msg: str) -> None:
    print(f"[{step}] {msg}", flush=True)


# -------- probe --------------------------------------------------------------


def dump_info(url: str, player_client: str | None = None) -> dict:
    cmd = ["yt-dlp", "--skip-download", "--dump-json", "--no-warnings", "--no-playlist"]
    if player_client:
        cmd += ["--extractor-args", f"youtube:player_client={player_client}"]
    cmd.append(url)
    proc = run(cmd, check=False, timeout=120)
    if proc.returncode != 0 or not proc.stdout.strip():
        return {}
    return json.loads(proc.stdout.splitlines()[0])


def probe(url: str) -> tuple[dict, str | None]:
    """Metadata only. Walks yt-dlp player clients on a bot-wall."""
    require_binary("yt-dlp")
    for client in PLAYER_CLIENTS:
        info = dump_info(url, client)
        if info:
            return info, client
    raise RuntimeError(
        "yt-dlp could not read this video with any player client. It may be private, "
        "age-gated, region-locked, or behind a bot-wall. If you can watch it signed in, "
        "export browser cookies (yt-dlp --cookies-from-browser chrome) and retry."
    )


def slim_info(info: dict) -> dict:
    out = {k: info[k] for k in INFO_KEYS if k in info and info[k] is not None}
    auto = info.get("automatic_captions") or {}
    manual = info.get("subtitles") or {}
    out["auto_caption_langs"] = sorted(auto.keys())[:40]
    out["manual_caption_langs"] = sorted(manual.keys())[:40]
    return out


def caption_lang(info: dict, preferred: str | None) -> tuple[str | None, str | None]:
    """(lang, kind) where kind is 'manual' or 'auto'. Manual subs win when present."""
    manual = info.get("manual_caption_langs") or list((info.get("subtitles") or {}).keys())
    auto = info.get("auto_caption_langs") or list((info.get("automatic_captions") or {}).keys())
    wants = [preferred] if preferred and preferred != "auto" else []
    wants += [info.get("language") or "", "en", "en-US", "en-GB", "hi"]
    wants = [w for w in wants if w]
    # Auto captions carry a per-word offset; manual ones are whole cues, so auto
    # wins for timing even though manual text is cleaner.
    for lang in wants:
        for pool, kind in ((auto, "auto"), (manual, "manual")):
            if lang in pool:
                return lang, kind
            # yt-dlp lists 'en-orig' for the original-language auto track
            for cand in pool:
                if cand.startswith(lang + "-"):
                    return cand, kind
    if auto:
        return auto[0], "auto"
    return None, None


# -------- download -----------------------------------------------------------


def download_video(url: str, ws: Workspace, client: str | None, max_height: int, progress: Progress) -> Path:
    if ws.video.exists():
        progress("download", f"cached: {ws.video.name}")
        return ws.video
    fmt = f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/bv*[height<={max_height}]+ba/b[height<={max_height}]/b"
    cmd = ["yt-dlp", "-f", fmt, "--merge-output-format", "mp4", "--no-playlist", "--no-warnings",
           "--sleep-requests", "1", "--newline", "-o", str(ws.source / "video.%(ext)s")]
    if client:
        cmd += ["--extractor-args", f"youtube:player_client={client}"]
    cmd.append(url)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    last = ""
    assert proc.stdout
    for line in proc.stdout:
        line = line.strip()
        if "[download]" in line and "%" in line:
            m = re.search(r"(\d+(?:\.\d+)?)%.*?of\s+~?\s*([\d.]+\w+)", line)
            if m and m.group(0) != last:
                last = m.group(0)
                progress("download", f"{m.group(1)}% of {m.group(2)}")
        elif line:
            ws.log("download.log", line)
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("yt-dlp download failed — see logs/download.log")
    produced = [p for p in ws.source.glob("video.*") if p.suffix not in (".json", ".part")]
    if not produced:
        raise RuntimeError("yt-dlp reported success but wrote no video file")
    src = produced[0]
    if src.suffix != ".mp4":
        # Remux, not re-encode: the container is the only thing wrong.
        run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-c", "copy", "-movflags", "+faststart", str(ws.video)])
        src.unlink()
    return ws.video


def download_captions(url: str, dest_dir: Path, info: dict, client: str | None, preferred: str | None,
                      progress: Progress, log: Callable[[str], None] | None = None) -> tuple[Path | None, str | None, str | None]:
    """Fetch the json3 caption track into `dest_dir/subs.<lang>.json3`. Cached."""
    lang, kind = caption_lang(info, preferred)
    if not lang:
        progress("captions", "no YouTube captions available")
        return None, None, None
    existing = sorted(dest_dir.glob("subs.*.json3"))
    if existing:
        progress("captions", f"cached: {existing[0].name}")
        return existing[0], lang, kind
    flag = "--write-subs" if kind == "manual" else "--write-auto-subs"
    cmd = ["yt-dlp", "--skip-download", flag, "--sub-lang", lang, "--sub-format", "json3",
           "--no-warnings", "--no-playlist", "-o", str(dest_dir / "subs.%(ext)s")]
    if client:
        cmd += ["--extractor-args", f"youtube:player_client={client}"]
    cmd.append(url)
    found: list[Path] = []
    # YouTube's caption endpoint rate-limits aggressively (429). Back off and retry;
    # the whole run depends on this file when there is no transcription key.
    for attempt, wait in enumerate((0, 20, 40)):
        if wait:
            progress("captions", f"rate-limited by YouTube (429) — retrying in {wait}s")
            time.sleep(wait)
        proc = run(cmd, check=False, timeout=300)
        if log:
            log((proc.stdout + proc.stderr)[-2000:])
        found = sorted(dest_dir.glob("subs.*.json3"))
        if found:
            break
        if "429" not in proc.stdout + proc.stderr:
            break
    if not found:
        progress("captions", f"caption download failed for {lang} (rate-limited?)")
        return None, None, None
    progress("captions", f"{kind} captions [{lang}] → {found[0].name}")
    return found[0], lang, kind


def download_comments(url: str, dest_dir: Path, client: str | None, progress: Progress,
                      max_comments: int = MAX_COMMENTS) -> Path | None:
    """Top comments (with replies folded in) → `dest_dir/comments.json`. Cached.

    Keeps the whole yt-dlp comment object slimmed to what the DB stores.
    """
    dest = dest_dir / "comments.json"
    if dest.exists():
        progress("comments", "cached")
        return dest
    cmd = ["yt-dlp", "--skip-download", "--write-comments", "--no-warnings", "--no-playlist",
           "--extractor-args", f"youtube:max_comments={max_comments},all,{max_comments},0;comment_sort=top"
           + (f";player_client={client}" if client else ""),
           "--dump-single-json", url]
    try:
        proc = run(cmd, check=False, timeout=240)
    except subprocess.TimeoutExpired:
        progress("comments", "timed out — skipping")
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        progress("comments", "unavailable — skipping")
        return None
    try:
        data = json.loads(proc.stdout.splitlines()[0])
    except json.JSONDecodeError:
        return None
    comments = [slim_comment(c) for c in (data.get("comments") or []) if c.get("text")]
    dest.write_text(json.dumps(comments, ensure_ascii=False))
    progress("comments", f"{len(comments)} comments")
    return dest


def slim_comment(c: dict) -> dict:
    parent = c.get("parent")
    return {"id": str(c.get("id") or ""), "parent": None if parent in (None, "root") else str(parent),
            "author": c.get("author"), "author_id": c.get("author_id"),
            "author_is_uploader": bool(c.get("author_is_uploader")),
            "text": c.get("text", ""), "like_count": int(c.get("like_count") or 0),
            "timestamp": c.get("timestamp"), "time_text": c.get("_time_text"),
            "is_pinned": bool(c.get("is_pinned")), "is_favorited": bool(c.get("is_favorited"))}


def comment_likes(c: dict) -> int:
    return int(c.get("like_count", c.get("likes", 0)) or 0)


# -------- proxy --------------------------------------------------------------


def make_proxy(ws: Workspace, probe_info: dict, progress: Progress) -> Path:
    if ws.proxy.exists():
        progress("proxy", "cached")
        return ws.proxy
    if probe_info["height"] <= PROXY_HEIGHT and probe_info["codec"] == "h264":
        progress("proxy", "source is already ≤720p h264 — linking")
        try:
            ws.proxy.symlink_to(ws.video.name)
        except OSError:
            shutil.copy(ws.video, ws.proxy)
        return ws.proxy
    progress("proxy", f"encoding {PROXY_HEIGHT}p review proxy")
    vf = f"scale=-2:{PROXY_HEIGHT}"
    from .workspace import is_hdr
    if is_hdr(probe_info):
        vf = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
              "zscale=t=bt709:m=bt709:r=tv,format=yuv420p," + vf)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(ws.video), "-vf", vf,
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
           "-g", "30", "-keyint_min", "30",
           "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(ws.proxy)]
    proc = run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError("proxy encode failed: " + proc.stderr[-800:])
    return ws.proxy


# -------- waveform + energy --------------------------------------------------


def waveform(ws: Workspace, progress: Progress, per_second: int = 50) -> dict:
    dest = ws.analysis / "waveform.json"
    if dest.exists():
        progress("waveform", "cached")
        return json.loads(dest.read_text())
    progress("waveform", "decoding audio envelope")
    rate = 8000
    nsamples = rate // per_second
    # astats per window, printed by ametadata: no samples cross into Python.
    af = (f"aresample={rate},asetnsamples=n={nsamples}:p=0,"
          f"astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-")
    cmd = ["ffmpeg", "-v", "error", "-i", str(ws.proxy), "-vn", "-ac", "1", "-af", af, "-f", "null", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("audio decode failed: " + proc.stderr[-400:])
    peaks: list[float] = []
    for m in re.finditer(r"RMS_level=(-?[\d.]+|-inf)", proc.stdout):
        v = m.group(1)
        db = -100.0 if v == "-inf" else float(v)
        peaks.append(10 ** (db / 20.0))
    mx = max(peaks) if peaks else 1.0
    peaks = [round(p / mx, 3) if mx else 0.0 for p in peaks]
    # 1-second energy for signals
    energy = []
    for i in range(0, len(peaks), per_second):
        seg = peaks[i:i + per_second]
        energy.append(round(sum(seg) / len(seg), 3) if seg else 0.0)
    data = {"per_second": per_second, "peaks": peaks, "energy_1s": energy}
    dest.write_text(json.dumps(data))
    return data


# -------- shots --------------------------------------------------------------


def shots(ws: Workspace, duration: float, progress: Progress, threshold: float = 0.25) -> dict:
    """Shot boundaries → analysis/shots.json. PySceneDetect (scripts/detect_scenes.py via uv) when available —
    adaptive, camera-motion tolerant; ffmpeg's `scdet` threshold as the fallback so the run never depends on it."""
    dest = ws.analysis / "shots.json"
    if dest.exists():
        progress("shots", "cached")
        return json.loads(dest.read_text())
    if which("uv") and os.environ.get("REEL_SHOTS", "pyscenedetect") != "ffmpeg":
        progress("shots", "detecting scene cuts (PySceneDetect; first run installs it, ~30 s)")
        cmd = ["uv", "run", "--quiet", str(SCRIPTS_DIR / "detect_scenes.py"), "--video", str(ws.proxy), "--out", str(dest), "--fades"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        if proc.returncode == 0 and dest.exists():
            data = json.loads(dest.read_text())
            progress("shots", f"{len(data['shots'])} shots (pyscenedetect/{data.get('detector')}, {data.get('seconds')}s)")
            return data
        progress("shots", "PySceneDetect failed — falling back to ffmpeg scdet: " + (proc.stderr or "")[-200:].replace("\n", " "))
    progress("shots", "detecting scene cuts (ffmpeg scdet)")
    cmd = ["ffmpeg", "-v", "info", "-i", str(ws.proxy),
           "-vf", f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    cuts = [0.0]
    for m in re.finditer(r"pts_time:\s*([\d.]+)", proc.stderr):
        t = float(m.group(1))
        if t - cuts[-1] >= 0.5:
            cuts.append(round(t, 3))
    items = []
    for i, s in enumerate(cuts):
        e = cuts[i + 1] if i + 1 < len(cuts) else duration
        items.append({"id": f"s{i + 1:03d}", "start": s, "end": round(e, 3)})
    data = {"method": "ffmpeg-scdet", "threshold": threshold, "shots": items}
    dest.write_text(json.dumps(data))
    progress("shots", f"{len(items)} shots")
    return data


# -------- signals ------------------------------------------------------------

TS_RE = re.compile(r"(?<!\d)(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?!\d)")


def comment_moments(comments: list[dict], duration: float, top: int = 30) -> list[dict]:
    """Timestamps viewers wrote in comments, binned to 10 s and weighted by likes."""
    bins: Counter = Counter()
    example: dict[int, str] = {}
    for c in comments:
        for m in TS_RE.finditer(c.get("text") or ""):
            h, mm, ss = m.groups()
            t = int(h or 0) * 3600 + int(mm) * 60 + int(ss)
            if 0 < t < duration:
                b = t // 10
                bins[b] += 1 + min(3, comment_likes(c) // 50)
                example.setdefault(b, c["text"])
    return [{"t": b * 10, "count": n, "example": example.get(b, "")[:200]} for b, n in bins.most_common(top)]


def heatmap_peaks(info: dict) -> tuple[list[dict], list[dict]]:
    heat = info.get("heatmap") or []
    heat_norm = [{"start": float(h["start_time"]), "end": float(h["end_time"]), "value": float(h["value"])}
                 for h in heat if "start_time" in h]
    peaks = []
    if heat_norm:
        vals = [h["value"] for h in heat_norm]
        mean = sum(vals) / len(vals)
        for i, h in enumerate(heat_norm):
            prev_v = heat_norm[i - 1]["value"] if i > 0 else -1
            next_v = heat_norm[i + 1]["value"] if i + 1 < len(heat_norm) else -1
            if h["value"] >= prev_v and h["value"] >= next_v and h["value"] > mean * 1.15 and h["start"] > 3:
                peaks.append(h)
        peaks.sort(key=lambda h: -h["value"])
    return heat_norm, peaks


def signals_data(info: dict, comments: list[dict], wave: dict | None = None) -> dict:
    duration = float(info.get("duration") or 0)
    heat_norm, peaks = heatmap_peaks(info)
    moments = comment_moments(comments, duration)
    energy = (wave or {}).get("energy_1s") or []
    loud: list[dict] = []
    if energy:
        mean = sum(energy) / len(energy)
        loud = sorted(({"t": i, "value": round(e, 3)} for i, e in enumerate(energy) if e > mean * 1.6),
                      key=lambda x: -x["value"])[:40]
    return {"duration": duration, "heatmap": heat_norm, "heatmap_peaks": peaks[:20],
            "chapters": info.get("chapters") or [], "comment_moments": moments, "loud_moments": loud}


def load_comments(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return []


def signals(ws: Workspace, info: dict, wave: dict, progress: Progress) -> dict:
    dest = ws.analysis / "signals.json"
    data = signals_data(info, load_comments(ws.source / "comments.json"), wave)
    dest.write_text(json.dumps(data, ensure_ascii=False))
    progress("signals", f"{len(data['heatmap_peaks'])} replay peaks · {len(data['comment_moments'])} commented moments · "
                        f"{len(data['loud_moments'])} loud moments")
    return data


# -------- transcript ---------------------------------------------------------


def transcript(ws: Workspace, info: dict, subs_path: Path | None, lang: str | None, kind: str | None,
               provider_pref: str, progress: Progress) -> dict:
    if ws.words.exists():
        data = json.loads(ws.words.read_text())
        if not (provider_pref == "elevenlabs" and data.get("provider") != "elevenlabs" and T.scribe_available()):
            progress("transcript", f"cached: {len(data.get('words', []))} words ({data.get('provider')})")
            return data

    if provider_pref == "elevenlabs" and not T.scribe_available():
        raise RuntimeError("provider=elevenlabs needs ELEVENLABS_API_KEY")
    use_scribe = provider_pref == "elevenlabs"        # paid, and it uploads audio, so never on "auto"
    if use_scribe:
        dur = float(info.get("duration") or 0)
        progress("transcript", f"ElevenLabs Scribe on the full video (~${T.scribe_cost_estimate(dur):.2f})")
        with T.tempdir() as tmp:
            audio = Path(tmp) / "audio.flac"
            T.extract_audio(ws.video, audio)
            resp = T.scribe(audio, None if lang in (None, "auto") else lang)
        words = T.words_from_scribe(resp)
        data = T.word_json("elevenlabs", resp.get("language_code"), words, model=T.SCRIBE_MODEL)
        ws.log("api_usage.md", f"elevenlabs scribe full-video {dur:.0f}s")
    elif subs_path and provider_pref != "local":
        words = T.words_from_json3(subs_path)
        translated = T.looks_translated(info, lang)
        data = T.word_json("youtube", lang, words, caption_kind=kind, translated=translated,
                           spoken_language=info.get("language"))
        progress("transcript", f"{len(words)} words from YouTube {kind} captions [{lang}]")
        if translated:
            progress("transcript", f"NOTE: the video is spoken in '{info.get('language')}' but the caption track is "
                                   f"'{lang}' (auto-translated). Segment edges are exact, word edges are approximate. "
                                   f"For native-script captions use --provider local, or --provider elevenlabs (paid).")
    elif which("uv"):
        listed = bool(info.get("auto_caption_langs") or info.get("manual_caption_langs"))
        why = ("YouTube captions could not be downloaded (rate-limited)" if listed and provider_pref != "local"
               else "no YouTube captions" if provider_pref != "local" else "provider=local")
        data = local_whisper(ws, lang, why, progress)
    else:
        listed = bool(info.get("auto_caption_langs") or info.get("manual_caption_langs"))
        raise RuntimeError(
            ("YouTube captions exist but could not be downloaded (rate-limited?) — retry in a few minutes"
             if listed else "the video has no YouTube captions")
            + ", and uv is missing so local Whisper cannot run. "
              "Install uv (https://astral.sh/uv), or use --provider elevenlabs (paid); the download is cached."
        )
    if not data["words"]:
        raise RuntimeError("transcript is empty")
    ws.write_json(ws.words, data)
    return data


def local_whisper(ws: Workspace, lang: str | None, why: str, progress: Progress) -> dict:
    """faster-whisper via uv. Slow-ish (a few minutes for a 20-minute video) but needs nothing."""
    dur = float((ws.stage("download").get("probe") or {}).get("duration") or 0)
    progress("transcript", f"{why} — running local Whisper (small). ~{max(1, int(dur / 60 / 5))}-{max(2, int(dur / 60 / 3))} min; "
                           f"first run downloads the model")
    with T.tempdir() as tmp:
        audio = Path(tmp) / "audio.flac"
        T.extract_audio(ws.video, audio)
        out = Path(tmp) / "words.json"
        cmd = ["uv", "run", "--quiet", str(SCRIPTS_DIR / "transcribe_local.py"), "--audio", str(audio), "--out", str(out)]
        if lang and lang != "auto":
            cmd += ["--language", lang.split("-")[0]]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert proc.stdout
        for line in proc.stdout:
            if line.strip():
                progress("transcript", line.strip())
        proc.wait()
        if proc.returncode != 0 or not out.exists():
            err = proc.stderr.read()[-1500:] if proc.stderr else ""
            ws.log("errors.log", "transcribe_local.py failed:\n" + err)
            raise RuntimeError("local Whisper failed — see logs/errors.log")
        data = json.loads(out.read_text())
    return data


# -------- orchestration ------------------------------------------------------


def ingest(url: str, root: Path = DEFAULT_ROOT, *, count: int = 5, context: str = "",
           language: str | None = None, aspect: str = "9x16", provider: str = "auto",
           max_height: int = 1080, progress: Progress = _noop, workspace: Workspace | None = None) -> Workspace:
    require_binary("yt-dlp")
    require_binary("ffmpeg")
    require_binary("ffprobe")
    if free_gb(root if root.exists() else root.parent) < MIN_FREE_GB:
        raise RuntimeError(f"less than {MIN_FREE_GB:.0f} GiB free — clear space before downloading")

    progress("probe", "reading video metadata")
    info_full, client = probe(url)
    info = slim_info(info_full)
    vid = info.get("id") or video_id_from_url(url) or "video"
    ws = workspace or Workspace(root / f"shorts-{vid}")
    ws.create()
    ws.write_json(ws.info, info)
    ws.set_inputs(url=url, count=count, context=context, language=language, aspect=aspect, provider=provider)
    ws.set_phase("ingesting")
    progress("probe", f"{info.get('title')} · {human_duration(float(info.get('duration') or 0))}")

    try:
        download_video(url, ws, client, max_height, progress)
        pv = probe_video(ws.video)
        if not pv["has_audio"]:
            raise RuntimeError("downloaded video has no audio stream")
        ws.mark_stage("download", status="ok", probe=pv, player_client=client)

        subs, lang, kind = download_captions(url, ws.source, info, client, language, progress,
                                             log=lambda t: ws.log("download.log", t))
        download_comments(url, ws.source, client, progress)
        make_proxy(ws, pv, progress)
        pp = probe_video(ws.proxy)
        ws.mark_stage("proxy", status="ok", probe=pp)

        wave = waveform(ws, progress)
        sh = shots(ws, pv["duration"], progress)
        sig = signals(ws, info, wave, progress)
        tr = transcript(ws, info, subs, lang, kind, provider, progress)
        ws.packed.write_text(T.pack_markdown(info, tr["words"], tr["provider"], sig,
                                             translated=tr.get("language") if tr.get("translated") else None))
        ws.mark_stage("transcript", status="ok", provider=tr["provider"], words=len(tr["words"]),
                      language=tr.get("language"))
        ws.mark_stage("analysis", status="ok", shots=len(sh["shots"]), heatmap=bool(sig["heatmap"]))
        ws.set_phase("ingested")
        progress("done", f"workspace ready: {ws.path}")
    except Exception as exc:
        ws.log("errors.log", f"ingest: {exc}")
        s = ws.state()
        s["phase"] = "new"
        s["error"] = str(exc)
        ws.save_state(s)
        raise
    return ws
