#!/usr/bin/env python3
"""Level and place the sound effects of an explainer against its voice (
ideas seen in motion-video-kit and talkcraft; our own stdlib + ffmpeg code).

    python3 mix.py solve <project> [--target 3.5] [--signature ID …]    → review/mix.json + review/mix.md
    python3 mix.py apply <project> [--dry-run]                          → rewrites the sfx <audio> in index.html
    python3 mix.py audibility <project> [--render final.mp4]            → review/audibility.json + .md; exit 1 if >50 % MASKED

The voice is the bed: the `<audio id="vo-…">` clips of index.html, placed at their data-start × data-volume (HyperFrames
sums its tracks: amix with normalize, then × N). A music stem would join the bed the same way (BED_PREFIXES).

Terms
  cue        one `<audio id="sfx-…">` element; its design time `t` comes from cues.json (assemble's unshifted truth),
             matched to the element by (scene, ordinal): the n-th sfx element of a scene is the n-th cues.json row.
  band       the sound's own band, the 20–80 % points of its cumulative spectral energy (bins ≥ 20 Hz). Estimated with a
             pure-Python radix-2 FFT, Welch-averaged Hann windows of 2048 samples at 48 kHz (23 Hz bins), over the whole
             file (our sounds are ≤ 0.5 s), so no decimation: the tick's content above 6 kHz is kept. A band narrower
             than one octave is widened to one octave around its geometric centre (the filters are soft anyway).
  in-band    level after the same ffmpeg chain on effect and bed: highpass(lo) ×2, lowpass(hi) ×2. The chain's soft
             edges affect both sides equally, so they cancel out of the differences we use.
  50 ms peak the loudest 50 ms RMS window (10 ms hop) — window RMS, not sample peak. "sample peak" is max |x|.
  delivered  levels are reported as they will sit in the delivered file: finish.py applies one linear gain to reach
             −14 LUFS, estimated here as −14 − I(bed) (`master_gain_db`). Only the absolute floors depend on it.

Reference floors. Every "bed" reference (in-band, 2–8 kHz, sample peak) is floored, so a cue over a pause is levelled
against something. `--floors voice` (default): the voice's typical level in that band (median over 1 s speech blocks of
the loudest 50 ms RMS; median block sample peak) minus FLOOR_DROP (6 dB), never below the fixed floors.
`--floors absolute`: the fixed −50 dBFS (in-band, 2–8 kHz) and −30 dBFS (sample peak). Calibrated on 00-overview
(measured): our TTS clips leave digital silence between scenes, so absolute floors put half the whooshes at 0.034
(in-band −44 dBFS) — −50 + 4 dB of 2–8 kHz cap is below the −45 audibility floor by construction.

solve, per cue, in this order (all in dB of gain on the file; volume = 10^(g/20)):
  1. target   effect 50 ms in-band peak = max(bed in-band 50 ms peak in t ± 0.5 s, floor) + TARGET (+3.5)  [bed_floor]
  2. floor    raised so the effect's in-band peak is at least MIN_CUE (−42 dBFS delivered = the −45 audibility floor
              + 3 dB), otherwise a cue over a pause lands below what `audibility` calls audible   [abs_floor]
  3. caps     2–8 kHz: effect 50 ms peak ≤ max(bed 2–8 kHz peak, floor) + 4 dB                   [cap_2_8k]
              sample peak: effect ≤ max(bed local sample peak, floor) + 6 dB (8 for signature)   [cap_peak]
              ceiling: effect sample peak ≤ −3 dBFS delivered (our voice peaks at 0 dBFS, so "bed + 6" alone allowed
              +6 dBFS and the finish limiter would duck the voice at every pop)                   [cap_ceiling]
              volume ≤ MAX_VOLUME (2.0; the HyperFrames runtime clamps at +12 dB)                  [cap_volume]
              caps win over the floor (safety first; both flags then show).
  4. repeats  cues of the same sound share the median of their solved gains, clamped back into each cue's own
              [floor, caps] (flag off_median when that moves it); `signature` and `lock` cues keep their own. Cues over
              a pause (bed_floor) don't vote — their reference is synthetic — unless every cue of that sound is one.
  5. soften   a cue whose design time is within 0.15 s after another cue's is × 0.6 (−4.4 dB)     [softened]
  lock cues keep their current volume and start. Reference floors that engaged are flagged bed_floor, bed28_floor,
  peak_floor. low_band: the band's top is under 150 Hz (thump, stamp); the voice has almost nothing there, so the
  band-relative level is weakly defined — listen to those. The peak shift is start = max(0, t − peak_ms), peak_ms from sfxscreen.hit_times.
  Reported per cue: in-band lift (effect 50 ms peak − floored bed peak), 2–8 kHz lift (same, 2–8 kHz),
  body = 150 ms in-band RMS lift of bed + effect over the bed alone, centred on t.

Flags come from `mix.flags.json` in the project (optional): {"schema_version": 1, "cues": {"<id>": ["signature"|"lock"]}}
or `--signature ID`.

audibility (pre-render; reads index.html as it is now): for each cue, bed and cue are mixed offline at their
data-start/volume (sample arithmetic on ffmpeg-decoded, ffmpeg-filtered PCM; linear, so identical to amix without
normalisation) and compared per 50 ms frame (10 ms hop) in the cue's band, over the frames where the cue is within
20 dB of its own peak. margin = max over those frames of cue − bed, the bed floored at the fixed −50 dBFS delivered
(grading asks what masks the cue; in a pause nothing does, so the voice-derived floors of solve don't apply here).
  UNMASKED  margin ≥ +3 dB and cue in-band peak ≥ −45 dBFS delivered
  AUDIBLE   margin ≥ −3 dB and cue in-band peak ≥ −45 dBFS delivered
  MASKED    otherwise (a relative rule alone passed 57/57 inaudible cues in talkcraft; hence the absolute floor)
It also lists voice pauses ≥ 0.5 s (bed 50 ms RMS below −50 dBFS delivered, between first and last speech).

--render <mp4>: checks a rendered file. The render's audio is aligned to the bed by cross-correlating 10 ms energy
envelopes (±2 s), then refined on 1 ms envelopes; the master gain is the median render/bed power ratio over speech
frames away from cues; the cue's in-band power is estimated as render − gain × bed (power, not waveform — AAC and the
limiter leave a waveform residual near the −45 floor). Cues within ~0.15 s of another get their neighbour's energy too
(the render can't separate them; on 00-overview all 4 grade disagreements were such pop clusters). The residual in
cue-free speech is reported; the check is marked
unreliable when its 90th percentile exceeds −10 dB relative to the bed, or when finish's loudnorm fell back to dynamic
mode (the gain then isn't one number).

Limits: ffmpeg's filters are 2-pole (4 poles as chained), so "in-band" is an estimate; masking is judged by level in
the band, not by a psychoacoustic model. The numbers are starting points from music-led ads, tuned on ours.
"""
import argparse
import array
import cmath
import hashlib
import json
import math
import operator
import os
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sfxscreen import hit_times, window_rms  # noqa: E402

SCHEMA = 1
SR = 48000
BED_PREFIXES = ("vo-",)          # a future music stem: add "mus-" here
SFX_PREFIX = "sfx-"
P = {  # defaults; all overridable on the command line
    "target_db": 3.5, "window_s": 0.5, "bed_floor_db": -50.0, "lift28_cap_db": 4.0, "peak_cap_db": 6.0,
    "signature_peak_cap_db": 8.0, "peak_floor_db": -30.0, "abs_floor_db": -45.0, "min_cue_db": -42.0,
    "near_s": 0.15, "soften": 0.6, "max_volume": 2.0, "unmasked_db": 3.0, "audible_db": -3.0,
    "max_masked": 0.5, "pause_s": 0.5, "pause_db": -50.0, "target_lufs": -14.0,
    "floor_drop_db": 6.0, "ceiling_db": -3.0, "low_band_hz": 150.0, "floor_mode": "voice",
}
FLOOR_MODES = ("voice", "absolute")
BAND_28 = (2000.0, 8000.0)
USER_FLAGS = ("signature", "lock")
SILENT = -120.0


class MixError(SystemExit):
    """A loud failure with a fix hint (exit 2)."""
    def __init__(self, msg: str, hint: str = ""):
        super().__init__(2)
        self.msg, self.hint = msg, hint

    def __str__(self) -> str:
        return f"mix: {self.msg}" + (f"\n  fix: {self.hint}" if self.hint else "")


# ───────────────────────── pure: numbers ─────────────────────────

def db(x: float) -> float:
    return 20 * math.log10(x) if x > 0 else SILENT


def pdb(p: float) -> float:
    """power → dB"""
    return 10 * math.log10(p) if p > 0 else SILENT


def fft(x: list[complex]) -> list[complex]:
    """Iterative radix-2 FFT; len(x) must be a power of two."""
    n = len(x)
    a = list(x)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    size = 2
    while size <= n:
        w = cmath.exp(-2j * math.pi / size)
        half = size // 2
        for start in range(0, n, size):
            wk = 1 + 0j
            for k in range(start, start + half):
                u, v = a[k], a[k + half] * wk
                a[k], a[k + half] = u + v, u - v
                wk *= w
        size *= 2
    return a


def spectrum(y: list[float], sr: int = SR, n: int = 2048) -> tuple[list[float], list[float]]:
    """Welch power spectrum: Hann windows of n, hop n/2, zero-padded if the sound is shorter. (freqs, power)."""
    hann = [0.5 - 0.5 * math.cos(2 * math.pi * i / n) for i in range(n)]
    y = list(y) + [0.0] * max(0, n - len(y))
    acc = [0.0] * (n // 2 + 1)
    for s in range(0, len(y) - n + 1, n // 2):
        X = fft([complex(y[s + i] * hann[i]) for i in range(n)])
        for k in range(n // 2 + 1):
            acc[k] += abs(X[k]) ** 2
    return [k * sr / n for k in range(n // 2 + 1)], acc


def band_edges(freqs: list[float], power: list[float], lo: float = 0.2, hi: float = 0.8, fmin: float = 20.0,
               fmax: float = 20000.0, min_ratio: float = 2.0) -> tuple[float, float]:
    """The frequencies where cumulative energy (bins in [fmin, fmax]) crosses `lo` and `hi` of the total, linearly
    interpolated inside the crossing bin; widened geometrically to at least `min_ratio` (one octave)."""
    pts = [(f, p) for f, p in zip(freqs, power) if fmin <= f <= fmax]
    total = sum(p for _, p in pts)
    if not pts or total <= 0:
        raise ValueError("band_edges: no energy between %g and %g Hz" % (fmin, fmax))

    def cross(q: float) -> float:
        acc, prev_f = 0.0, pts[0][0]
        for f, p in pts:
            if acc + p >= q * total:
                frac = (q * total - acc) / p if p else 0.0
                return prev_f + (f - prev_f) * frac if f != prev_f else f
            acc += p
            prev_f = f
        return pts[-1][0]

    a, b = max(fmin, cross(lo)), min(fmax, cross(hi))
    if b / max(a, 1e-9) < min_ratio:
        c = math.sqrt(max(a, fmin) * max(b, fmin))
        a, b = max(fmin, c / math.sqrt(min_ratio)), min(fmax, c * math.sqrt(min_ratio))
    return round(a), round(b)


def peak50(y: list[float], sr: int = SR) -> float:
    """dB of the loudest 50 ms RMS window (10 ms hop)."""
    env = window_rms(y, sr // 20, sr // 100)
    return db(max(env)) if env else SILENT


def sample_peak(y) -> float:
    return db(max((abs(v) for v in y), default=0.0))


def floors_for(voice: dict | None, p: dict = P, mode: str = "voice") -> dict:
    """Reference floors (delivered dBFS) for one sound's band. absolute: the fixed −50 (in-band, 2–8 kHz) and −30
    (sample peak). voice: the voice's typical level minus floor_drop_db, never below the absolute ones. `voice` holds
    the voice's typical levels {band, b28, pk} (delivered), see voice_levels()."""
    fb, f28, fpk = p["bed_floor_db"], p["bed_floor_db"], p["peak_floor_db"]
    if mode == "voice" and voice:
        d = p["floor_drop_db"]
        fb, f28, fpk = max(fb, voice["band"] - d), max(f28, voice["b28"] - d), max(fpk, voice["pk"] - d)
    return {"band": fb, "b28": f28, "pk": fpk}


def solve_gain(eff_band: float, bed_band: float, eff28: float, bed28: float, eff_pk: float, bed_pk: float,
               offset: float, signature: bool = False, p: dict = P, floors: dict | None = None) -> dict:
    """Steps 1–3 for one cue. eff_* are the sound's own levels at unity gain, bed_* the bed's in the cue's window
    (raw dBFS); offset = master gain (dB) to delivered levels; floors = floors_for(...) (delivered). Returns
    {gain_db, lower, upper, flags}."""
    fl = floors or floors_for(None, p, "absolute")
    flags = []
    ref = bed_band + offset
    if ref < fl["band"]:
        ref = fl["band"]
        flags.append("bed_floor")
    g = ref + p["target_db"] - (eff_band + offset)
    lower = p["min_cue_db"] - (eff_band + offset)
    if g < lower:
        g = lower
        flags.append("abs_floor")
    ref28 = bed28 + offset
    if ref28 < fl["b28"]:
        ref28 = fl["b28"]
        flags.append("bed28_floor")
    refpk = bed_pk + offset
    if refpk < fl["pk"]:
        refpk = fl["pk"]
        flags.append("peak_floor")
    caps = {"cap_2_8k": ref28 + p["lift28_cap_db"] - (eff28 + offset),
            "cap_peak": refpk + (p["signature_peak_cap_db"] if signature else p["peak_cap_db"]) - (eff_pk + offset),
            "cap_ceiling": p["ceiling_db"] - (eff_pk + offset),
            "cap_volume": db(p["max_volume"])}
    upper = min(caps.values())
    for name, c in caps.items():
        if g > c + 1e-9 and c == upper:
            flags.append(name)
    g = min(g, upper)
    return {"gain_db": g, "lower": lower, "upper": upper, "flags": flags}


def unify_repeats(cues: list[dict]) -> list[dict]:
    """Step 4. cues: [{name, gain_db, lower, upper, flags}] → same list with gain_db replaced by the per-name median,
    clamped into each cue's [lower, upper] (upper wins). User-flagged cues keep their own gain. Cues whose bed reference
    was floored (bed_floor: over a pause) don't vote, because their reference is synthetic; they adopt the median of
    the cues heard against the voice. If every cue of a name is floored, they all vote."""
    free = [c for c in cues if not set(c["flags"]) & set(USER_FLAGS)]
    groups: dict[str, list[float]] = {}
    for name in sorted({c["name"] for c in free}):
        mine = [c for c in free if c["name"] == name]
        voters = [c for c in mine if "bed_floor" not in c["flags"]] or mine
        groups[name] = [c["gain_db"] for c in voters]
    out = []
    for c in cues:
        c = dict(c, flags=list(c["flags"]))
        if c["name"] in groups and not set(c["flags"]) & set(USER_FLAGS):
            m = statistics.median(groups[c["name"]])
            g = min(max(m, c["lower"]), c["upper"])
            if abs(g - m) > 0.05:
                c["flags"].append("off_median")
            c["gain_db"] = g
        out.append(c)
    return out


def soften_indices(times: list[float], near: float = P["near_s"]) -> set[int]:
    """Step 5: indices of cues whose time is within `near` s after (or equal to) an earlier-listed/earlier cue's."""
    order = sorted(range(len(times)), key=lambda i: (times[i], i))
    return {order[k] for k in range(1, len(order)) if times[order[k]] - times[order[k - 1]] <= near + 1e-9}


def shift_start(t: float, peak_ms: float) -> float:
    return round(max(0.0, t - peak_ms / 1000), 3)


def volume_of(g: float) -> float:
    return round(10 ** (g / 20), 3)


def grade(cue_peak_delivered: float, margin: float, p: dict = P) -> str:
    if cue_peak_delivered < p["abs_floor_db"]:
        return "MASKED"
    if margin >= p["unmasked_db"]:
        return "UNMASKED"
    return "AUDIBLE" if margin >= p["audible_db"] else "MASKED"


def frame_margin(cue_frames: list[float], bed_frames: list[float], active_db: float = 20.0) -> float:
    """max over frames where the cue is within `active_db` of its own peak of (cue − bed), all in dB."""
    top = max(cue_frames, default=SILENT)
    m = [c - b for c, b in zip(cue_frames, bed_frames) if c >= top - active_db and c > SILENT]
    return max(m, default=SILENT)


def pauses(levels_db: list[float], hop_s: float, thr_db: float, min_s: float) -> list[tuple[float, float]]:
    """Runs of frames below thr_db lasting ≥ min_s, strictly between the first and last loud frame."""
    loud = [i for i, v in enumerate(levels_db) if v >= thr_db]
    if not loud:
        return []
    out, run = [], None
    for i in range(loud[0], loud[-1] + 1):
        if levels_db[i] < thr_db:
            run = i if run is None else run
        elif run is not None:
            if (i - run) * hop_s >= min_s - 1e-9:
                out.append((round(run * hop_s, 2), round(i * hop_s, 2)))
            run = None
    return out


# ───────────────────────── pure: html ─────────────────────────

AUDIO_RE = re.compile(r"<audio\b([^>]*)>")
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


def parse_audio(html: str) -> list[dict]:
    """[{id, src, start, duration, volume, track, attrs}] for every <audio> tag, in document order."""
    out = []
    for m in AUDIO_RE.finditer(html):
        at = dict(ATTR_RE.findall(m.group(1)))
        if "id" not in at:
            continue
        out.append({"id": at["id"], "src": at.get("src", ""), "start": float(at.get("data-start", 0)),
                    "duration": float(at.get("data-duration", 0)), "volume": float(at.get("data-volume", 1)),
                    "track": at.get("data-track-index", ""), "attrs": at})
    return out


def scene_of(sfx_id: str) -> str:
    return sfx_id[len(SFX_PREFIX):sfx_id.rindex("-")]


def match_cues(tags: list[dict], cues: list[dict]) -> list[dict]:
    """Pair each sfx element with its cues.json row by (scene, ordinal). Fails loudly on any mismatch."""
    sfx = [t for t in tags if t["id"].startswith(SFX_PREFIX)]
    by_scene: dict[str, list[dict]] = {}
    for c in cues:
        by_scene.setdefault(c["scene"], []).append(c)
    seen: dict[str, int] = {}
    out = []
    for t in sfx:
        sc = scene_of(t["id"])
        k = seen.get(sc, 0)
        seen[sc] = k + 1
        rows = by_scene.get(sc, [])
        if k >= len(rows):
            raise MixError(f"{t['id']}: index.html has more sfx for scene {sc} than cues.json ({len(rows)})",
                           "index.html and cues.json come from different builds; run `xv build` again")
        c = rows[k]
        name = Path(t["src"]).stem
        if name != c["sfx"]:
            raise MixError(f"{t['id']}: plays {name} but cues.json row {k} of {sc} is {c['sfx']}",
                           "run `xv build` again so index.html and cues.json agree")
        out.append({"id": t["id"], "scene": sc, "name": name, "t": float(c["t"]), "volume": float(c["volume"]),
                    "tag": t})
    for sc, rows in by_scene.items():
        if seen.get(sc, 0) != len(rows):
            raise MixError(f"scene {sc}: cues.json has {len(rows)} cues, index.html {seen.get(sc, 0)}",
                           "run `xv build` again")
    return out


def fmt(x: float) -> str:
    """Stable number text for attributes: no trailing zeros, no exponent."""
    s = f"{x:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def rewrite_html(html: str, updates: dict[str, dict]) -> str:
    """Set data-start / data-volume on the <audio> tags whose id is in `updates` ({id: {start, volume}}). Only sfx ids
    are accepted; nothing else in the document changes."""
    bad = [i for i in updates if not i.startswith(SFX_PREFIX)]
    if bad:
        raise MixError(f"refusing to touch non-sfx elements: {bad}", "mix only rewrites sfx cues")

    def sub(m: re.Match) -> str:
        body = m.group(1)
        at = dict(ATTR_RE.findall(body))
        u = updates.get(at.get("id", ""))
        if not u:
            return m.group(0)
        for k, v in (("data-start", u["start"]), ("data-volume", u["volume"])):
            body, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{fmt(v)}"', body)
            if n != 1:
                raise MixError(f"{at['id']}: expected one {k} attribute, found {n}", "rebuild with `xv build`")
        return f"<audio{body}>"
    return AUDIO_RE.sub(sub, html)


def lane_overlaps(items: list[dict]) -> list[str]:
    """ids of sfx that start before the previous sfx on the same track has ended. items: {id, start, duration, track}."""
    last: dict[str, tuple[float, str]] = {}
    out = []
    for it in sorted(items, key=lambda x: (x["start"], x["id"])):
        prev = last.get(it["track"])
        if prev and it["start"] < prev[0] - 1e-6:
            out.append(it["id"])
        end = it["start"] + it["duration"]
        last[it["track"]] = max(prev, (end, it["id"])) if prev else (end, it["id"])
    return out


# ───────────────────────── I/O: audio ─────────────────────────

def need_ffmpeg() -> None:
    if not shutil.which("ffmpeg"):
        raise MixError("ffmpeg not found on PATH", "install it (brew install ffmpeg)")


def chain_for(band: tuple[float, float] | None) -> str:
    if band is None:
        return ""
    lo, hi = band
    return f"highpass=f={lo:g},highpass=f={lo:g},lowpass=f={hi:g},lowpass=f={hi:g}"


_decoded: dict[tuple[str, str], array.array] = {}


def decode(path: Path, chain: str = "") -> array.array:
    """Mono float PCM at SR, optionally through an ffmpeg filter chain (cached per run)."""
    key = (str(path), chain)
    if key not in _decoded:
        if not path.exists():
            raise MixError(f"missing audio file {path}", "run `xv build` (and `xv voice`) first")
        cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR)]
        cmd += (["-af", chain] if chain else []) + ["-f", "f32le", "-"]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode:
            raise MixError(f"ffmpeg failed on {path}: {r.stderr.decode()[-300:]}")
        a = array.array("f")
        a.frombytes(r.stdout[: len(r.stdout) // 4 * 4])
        if sys.byteorder == "big":
            a.byteswap()
        _decoded[key] = a
    return _decoded[key]


class Bed:
    """The voice clips of index.html (plus any other BED_PREFIXES stem) placed on the timeline."""

    def __init__(self, proj: Path, tags: list[dict]):
        self.proj = proj
        self.clips = []
        for t in tags:
            if t["id"].startswith(BED_PREFIXES):
                if float(t["attrs"].get("data-media-start", 0) or 0) or t["attrs"].get("data-playback-rate"):
                    raise MixError(f"{t['id']}: trimmed or re-timed bed clips aren't modelled",
                                   "extend Bed for data-media-start / data-playback-rate")
                self.clips.append(t)
        if not self.clips:
            raise MixError("index.html has no voice (<audio id=\"vo-…\">) to mix against", "run `xv build` after `xv voice`")

    def window(self, t0: float, t1: float, chain: str = "") -> list[float]:
        n = max(0, int(round((t1 - t0) * SR)))
        buf = [0.0] * n
        i0 = int(round(t0 * SR))
        for c in self.clips:
            s = int(round(c["start"] * SR))
            e = s + int(round(c["duration"] * SR))
            a, b = max(s, i0), min(e, i0 + n)
            if a >= b:
                continue
            y, v = decode(self.proj / c["src"], chain), c["volume"]
            for k in range(a, min(b, s + len(y))):
                buf[k - i0] += y[k - s] * v
        return buf

    def blocks(self, chain: str = "", block_s: float = 1.0, frame_s: float = 0.05) -> list[tuple[float, float]]:
        """(loudest 50 ms RMS, sample peak) in dB for each 1 s block of each bed clip, clips in document order."""
        out = []
        fn, bn = int(frame_s * SR), int(block_s / frame_s)
        for c in self.clips:
            y = decode(self.proj / c["src"], chain)[: int(round(c["duration"] * SR))]
            v = c["volume"]
            fr = [math.sqrt(sum(map(operator.mul, y[i:i + fn], y[i:i + fn])) / fn) * v for i in range(0, len(y) - fn + 1, fn)]
            for b in range(0, len(fr), bn):
                seg = y[b * fn:(b + bn) * fn]
                out.append((db(max(fr[b:b + bn])), db(max(max(seg, default=0.0), -min(seg, default=0.0)) * v)))
        return out

    def voice_levels(self, chain: str, offset: float, speech_db: float = -40.0) -> dict:
        """The voice's typical level (delivered dBFS): the median over speech blocks (full-band block peak above
        speech_db raw) of each block's loudest 50 ms RMS in `chain`, in 2–8 kHz, and of its sample peak."""
        full, band, b28 = self.blocks(), self.blocks(chain), self.blocks(chain_for(BAND_28))
        idx = [i for i, (lv, _) in enumerate(full) if lv > speech_db]
        if not idx:
            raise MixError("the voice clips are silent", "check vo/*.wav")
        med = lambda xs: round(statistics.median(xs) + offset, 2)  # noqa: E731
        return {"band": med([band[i][0] for i in idx]), "b28": med([b28[i][0] for i in idx]),
                "pk": med([full[i][1] for i in idx])}

    def mix_file(self, total: float, out: Path) -> Path:
        """The bed as one WAV, mixed by ffmpeg (adelay + amix without normalisation), for loudness measurement."""
        ins, parts = [], []
        for k, c in enumerate(self.clips):
            ins += ["-i", str(self.proj / c["src"])]
            parts.append(f"[{k}:a]aformat=channel_layouts=mono,aresample={SR},atrim=0:{c['duration']},"
                         f"adelay={int(round(c['start'] * 1000))}:all=1,volume={c['volume']}[a{k}]")
        fc = ";".join(parts) + ";" + "".join(f"[a{k}]" for k in range(len(self.clips))) + \
            f"amix=inputs={len(self.clips)}:duration=longest:normalize=0,apad=whole_dur={total}[out]"
        subprocess.run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", fc, "-map", "[out]", "-t", str(total),
                        str(out)], check=True)
        return out


def integrated_lufs(path: Path) -> float:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return float(json.loads(err[err.rindex("{"):err.rindex("}") + 1])["input_i"])


def place(y, start_s: float, t0: float, n: int, vol: float = 1.0) -> list[float]:
    buf = [0.0] * n
    off = int(round((start_s - t0) * SR))
    for k in range(max(0, -off), min(len(y), n - off)):
        buf[k + off] = y[k] * vol
    return buf


def frames_db(y: list[float], win_s: float = 0.05, hop_s: float = 0.01) -> list[float]:
    return [db(v) for v in window_rms(y, int(win_s * SR), int(hop_s * SR))]


# ───────────────────────── project ─────────────────────────

def load(proj: Path) -> tuple[str, list[dict], list[dict]]:
    idx, cj = proj / "index.html", proj / "cues.json"
    if not idx.exists() or not cj.exists():
        raise MixError(f"{proj} has no index.html / cues.json", "run `xv build NN` first")
    html = idx.read_text()
    tags = parse_audio(html)
    return html, tags, json.loads(cj.read_text())


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def inputs_sha(proj: Path, tags: list[dict]) -> str:
    """One hash over what a solve depends on besides cues.json: the bed clips' attributes and bytes, and the kit
    sounds the cues play. A new voice take or a regenerated sound makes a saved solve stale."""
    h = hashlib.sha256()
    for t in tags:
        if t["id"].startswith(BED_PREFIXES):
            h.update(json.dumps(t["attrs"], sort_keys=True).encode())
            f = proj / t["src"]
            h.update(f.read_bytes() if f.exists() else b"missing")
    for n in sorted({Path(t["src"]).stem for t in tags if t["id"].startswith(SFX_PREFIX)}):
        f = proj / "kit" / "sfx" / f"{n}.wav"
        h.update(n.encode() + (f.read_bytes() if f.exists() else b"missing"))
    return h.hexdigest()[:16]


def sound_info(proj: Path, names: set[str]) -> dict:
    info = {}
    for n in sorted(names):
        f = proj / "kit" / "sfx" / f"{n}.wav"
        y = list(decode(f))
        if not y or max(abs(v) for v in y) == 0:
            raise MixError(f"{f} is silent or empty", "regenerate the kit sounds (sfx.py)")
        freqs, pw = spectrum(y)
        band = band_edges(freqs, pw)
        ch = chain_for(band)
        info[n] = {"band": band, "chain": ch, "duration": len(y) / SR, **hit_times(y, SR),
                   "band_peak": peak50(list(decode(f, ch))), "p28": peak50(list(decode(f, chain_for(BAND_28)))),
                   "sample_peak": sample_peak(y), "sha": sha(f)}
    return info


def master_offset(proj: Path, bed: Bed, total: float, p: dict) -> tuple[float, float]:
    tmp = proj / "review" / ".bed.wav"
    tmp.parent.mkdir(exist_ok=True)
    try:
        lufs = integrated_lufs(bed.mix_file(total, tmp))
    finally:
        tmp.unlink(missing_ok=True)
    return lufs, round(p["target_lufs"] - lufs, 2)


def read_flags(proj: Path, extra_sig: list[str]) -> dict[str, list[str]]:
    flags: dict[str, list[str]] = {}
    f = proj / "mix.flags.json"
    if f.exists():
        d = json.loads(f.read_text())
        if d.get("schema_version") != SCHEMA:
            raise MixError(f"{f}: schema_version must be {SCHEMA}")
        for k, v in d.get("cues", {}).items():
            bad = [x for x in v if x not in USER_FLAGS]
            if bad:
                raise MixError(f"{f}: {k} has unknown flags {bad}", f"allowed: {', '.join(USER_FLAGS)}")
            flags[k] = list(v)
    for i in extra_sig:
        flags.setdefault(i, []).append("signature")
    return flags


def total_of(proj: Path, tags: list[dict]) -> float:
    tl = proj / "timeline.json"
    if tl.exists():
        return float(json.loads(tl.read_text())["total"])
    return max(t["start"] + t["duration"] for t in tags)


def solve(proj: Path, p: dict, sig: list[str]) -> dict:
    need_ffmpeg()
    html, tags, cues_json = load(proj)
    cues = match_cues(tags, cues_json)
    user = read_flags(proj, sig)
    unknown = sorted(set(user) - {c["id"] for c in cues})
    if unknown:
        raise MixError(f"flags name cues that don't exist: {unknown}", "check the ids in index.html")
    bed = Bed(proj, tags)
    total = total_of(proj, tags)
    lufs, off = master_offset(proj, bed, total, p)
    snd = sound_info(proj, {c["name"] for c in cues})
    for s in snd.values():
        s["voice"] = bed.voice_levels(s["chain"], off) if p["floor_mode"] == "voice" else None
        s["floors"] = floors_for(s["voice"], p, p["floor_mode"])
    w = p["window_s"]
    rows = []
    for c in cues:
        s = snd[c["name"]]
        t0, t1 = max(0.0, c["t"] - w), c["t"] + w
        bb = peak50(bed.window(t0, t1, s["chain"]))
        b28 = peak50(bed.window(t0, t1, chain_for(BAND_28)))
        bpk = sample_peak(bed.window(t0, t1))
        fl = user.get(c["id"], [])
        r = solve_gain(s["band_peak"], bb, s["p28"], b28, s["sample_peak"], bpk, off, "signature" in fl, p, s["floors"])
        r["flags"] = fl + r["flags"] + (["low_band"] if s["band"][1] < p["low_band_hz"] else [])
        rows.append({**c, **r, "bed_band": bb, "bed28": b28, "bed_pk": bpk})
    rows = unify_repeats(rows)
    soft = soften_indices([r["t"] for r in rows], p["near_s"])
    out = []
    for i, r in enumerate(rows):
        s = snd[r["name"]]
        lock = "lock" in r["flags"]
        g = db(r["tag"]["volume"]) if lock else r["gain_db"]
        if i in soft and not lock:
            g += db(p["soften"])
            r["flags"].append("softened")
        vol = r["tag"]["volume"] if lock else volume_of(g)
        g = db(vol)
        start = r["tag"]["start"] if lock else shift_start(r["t"], s["peak_ms"])
        ref = max(r["bed_band"] + off, s["floors"]["band"])
        ref28 = max(r["bed28"] + off, s["floors"]["b28"])
        # body: 150 ms in-band power of bed+effect over bed alone, centred on t
        t0 = r["t"] - 0.075
        n = int(0.15 * SR)
        bw = bed.window(t0, t0 + 0.15, s["chain"])
        ew = place(decode(proj / "kit" / "sfx" / f"{r['name']}.wav", s["chain"]), start, t0, n, vol)
        pb = max(sum(v * v for v in bw) / n, 10 ** ((s["floors"]["band"] - off) / 10))
        pe = sum(v * v for v in ew) / n
        out.append({
            "id": r["id"], "scene": r["scene"], "name": r["name"], "t": r["t"], "band": list(s["band"]),
            "old_volume": r["volume"], "new_volume": vol, "start": start,
            "shift_ms": round((r["t"] - start) * 1000, 1),
            "in_band_lift_db": round(s["band_peak"] + off + g - ref, 2),
            "lift_2_8k_db": round(s["p28"] + off + g - ref28, 2),
            "body_db": round(pdb((pb + pe) / pb), 2),
            "bed_in_band_db": round(r["bed_band"] + off, 1), "effect_in_band_db": round(s["band_peak"] + off + g, 1),
            "flags": r["flags"],
        })
    overl = lane_overlaps([{"id": o["id"], "start": o["start"], "duration": snd[o["name"]]["duration"],
                            "track": next(c["tag"]["track"] for c in cues if c["id"] == o["id"])} for o in out])
    for o in out:
        if o["id"] in overl:
            o["flags"].append("lane_overlap")
    return {"schema_version": SCHEMA, "project": proj.name, "cues_sha": sha(proj / "cues.json"),
            "inputs_sha": inputs_sha(proj, tags),
            "params": {k: p[k] for k in sorted(p)}, "bed_lufs": lufs, "master_gain_db": off,
            "sounds": {n: {"band": list(v["band"]), "peak_ms": v["peak_ms"], "onset_ms": v["onset_ms"],
                           "in_band_peak_db": round(v["band_peak"], 2), "voice": v["voice"],
                           "floors": {k: round(x, 2) for k, x in v["floors"].items()}, "sha": v["sha"]}
                       for n, v in snd.items()},
            "cues": out}


def solve_md(m: dict) -> str:
    L = [f"# Mix solve · {m['project']}", "",
         f"Bed (voice) {m['bed_lufs']:.1f} LUFS → master gain {m['master_gain_db']:+.1f} dB; levels below are as delivered. "
         f"Target +{m['params']['target_db']} dB in-band over the bed (floor {m['params']['bed_floor_db']} dBFS).", "",
         f"Floors: {m['params']['floor_mode']}" + (f" (voice level − {m['params']['floor_drop_db']} dB, never below "
                                                  f"{m['params']['bed_floor_db']} / {m['params']['peak_floor_db']})"
                                                  if m['params']['floor_mode'] == 'voice' else "") + ".", "",
         "| sound | band Hz | peak ms | onset ms | floor in-band / 2–8k / peak dBFS |", "|---|---|---|---|---|"]
    for n, s in m["sounds"].items():
        f = s["floors"]
        L.append(f"| {n} | {s['band'][0]}–{s['band'][1]} | {s['peak_ms']} | {s['onset_ms']} | {f['band']} / {f['b28']} / {f['pk']} |")
    L += ["", "| id | sound | t | vol old → new | shift ms | in-band lift | 2–8k lift | body | flags |",
          "|---|---|---|---|---|---|---|---|---|"]
    for c in m["cues"]:
        L.append(f"| {c['id']} | {c['name']} | {c['t']:.2f} | {c['old_volume']:g} → {c['new_volume']:g} | {c['shift_ms']:g} "
                 f"| {c['in_band_lift_db']:+.1f} | {c['lift_2_8k_db']:+.1f} | {c['body_db']:+.1f} | {' '.join(c['flags'])} |")
    return "\n".join(L) + "\n"


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def apply(proj: Path, dry: bool = False) -> list[str]:
    mj = proj / "review" / "mix.json"
    if not mj.exists():
        raise MixError(f"no {mj}", f"run `xv mix {proj.name} solve` first")
    m = json.loads(mj.read_text())
    if m.get("schema_version") != SCHEMA:
        raise MixError(f"{mj}: schema_version {m.get('schema_version')} (want {SCHEMA})", "run solve again")
    html, tags, cues_json = load(proj)
    if sha(proj / "cues.json") != m["cues_sha"]:
        raise MixError("cues.json changed since the solve (the video was rebuilt)", f"run `xv mix {proj.name} solve` again")
    if inputs_sha(proj, tags) != m.get("inputs_sha"):
        raise MixError("the voice clips or kit sounds changed since the solve", f"run `xv mix {proj.name} solve` again")
    cues = match_cues(tags, cues_json)
    ids = {c["id"] for c in cues}
    want = {c["id"]: {"start": c["start"], "volume": c["new_volume"]} for c in m["cues"]}
    if set(want) != ids:
        raise MixError("mix.json and index.html name different sfx cues", f"run `xv mix {proj.name} solve` again")
    new = rewrite_html(html, want)
    after = parse_audio(new)
    if [t["id"] for t in after] != [t["id"] for t in tags]:
        raise MixError("rewrite changed the set of audio elements; index.html left untouched")
    for t in after:
        if t["id"] in want and (abs(t["start"] - want[t["id"]]["start"]) > 5e-4
                                or abs(t["volume"] - want[t["id"]]["volume"]) > 5e-4):
            raise MixError(f"rewrite check failed on {t['id']}; index.html left untouched")
        if t["id"].startswith(BED_PREFIXES) and t["attrs"] != next(x["attrs"] for x in tags if x["id"] == t["id"]):
            raise MixError(f"rewrite touched {t['id']}; index.html left untouched")
    changed = [t["id"] for t, u in zip(tags, after) if (t["start"], t["volume"]) != (u["start"], u["volume"])]
    if changed and not dry:
        write_atomic(proj / "index.html", new)
    return changed


def audibility(proj: Path, p: dict, render: Path | None = None) -> dict:
    need_ffmpeg()
    html, tags, cues_json = load(proj)
    cues = match_cues(tags, cues_json)
    bed = Bed(proj, tags)
    total = total_of(proj, tags)
    lufs, off = master_offset(proj, bed, total, p)
    snd = sound_info(proj, {c["name"] for c in cues})
    # pauses: 50 ms frames of the full-band bed
    lv = [db(v) + off for v in window_rms(bed.window(0, total), SR // 20, SR // 20)]
    ps = pauses(lv, 0.05, p["pause_db"], p["pause_s"])
    rows = []
    for c in cues:
        s, tg = snd[c["name"]], c["tag"]
        t0, t1 = tg["start"] - 0.05, tg["start"] + s["duration"] + 0.05
        n = int(round((t1 - t0) * SR))
        cue = place(decode(proj / tg["src"], s["chain"]), tg["start"], t0, n, tg["volume"])
        bw = bed.window(t0, t1, s["chain"])
        fl = p["bed_floor_db"] - off  # the bed is floored as in solve: margins over near-silence read "over the floor"
        cf, bf = frames_db(cue), [max(v, fl) for v in frames_db(bw)]
        peak = max(cf, default=SILENT) + off
        margin = frame_margin(cf, bf)
        rows.append({"id": c["id"], "name": c["name"], "start": tg["start"], "volume": tg["volume"],
                     "cue_in_band_db": round(peak, 1), "margin_db": round(margin, 1),
                     "in_pause": any(a <= tg["start"] + s["peak_ms"] / 1000 <= b for a, b in ps),
                     "grade": grade(peak, margin, p)})
    res = {"schema_version": SCHEMA, "project": proj.name, "mode": "pre-render", "bed_lufs": lufs, "master_gain_db": off,
           "params": {k: p[k] for k in ("abs_floor_db", "unmasked_db", "audible_db", "max_masked", "pause_s", "pause_db")},
           "pauses": ps, "cues": rows}
    if render:
        res["render"] = render_check(proj, render, bed, total, cues, snd, p)
    counts = {g: sum(r["grade"] == g for r in rows) for g in ("UNMASKED", "AUDIBLE", "MASKED")}
    res["counts"] = counts
    res["fail"] = bool(rows) and counts["MASKED"] / len(rows) > p["max_masked"]
    return res


def render_check(proj: Path, mp4: Path, bed: Bed, total: float, cues: list[dict], snd: dict, p: dict) -> dict:
    """Grade the cues in a rendered file. See the module docstring for the method and when it's unreliable."""
    if not mp4.exists():
        raise MixError(f"no render {mp4}", "render first (xv render / finish)")
    ren = decode(mp4)
    hop = SR // 100
    be = window_rms(bed.window(0, total), hop, hop)
    re_ = window_rms(list(ren[: int(total * SR) + 2 * SR]), hop, hop)
    bp = [v * v for v in be]
    rp = [v * v for v in re_]

    def corr(lag: int, a: list[float], b: list[float]) -> float:
        return sum(a[i] * b[i + lag] for i in range(max(0, -lag), min(len(a), len(b) - lag)))
    lag = max(range(-200, 201), key=lambda L: (corr(L, bp, rp), -abs(L)))
    # refine on 1 ms envelopes, ±10 ms around the coarse lag
    h1 = SR // 1000
    b1 = [v * v for v in window_rms(bed.window(0, total), h1, h1)]
    r1 = [v * v for v in window_rms(list(ren[: int(total * SR) + 2 * SR]), h1, h1)]
    lag1 = max(range(lag * 10 - 10, lag * 10 + 11), key=lambda L: (corr(L, b1, r1), -abs(L)))
    shift = lag1 / 1000  # render time = bed time + shift
    near = [(c["tag"]["start"] - 0.1, c["tag"]["start"] + snd[c["name"]]["duration"] + 0.1) for c in cues]
    speech = [i for i, v in enumerate(bp) if v > 10 ** (-35 / 10) and 0 <= i + lag < len(rp)
              and not any(a <= i / 100 <= b for a, b in near)]
    if len(speech) < 100:
        return {"reliable": False, "why": "too little cue-free speech to estimate the master gain"}
    gain = statistics.median(rp[i + lag] / bp[i] for i in speech)
    resid = sorted(pdb(max(rp[i + lag] - gain * bp[i], 0) / (gain * bp[i])) for i in speech)
    r90 = resid[int(0.9 * (len(resid) - 1))]
    rows = []
    for c in cues:
        s, tg = snd[c["name"]], c["tag"]
        t0, t1 = tg["start"] - 0.05, tg["start"] + s["duration"] + 0.05
        bw = frames_db(bed.window(t0, t1, s["chain"]))
        a = max(0, int(round((t0 + shift) * SR)))
        rw = decode(mp4, s["chain"])[a: a + int(round((t1 - t0) * SR))]
        rf = frames_db(list(rw))
        g_db = pdb(gain)
        cue_est = [pdb(max(10 ** (r / 10) - 10 ** ((b + g_db) / 10), 0)) for r, b in zip(rf, bw)]
        bed_del = [max(b + g_db, p["bed_floor_db"]) for b in bw]
        margin = frame_margin(cue_est, bed_del)
        peak = max(cue_est, default=SILENT)
        rows.append({"id": c["id"], "cue_in_band_db": round(peak, 1), "margin_db": round(margin, 1),
                     "grade": grade(peak, margin, p)})
    return {"reliable": r90 <= -10.0, "offset_ms": round(shift * 1000, 1), "gain_db": round(pdb(gain), 2),
            "residual_p90_db": round(r90, 1), "cues": rows,
            "counts": {g: sum(r["grade"] == g for r in rows) for g in ("UNMASKED", "AUDIBLE", "MASKED")}}


def aud_md(r: dict) -> str:
    c = r["counts"]
    L = [f"# Audibility · {r['project']}", "",
         f"{c['UNMASKED']} unmasked · {c['AUDIBLE']} audible · {c['MASKED']} masked of {len(r['cues'])} cues "
         f"(fail above {r['params']['max_masked']:.0%} masked). Absolute floor {r['params']['abs_floor_db']} dBFS in-band, "
         f"delivered (master gain {r['master_gain_db']:+.1f} dB). Voice pauses ≥ {r['params']['pause_s']} s: {len(r['pauses'])}.", ""]
    rr = {x["id"]: x for x in r.get("render", {}).get("cues", [])}
    if "render" in r:
        R = r["render"]
        L += [f"Render check: {'reliable' if R.get('reliable') else 'UNRELIABLE'} · offset {R.get('offset_ms')} ms · "
              f"gain {R.get('gain_db')} dB · residual p90 {R.get('residual_p90_db')} dB · {R.get('counts', R.get('why'))}", ""]
    L += ["| id | sound | start | vol | cue in-band dBFS | margin | in pause | grade |" + (" render |" if rr else ""),
          "|---|---|---|---|---|---|---|---|" + ("---|" if rr else "")]
    for x in r["cues"]:
        extra = f" {rr[x['id']]['grade']} ({rr[x['id']]['margin_db']:+.1f}) |" if x["id"] in rr else ""
        L.append(f"| {x['id']} | {x['name']} | {x['start']:.2f} | {x['volume']:g} | {x['cue_in_band_db']} | {x['margin_db']:+.1f} "
                 f"| {'yes' if x['in_pause'] else ''} | {x['grade']} |{extra}")
    L += ["", "Pauses (s): " + ", ".join(f"{a:.2f}–{b:.2f}" for a, b in r["pauses"])]
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="solve, apply and grade the SFX mix against the voice")
    ap.add_argument("cmd", choices=["solve", "apply", "audibility"])
    ap.add_argument("project")
    ap.add_argument("--target", type=float, default=P["target_db"], help="dB of in-band lift over the bed (solve)")
    ap.add_argument("--floors", choices=FLOOR_MODES, default=P["floor_mode"],
                    help="solve: reference floors from the voice's typical level minus --floor-drop (default), or the fixed −50/−30")
    ap.add_argument("--floor-drop", type=float, default=P["floor_drop_db"], help="solve: dB under the typical voice level")
    ap.add_argument("--signature", action="append", default=[], metavar="ID", help="cue id allowed +8 dB peak (solve)")
    ap.add_argument("--dry-run", action="store_true", help="apply: report, don't write")
    ap.add_argument("--render", default=None, help="audibility: also grade this rendered file (e.g. final.mp4)")
    ap.add_argument("--max-masked", type=float, default=P["max_masked"])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    proj = Path(a.project).resolve()
    p = dict(P, target_db=a.target, max_masked=a.max_masked, floor_mode=a.floors, floor_drop_db=a.floor_drop)
    try:
        if a.cmd == "solve":
            m = solve(proj, p, a.signature)
            (proj / "review").mkdir(exist_ok=True)
            write_atomic(proj / "review" / "mix.json", json.dumps(m, indent=1, ensure_ascii=False) + "\n")
            write_atomic(proj / "review" / "mix.md", solve_md(m))
            now = {t["id"]: t for t in parse_audio((proj / "index.html").read_text())}
            ch = sum((now[c["id"]]["start"], now[c["id"]]["volume"]) != (c["start"], c["new_volume"]) for c in m["cues"])
            print(json.dumps(m, indent=1) if a.json else
                  f"mix solve: {len(m['cues'])} cues, {ch} differ from index.html · master gain {m['master_gain_db']:+.1f} dB · review/mix.md")
            return 0
        if a.cmd == "apply":
            ch = apply(proj, a.dry_run)
            print(f"mix apply: {len(ch)} sfx cue(s) {'would change' if a.dry_run else 'changed'}"
                  + (f" ({', '.join(ch[:5])}{'…' if len(ch) > 5 else ''})" if ch else " (already applied)"))
            return 0
        r = audibility(proj, p, (proj / a.render) if a.render else None)
        (proj / "review").mkdir(exist_ok=True)
        write_atomic(proj / "review" / "audibility.json", json.dumps(r, indent=1) + "\n")
        write_atomic(proj / "review" / "audibility.md", aud_md(r))
        c = r["counts"]
        print(json.dumps(r, indent=1) if a.json else
              f"audibility: {c['UNMASKED']} unmasked, {c['AUDIBLE']} audible, {c['MASKED']} masked of {len(r['cues'])}; "
              f"{len(r['pauses'])} voice pauses ≥ {p['pause_s']} s · review/audibility.md")
        if r["fail"]:
            print(f"FAIL: more than {p['max_masked']:.0%} of cues are masked by the voice.\n  fix: run `xv mix {proj.name} solve` "
                  f"then `apply`; or move cues into the {len(r['pauses'])} voice pauses listed in review/audibility.md",
                  file=sys.stderr)
            return 1
        return 0
    except MixError as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
