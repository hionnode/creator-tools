#!/usr/bin/env python3
"""Screen sound effects before anyone has to listen (idea seen in motion-video-kit, our own ffmpeg-only code).

    python3 sfxscreen.py [files…] [--role ui|transition|impact] [--json]      (xv sfx-screen)

Per file: active length and rise (10 ms RMS envelope, active = above 5 % of its peak), and the share of energy below
150 Hz (rumble, boom) and above 6 kHz (hiss, click), measured as band-filtered mean power over full-band mean power.
Also where the hit is (backlog #3): `peak_ms`, the centre of the loudest 5 ms RMS window (1 ms hop) from the file's start,
and `onset_ms`, the start of the first 5 ms window within 30 dB of that peak. `mix.py` moves each cue earlier by
`peak_ms` so the peak, not the file's first sample, lands on the cue time.

The rules depend on what the sound is for, because a low knock is supposed to be low:
  ui          ticks, pops, clicks      reject: >50 % below 150 Hz, >40 % above 6 kHz
  transition  whooshes, air passes     reject: >50 % below 150 Hz, longer than 0.8 s; note a rise outside 80–400 ms
  impact      thumps, stamps, hits     reject: >40 % above 6 kHz; low energy expected (reported, not judged)
The roles of our generated kit sounds are known (ROLES); other files default to ui unless --role says otherwise.

Limits: the band shares use ffmpeg's 2-pole filters (applied twice), so they are estimates with soft edges, good for
screening, not for mastering. Taste still needs a listen; this only removes the obvious failures first.
"""
import argparse
import array
import json
import math
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SR = 44100
ROLES = {"tick": "ui", "pop": "ui", "whoosh": "transition", "thump": "impact", "stamp": "impact"}
RULES = {"low_max": 0.50, "high_max": 0.40, "long_max": 0.8, "rise": (80, 400)}


def mean_db(path: Path, af: str = "") -> float:
    chain = (af + "," if af else "") + "volumedetect"
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", chain, "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", err)
    return -200.0 if not m or m[1] == "-inf" else float(m[1])


def samples(path: Path, sr: int = SR) -> list[float]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = array.array("h")
    a.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    return [x / 32768 for x in a]


def envelope(y: list[float], win: int = SR // 100) -> list[float]:
    return [math.sqrt(sum(v * v for v in y[i:i + win]) / win) for i in range(0, max(1, len(y) - win + 1), win)]


def shape(y: list[float]) -> dict:
    env = envelope(y)
    if not env or max(env) == 0:
        return {"seconds": 0.0, "rise_ms": 0.0}
    pk = max(env)
    act = [i for i, e in enumerate(env) if e > pk * 0.05]
    return {"seconds": round((act[-1] - act[0] + 1) / 100, 3), "rise_ms": round((env.index(pk) - act[0]) * 10, 0)}


def window_rms(y: list[float], win: int, hop: int) -> list[float]:
    """RMS of each `win`-sample window, stepping `hop` samples (prefix sums; the last window may be partial)."""
    acc = [0.0]
    for v in y:
        acc.append(acc[-1] + v * v)
    n = len(y)
    return [math.sqrt((acc[min(n, i + win)] - acc[i]) / win) for i in range(0, max(1, n - win + 1), hop)] if n else []


def hit_times(y: list[float], sr: int = SR) -> dict:
    """{peak_ms, onset_ms}: the centre of the loudest 5 ms window (1 ms hop) and the start of the first window within
    30 dB of it. Pure; a silent or empty file gives zeros."""
    hop, win = max(1, sr // 1000), max(1, sr // 200)
    env = window_rms(y, win, hop)
    if not env or max(env) == 0:
        return {"peak_ms": 0.0, "onset_ms": 0.0}
    pk = max(env)
    i_pk = env.index(pk)
    i_on = next(i for i, e in enumerate(env) if e >= pk * 10 ** (-30 / 20))
    return {"peak_ms": round((i_pk * hop + win / 2) * 1000 / sr, 1), "onset_ms": round(i_on * hop * 1000 / sr, 1)}


def judge(role: str, r: dict) -> list[str]:
    why = []
    if role in ("ui", "transition") and r["low_share"] > RULES["low_max"]:
        why.append(f"boomy: {r['low_share']:.0%} below 150 Hz")
    if role in ("ui", "impact") and r["high_share"] > RULES["high_max"]:
        why.append(f"hissy/clicky: {r['high_share']:.0%} above 6 kHz")
    if role == "transition" and r["seconds"] > RULES["long_max"]:
        why.append(f"long: {r['seconds']} s")
    return why


def notes(role: str, r: dict) -> list[str]:
    lo, hi = RULES["rise"]
    n = []
    if role == "transition" and not lo <= r["rise_ms"] <= hi:
        n.append(f"rise {r['rise_ms']:.0f} ms (gentle is {lo}–{hi})")
    if role == "impact":
        n.append(f"{r['low_share']:.0%} below 150 Hz (expected for a knock)")
    return n


def screen(path: Path, role: str | None = None) -> dict:
    role = role or ROLES.get(path.stem, "ui")
    full = mean_db(path)
    low = mean_db(path, "lowpass=f=150,lowpass=f=150")
    high = mean_db(path, "highpass=f=6000,highpass=f=6000")
    y = samples(path)
    r = {"file": str(path), "role": role, **shape(y), **hit_times(y),
         "low_share": round(min(1.0, 10 ** ((low - full) / 10)), 3), "high_share": round(min(1.0, 10 ** ((high - full) / 10)), 3)}
    r["reject"] = judge(role, r)
    r["notes"] = notes(role, r)
    r["verdict"] = "REJECT" if r["reject"] else "ok"
    return r


def main() -> None:
    ap = argparse.ArgumentParser(description="screen sound effects by role (ui, transition, impact)")
    ap.add_argument("files", nargs="*", help="audio files (default: the kit's generated sounds, kit/sfx/*.wav)")
    ap.add_argument("--role", choices=["ui", "transition", "impact"], default=None, help="override the role for every file")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    files = [Path(f) for f in a.files] or sorted((HERE / "kit" / "sfx").glob("*.wav"))
    rows = [screen(f, a.role) for f in files]
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            detail = "; ".join(r["reject"] + r["notes"])
            print(f"{Path(r['file']).name:14} {r['role']:10} {r['seconds']:5.2f} s  rise {r['rise_ms']:4.0f} ms  "
                  f"peak {r['peak_ms']:5.1f} ms  onset {r['onset_ms']:5.1f} ms  "
                  f"<150 Hz {r['low_share']:4.0%}  >6 kHz {r['high_share']:4.0%}  {r['verdict']}{'  · ' + detail if detail else ''}")
    sys.exit(1 if any(r["reject"] for r in rows) else 0)


if __name__ == "__main__":
    main()
