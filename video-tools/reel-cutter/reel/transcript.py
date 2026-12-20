"""Transcripts: word-level timing from whichever source is available.

Providers, in order of preference:

    elevenlabs  Scribe, word timestamps + diarization. Needs ELEVENLABS_API_KEY.
    youtube     the auto-generated captions yt-dlp fetches as json3. Free, and
                every word carries an offset, so cuts still land on word edges.
                No punctuation and no speakers, but it costs nothing.

Everything is normalised to the common word schema:

    {"provider": "youtube", "language": "en", "words": [
        {"w": "Hello", "start": 0.00, "end": 0.42, "speaker": null, "conf": null}]}

Times are seconds into the source video.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

PHRASE_GAP = 0.5          # silence that ends a phrase in packed.md
PHRASE_MAX_SECONDS = 10.0  # auto-subs have no punctuation, so also cap by length
MAX_WORD_SECONDS = 0.45    # see words_from_json3
SENTENCE_GAP = 0.35       # a pause this long is treated as a sentence edge
SENTENCE_END = ".!?।॥"     # Latin + the Devanagari danda / double danda


# -------- youtube json3 ------------------------------------------------------


def words_from_json3(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text())
    words: list[dict[str, Any]] = []
    for ev in data.get("events", []):
        segs = ev.get("segs")
        if not segs:
            continue
        t0 = float(ev.get("tStartMs", 0)) / 1000.0
        dur = float(ev.get("dDurationMs", 0)) / 1000.0
        ev_end = t0 + dur if dur > 0 else None
        starts: list[tuple[float, str]] = []
        for seg in segs:
            text = (seg.get("utf8") or "").strip()
            if not text or text == "\n":
                continue
            starts.append((t0 + float(seg.get("tOffsetMs", 0)) / 1000.0, text))
        # Manual captions are one multi-word cue per event with no per-word offsets:
        # spread the words evenly across the cue. Coarser, but still never mid-word.
        if len(starts) == 1 and len(starts[0][1].split()) > 1 and dur > 0:
            toks = starts[0][1].split()
            step = dur / len(toks)
            starts = [(t0 + i * step, tok) for i, tok in enumerate(toks)]
        for i, (s, text) in enumerate(starts):
            if i + 1 < len(starts):
                e = starts[i + 1][0]
            else:
                e = ev_end if ev_end is not None else s + 0.4
            # YouTube gives starts only. Running each word up to the next start
            # would erase every pause, so cap the duration: a spoken word rarely
            # lasts longer than this, and what is left over is silence.
            e = min(e, s + MAX_WORD_SECONDS)
            e = max(e, s + 0.05)
            w = {"w": text, "start": round(s, 3), "end": round(e, 3), "speaker": None, "conf": None}
            if i == 0:
                w["evt"] = True   # first word of a caption event: a boundary YouTube itself chose
            words.append(w)
    # Auto-subs occasionally repeat a word across two events; drop exact dupes.
    deduped: list[dict[str, Any]] = []
    for w in words:
        if deduped and deduped[-1]["w"] == w["w"] and abs(deduped[-1]["start"] - w["start"]) < 0.05:
            continue
        deduped.append(w)
    deduped.sort(key=lambda w: w["start"])
    # Ends must not overrun the next word's start.
    for a, b in zip(deduped, deduped[1:]):
        if a["end"] > b["start"]:
            a["end"] = round(max(a["start"] + 0.05, b["start"]), 3)
    return deduped


# -------- elevenlabs scribe --------------------------------------------------

SCRIBE_URL = "https://api.elevenlabs.io/v1/speech-to-text"
SCRIBE_MODEL = "scribe_v1"
# Public list price for Scribe, USD per hour of audio, used only for the estimate shown
# before anything is sent. Check the pricing page if this looks stale.
SCRIBE_USD_PER_HOUR = 0.40


def extract_audio(video: Path, dest: Path, start: float | None = None, end: float | None = None) -> None:
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(video)]
    if start is not None and end is not None:
        cmd += ["-t", f"{end - start:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", "16000", "-c:a", "flac", "-compression_level", "5", str(dest)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _multipart(fields: dict[str, str], file_path: Path) -> tuple[bytes, str]:
    boundary = f"----reel{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for k, v in fields.items():
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    ctype = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{file_path.name}\"\r\n"
        f"Content-Type: {ctype}\r\n\r\n".encode()
    )
    parts.append(file_path.read_bytes())
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def scribe(audio: Path, language: str | None = None, keyterms: list[str] | None = None) -> dict:
    key = os.environ.get("ELEVENLABS_API_KEY", "")
    if not key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set")
    fields = {"model_id": SCRIBE_MODEL, "diarize": "true", "tag_audio_events": "false",
              "timestamps_granularity": "word"}
    if language and language != "auto":
        fields["language_code"] = language
    body, ctype = _multipart(fields, audio)
    req = urllib.request.Request(SCRIBE_URL, data=body, method="POST",
                                 headers={"xi-api-key": key, "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=1800) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:400].decode("utf-8", "replace")
        raise RuntimeError(f"Scribe returned HTTP {exc.code}: {detail}") from None


def _speaker(raw: str | None) -> str | None:
    """Scribe's `speaker_0` → `S0`, the label the framing code and the page use."""
    m = re.fullmatch(r"speaker_(\d+)", raw or "")
    return f"S{m.group(1)}" if m else raw


def words_from_scribe(resp: dict, offset: float = 0.0) -> list[dict[str, Any]]:
    out = []
    for w in resp.get("words", []):
        if w.get("type") != "word":
            continue
        text = (w.get("text") or "").strip()
        if not text or w.get("start") is None or w.get("end") is None:
            continue
        out.append({"w": text, "start": round(float(w["start"]) + offset, 3),
                    "end": round(float(w["end"]) + offset, 3),
                    "speaker": _speaker(w.get("speaker_id")), "conf": w.get("logprob")})
    return out


def scribe_available() -> bool:
    return bool(os.environ.get("ELEVENLABS_API_KEY"))


# -------- packing ------------------------------------------------------------


def phrases(words: list[dict], gap: float = PHRASE_GAP, max_len: float = PHRASE_MAX_SECONDS) -> list[dict]:
    out: list[dict] = []
    cur: list[dict] = []

    def flush() -> None:
        if not cur:
            return
        text = " ".join(w["w"] for w in cur)
        text = re.sub(r"\s+([,.!?;:])", r"\1", text)
        out.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": text,
                    "speaker": cur[0].get("speaker")})

    for w in words:
        if cur:
            silence = w["start"] - cur[-1]["end"]
            span = w["end"] - cur[0]["start"]
            spk_change = w.get("speaker") and w.get("speaker") != cur[0].get("speaker")
            ends_sentence = cur[-1]["w"][-1:] in SENTENCE_END
            # a chunk-timed transcript has no real pauses, only `evt` marks at chunk/sentence starts
            if silence >= gap or spk_change or span > max_len or (ends_sentence and (silence >= 0.15 or w.get("evt"))):
                flush()
                cur = []
        cur.append(w)
    flush()
    return out


def pack_markdown(info: dict, words: list[dict], provider: str, signals: dict | None = None,
                  translated: str | None = None) -> str:
    lines: list[str] = []
    lines.append(f"# {info.get('title', 'Untitled')}")
    lines.append("")
    dur = float(info.get("duration") or 0)
    speakers = sorted({w.get("speaker") for w in words if w.get("speaker")})
    bits = [info.get("channel") or info.get("uploader"), f"{int(dur // 60)}m{int(dur % 60):02d}s",
            f"transcript: {provider}"]
    if len(speakers) > 1:
        bits.append(f"{len(speakers)} speakers")
    lines.append(" · ".join(b for b in bits if b))
    if info.get("webpage_url"):
        lines.append(f"<{info['webpage_url']}>")
    lines.append("")

    chapters = info.get("chapters") or []
    if chapters:
        lines.append("## Chapters")
        lines.append("")
        lines.append("Author-declared sections — strong priors for where a self-contained clip starts and ends.")
        lines.append("")
        for ch in chapters:
            s, e = float(ch.get("start_time") or 0), float(ch.get("end_time") or 0)
            lines.append(f"- `[{s:08.2f}-{e:08.2f}]` {ch.get('title', '')}")
        lines.append("")

    if signals:
        peaks = signals.get("heatmap_peaks") or []
        if peaks:
            lines.append("## Most-replayed peaks")
            lines.append("")
            lines.append("From YouTube's replay heatmap. Viewers rewatched these moments; strong candidates.")
            lines.append("")
            for p in peaks[:12]:
                lines.append(f"- `[{p['start']:08.2f}-{p['end']:08.2f}]` intensity {p['value']:.2f}")
            lines.append("")
        cm = signals.get("comment_moments") or []
        if cm:
            lines.append("## Moments viewers timestamped in comments")
            lines.append("")
            for c in cm[:12]:
                q = (c.get("example") or "").replace("\n", " ")[:120]
                lines.append(f"- `[{c['t']:08.2f}]` ×{c['count']} — \"{q}\"")
            lines.append("")

    lines.append("## Transcript")
    lines.append("")
    lines.append(
        f"Phrase-level. Each line breaks on a silence of {PHRASE_GAP}s or more, a speaker "
        f"change, or ~{PHRASE_MAX_SECONDS:.0f}s. Times are seconds into the source video and "
        f"land exactly on word boundaries, so you can quote them directly."
    )
    if provider == "youtube":
        lines.append("")
        lines.append("Source is YouTube auto-captions: no punctuation, occasional misheard names.")
    if translated:
        lines.append("")
        lines.append(f"**This is YouTube's auto-translated track** ({translated}); the video is spoken in "
                     f"`{info.get('language')}`. Line edges are real segment boundaries; word positions inside a "
                     f"line are interpolated. Prefer line edges for in/out points.")
    lines.append("")
    multi = len(speakers) > 1
    for p in phrases(words):
        who = f" **{p['speaker']}**" if multi and p.get("speaker") else ""
        lines.append(f"`[{p['start']:08.2f}-{p['end']:08.2f}]`{who} {p['text']}")
    lines.append("")
    return "\n".join(lines)


def sentence_edges(words: list[dict]) -> list[float]:
    """Times where a sentence plausibly starts: after punctuation or a pause."""
    edges = []
    for i, w in enumerate(words):
        if i == 0:
            edges.append(w["start"])
            continue
        prev = words[i - 1]
        if w["start"] - prev["end"] >= SENTENCE_GAP or prev["w"][-1:] in SENTENCE_END:
            edges.append(w["start"])
    return edges


def looks_translated(info: dict, caption_lang: str | None) -> bool:
    """True when the caption track's language differs from the video's spoken language.

    YouTube offers auto-translated tracks whose word offsets are evenly spaced
    inside each segment — segment edges are real, word edges are not.
    """
    spoken = (info.get("language") or "").split("-")[0].lower()
    cap = (caption_lang or "").split("-")[0].lower()
    return bool(spoken and cap and spoken != cap)


def word_json(provider: str, language: str | None, words: list[dict], **extra: Any) -> dict:
    return {"provider": provider, "language": language, "words": words, **extra}


def scribe_cost_estimate(seconds: float) -> float:
    return round(seconds / 3600.0 * SCRIBE_USD_PER_HOUR, 3)


def tempdir() -> tempfile.TemporaryDirectory:
    return tempfile.TemporaryDirectory(prefix="reel-")
