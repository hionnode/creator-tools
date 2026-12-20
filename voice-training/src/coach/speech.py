"""Speech analysis: audio → Sarvam verbatim transcript + acoustic measures.

Sarvam (saaras:v3, mode=verbatim) keeps fillers ("um", "uh", "basically") but returns one timestamp per chunk, not per
word. So timing comes from the audio: loudness finds the speech runs and the pauses between them, the transcript is
requested per ≤25 s chunk cut at pauses, and each chunk's words are spread over its runs by duration. Word edges are
estimates (`timestamps: "estimated"`); runs, pauses, pitch and loudness are measured.

Runs under `uv run` (numpy, parselmouth, sarvamai).
"""

from __future__ import annotations

import concurrent.futures as cf
import math
import re
import subprocess
import tempfile
import wave
from pathlib import Path

from . import config
from . import textmetrics as tm

PAUSE_S = 0.25          # a silence at least this long is a pause
LONG_PAUSE_S = 1.0
CHUNK_S = 25.0          # Sarvam's sync API takes ≤30 s
MODEL, MODE = "saaras:v3", "verbatim"

FILLERS_EN = ["um", "umm", "uh", "uhh", "erm", "er", "ah", "hmm", "basically", "actually", "literally", "you know",
              "i mean", "kind of", "sort of"]
FILLERS_HI = ["matlab", "yaani", "toh", "accha", "acha", "haan", "bas"]


def to_wav(src: Path, dst: Path) -> Path:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "16000", str(dst)],
                   check=True)
    return dst


# ---------------------------------------------------------------- acoustics

def _acoustics(wav: Path) -> dict:
    import numpy as np
    import parselmouth

    snd = parselmouth.Sound(str(wav))
    dur = snd.get_total_duration()
    inten = snd.to_intensity(minimum_pitch=75, time_step=0.01)
    it = np.array([inten.get_time_from_frame_number(i + 1) for i in range(inten.get_number_of_frames())])
    iv = inten.values[0]
    pitch = snd.to_pitch(time_step=0.01, pitch_floor=65, pitch_ceiling=600)
    pt = pitch.xs()
    pv = pitch.selected_array["frequency"]
    return {"snd": snd, "dur": dur, "it": it, "iv": iv, "pt": pt, "pv": pv}


def speech_runs(it, iv) -> list[tuple[float, float]]:
    """Speech runs from the intensity track: frames above max(noise floor + 10 dB, peak − 30 dB)."""
    import numpy as np
    if len(iv) == 0:
        return []
    floor = float(np.percentile(iv, 10))
    thr = max(floor + 10, float(np.max(iv)) - 30)
    on = iv > thr
    runs, start = [], None
    for t, v in zip(it, on):
        if v and start is None:
            start = t
        elif not v and start is not None:
            runs.append([start, t])
            start = None
    if start is not None:
        runs.append([start, float(it[-1])])
    merged: list[list[float]] = []
    for r in runs:
        if merged and r[0] - merged[-1][1] < PAUSE_S:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [(round(a, 3), round(b, 3)) for a, b in merged if b - a >= 0.12]


def _chunks(runs: list[tuple[float, float]]) -> list[list[int]]:
    """Group run indices into chunks ≤ CHUNK_S, cutting only at pauses."""
    out, cur = [], []
    for i, (a, b) in enumerate(runs):
        if cur and b - runs[cur[0]][0] > CHUNK_S:
            out.append(cur)
            cur = []
        cur.append(i)
    if cur:
        out.append(cur)
    return out


def _write_slice(snd, a: float, b: float, path: Path) -> None:
    import numpy as np
    part = snd.extract_part(from_time=max(0, a - 0.1), to_time=min(snd.get_total_duration(), b + 0.15))
    data = (np.clip(part.values[0], -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(part.sampling_frequency))
        w.writeframes(data.tobytes())


def _sarvam(path: Path, language: str) -> str:
    from sarvamai import SarvamAI
    key = config.sarvam_key()
    if not key:
        raise RuntimeError("SARVAM_API_KEY missing (environment or .env)")
    client = SarvamAI(api_subscription_key=key)
    with open(path, "rb") as f:
        r = client.speech_to_text.transcribe(file=f, model=MODEL, mode=MODE, language_code=language)
    d = r.dict() if hasattr(r, "dict") else dict(r)
    return (d.get("transcript") or "").strip()


def transcribe(ac: dict, runs: list[tuple[float, float]], language: str) -> dict:
    """Transcribe chunk by chunk (in parallel) and spread each chunk's words over its runs."""
    groups = _chunks(runs)
    texts: list[str] = [""] * len(groups)
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for gi, g in enumerate(groups):
            p = Path(d) / f"c{gi}.wav"
            _write_slice(ac["snd"], runs[g[0]][0], runs[g[-1]][1], p)
            paths.append(p)
        with cf.ThreadPoolExecutor(max_workers=4) as ex:
            for gi, txt in zip(range(len(groups)), ex.map(lambda p: _sarvam(p, language), paths)):
                texts[gi] = txt
    words: list[dict] = []
    chunks = []
    for g, txt in zip(groups, texts):
        toks = txt.split()
        chunks.append({"start": runs[g[0]][0], "end": runs[g[-1]][1], "text": txt})
        if not toks:
            continue
        durs = [runs[i][1] - runs[i][0] for i in g]
        total = sum(durs) or 1
        weights = [max(1, tm.syllables(t)) for t in toks]
        wsum = sum(weights)
        # assign tokens to runs in proportion to run duration, keeping order
        cum, ti = 0.0, 0
        for ri, i in enumerate(g):
            share = durs[ri] / total * wsum
            a, b = runs[i]
            take, acc = [], 0.0
            while ti < len(toks) and (acc + weights[ti] / 2 <= share or ri == len(g) - 1):
                take.append(ti)
                acc += weights[ti]
                ti += 1
            if not take:
                continue
            span = sum(weights[k] for k in take)
            t = a
            for k in take:
                d_ = (b - a) * weights[k] / span
                words.append({"w": toks[k], "start": round(t, 3), "end": round(t + d_, 3), "run": i})
                t += d_
            cum += share
    return {"text": " ".join(texts).strip(), "chunks": chunks, "words": words, "runs": runs,
            "provider": "sarvam", "model": MODEL, "mode": MODE, "timestamps": "estimated"}


# ---------------------------------------------------------------- measures

def _semitones(hz):
    import numpy as np
    return 12 * np.log2(np.asarray(hz) / 100.0)


def fillers(text: str) -> dict:
    low = " " + re.sub(r"[^\w\s']", " ", (text or "").lower()) + " "
    en = {f: len(re.findall(r"(?<=\s)" + re.escape(f) + r"(?=\s)", low)) for f in FILLERS_EN}
    # "like" only as a filler: set off by commas in the verbatim transcript
    en["like"] = len(re.findall(r",\s*like\s*,", (text or "").lower()))
    hi = {f: len(re.findall(r"(?<=\s)" + re.escape(f) + r"(?=\s)", low)) for f in FILLERS_HI}
    return {"en": {k: v for k, v in en.items() if v}, "hi": {k: v for k, v in hi.items() if v},
            "en_total": sum(en.values()), "hi_total": sum(hi.values())}


def wer(ref: str, hyp: str) -> float:
    r = [w for w in re.sub(r"[^\w\s']", " ", ref.lower()).split()]
    h = [w for w in re.sub(r"[^\w\s']", " ", hyp.lower()).split() if w not in ("um", "uh", "umm", "uhh", "er", "ah")]
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev = cur
    return round(d[len(h)] / max(1, len(r)), 3)


def measure(ac: dict, tr: dict | None, runs: list[tuple[float, float]]) -> dict:
    import numpy as np
    it, iv, pt, pv = ac["it"], ac["iv"], ac["pt"], ac["pv"]
    m: dict = {"duration_s": round(ac["dur"], 2)}
    if not runs:
        m["no_speech"] = True
        return m
    t0, t1 = runs[0][0], runs[-1][1]
    speech_s = sum(b - a for a, b in runs)
    pauses = [(runs[i][1], runs[i + 1][0]) for i in range(len(runs) - 1)]
    m.update({"speaking_span_s": round(t1 - t0, 2), "speech_s": round(speech_s, 2), "runs": len(runs),
              "pauses": len(pauses), "long_pauses": sum(1 for a, b in pauses if b - a >= LONG_PAUSE_S),
              "longest_pause_s": round(max([b - a for a, b in pauses] or [0]), 2)})
    # loudness
    sp = np.zeros_like(iv, dtype=bool)
    for a, b in runs:
        sp |= (it >= a) & (it <= b)
    if sp.any():
        m["db_mean"] = round(float(np.mean(iv[sp])), 1)
        m["db_sd"] = round(float(np.std(iv[sp])), 1)
        drops = []
        for a, b in runs:
            if b - a < 0.8:
                continue
            body = iv[(it >= a) & (it <= b)]
            tail = iv[(it >= b - 0.3) & (it <= b)]
            if len(body) and len(tail):
                drops.append(float(np.mean(body) - np.mean(tail)))
        m["end_drop_db"] = round(float(np.median(drops)), 1) if drops else None
    # pitch
    f0 = pv[(pv > 0)]
    if len(f0) > 20:
        st = _semitones(f0)
        med = np.median(st)
        st = st[np.abs(st - med) < 12]                    # octave errors
        hz = 100 * 2 ** (st / 12)
        m.update({"f0_median_hz": round(float(np.median(hz)), 1), "f0_sd_st": round(float(np.std(st)), 2),
                  "f0_p5_st": round(float(np.percentile(st, 5)), 2), "f0_p95_st": round(float(np.percentile(st, 95)), 2),
                  "f0_range_st": round(float(np.percentile(st, 95) - np.percentile(st, 5)), 2),
                  "pvq": round(float(np.std(hz) / np.mean(hz)), 3)})
    if tr is None:
        return m
    words = [w for w in tr["words"]]
    n = len(words)
    m["words"] = n
    if n:
        span_min = max(1e-6, (t1 - t0) / 60)
        m["wpm"] = round(n / span_min)
        m["articulation_wpm"] = round(n / max(1e-6, speech_s / 60))
        per_run: dict[int, int] = {}
        for w in words:
            per_run[w["run"]] = per_run.get(w["run"], 0) + 1
        m["mean_run_words"] = round(sum(per_run.values()) / max(1, len(per_run)), 1)
        f = fillers(tr["text"])
        m["fillers"] = f
        m["fillers_per_100"] = round(100 * f["en_total"] / n, 1)
        m["hindi_fillers_per_100"] = round(100 * f["hi_total"] / n, 1)
        # pace every 4 s over the speaking span
        timeline = []
        t = t0
        while t < t1:
            c = sum(1 for w in words if t <= (w["start"] + w["end"]) / 2 < t + 4)
            timeline.append({"t": round(t - t0, 1), "wpm": round(c * 15)})
            t += 4
        m["pace_timeline"] = timeline
    return m


def analyse(src: Path, language: str = "en-IN", want_transcript: bool = True) -> dict:
    """The full pass on one recording: {transcript, metrics}."""
    with tempfile.TemporaryDirectory() as d:
        wav = to_wav(src, Path(d) / "a.wav")
        ac = _acoustics(wav)
        runs = speech_runs(ac["it"], ac["iv"])
        tr = transcribe(ac, runs, language) if (want_transcript and runs) else None
        m = measure(ac, tr, runs)
        return {"transcript": tr, "metrics": m, "_ac": ac}


def s1_range(ac: dict) -> dict:
    import numpy as np
    f0 = ac["pv"][ac["pv"] > 0]
    if len(f0) < 20:
        return {}
    st = _semitones(f0)
    return {"floor_st": round(float(np.percentile(st, 2)), 2), "ceiling_st": round(float(np.percentile(st, 98)), 2),
            "range_st": round(float(np.percentile(st, 98) - np.percentile(st, 2)), 2),
            "floor_hz": round(float(np.percentile(f0, 2)), 1), "ceiling_hz": round(float(np.percentile(f0, 98)), 1)}


def rel(value: float | None, lo: float, hi: float) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return "below" if value < lo else ("above" if value > hi else "in band")
