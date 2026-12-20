# /// script
# requires-python = ">=3.10,<3.13"   # newer Pythons may have no ready-made packages, and uv then compiles them
# dependencies = ["numpy>=1.26"]
# ///
"""Find where each recording sits against a reference by its sound: GCC-PHAT cross-correlation.

    uv run scripts/sync_audio.py '{"ref": "a.wav", "others": {"s002": "b.wav"}, "guesses": {"s002": 12.4}}'

Inputs are 16 kHz mono WAVs (reel/shoot.py extracts them). GCC-PHAT whitens the cross-spectrum so the peak comes
from shared *timing*, not shared timbre — a lav, a camera mic and a phone hear the same clap very differently. We
correlate up to the first 5 minutes, search ±60 s around the creation-time guess (or ±10 min without one), and
report `offset` (seconds: where `other` starts on the reference's timeline) and `conf` (peak ÷ median of the
correlation magnitude; ≥ 4 is a clear match, ~1–2 is noise). Prints one JSON object {id: {offset, conf}}.
"""
from __future__ import annotations

import json
import sys
import wave

import numpy as np

SR = 16000
WINDOW_S = 300.0


def load(path: str, seconds: float) -> np.ndarray:
    with wave.open(path, "rb") as w:
        n = min(w.getnframes(), int(seconds * w.getframerate()))
        raw = w.readframes(n)
        width = w.getsampwidth()
    dtype = {1: np.int8, 2: np.int16, 4: np.int32}[width]
    x = np.frombuffer(raw, dtype=dtype).astype(np.float64)
    return x - x.mean() if x.size else x


def gcc_phat(ref: np.ndarray, other: np.ndarray, lo: float, hi: float) -> tuple[float, float]:
    """Lag (s) such that other[t] ≈ ref[t + lag], searched in [lo, hi]; and the peak's confidence."""
    n = 1 << int(np.ceil(np.log2(len(ref) + len(other))))
    R = np.fft.rfft(ref, n) * np.conj(np.fft.rfft(other, n))
    R /= np.abs(R) + 1e-12
    cc = np.fft.irfft(R, n)
    cc = np.concatenate((cc[-(len(other) - 1):], cc[:len(ref)]))   # lags from -(len(other)-1) … len(ref)-1
    lags = np.arange(-(len(other) - 1), len(ref)) / SR
    m = (lags >= lo) & (lags <= hi)
    if not m.any():
        return 0.0, 0.0
    idx = np.flatnonzero(m)
    mag = np.abs(cc[idx])
    k = int(np.argmax(mag))
    conf = float(mag[k] / (np.median(mag) + 1e-12))
    # parabolic refinement to sub-sample
    j = idx[k]
    if 0 < j < len(cc) - 1:
        y0, y1, y2 = abs(cc[j - 1]), abs(cc[j]), abs(cc[j + 1])
        d = (y0 - y2) / (2 * (y0 - 2 * y1 + y2) + 1e-12)
        return float(lags[j] + d / SR), conf
    return float(lags[j]), conf


def main() -> int:
    a = json.loads(sys.argv[1])
    ref = load(a["ref"], WINDOW_S * 3)
    out = {}
    for sid, path in a["others"].items():
        g = a.get("guesses", {}).get(sid)
        lo, hi = (g - 60, g + 60) if g is not None else (-600.0, 600.0)
        other = load(path, WINDOW_S)
        if ref.size < SR or other.size < SR:
            out[sid] = {"offset": None, "conf": 0.0}
            continue
        lag, conf = gcc_phat(ref, other, lo, hi)
        out[sid] = {"offset": round(lag, 4), "conf": round(conf, 2)}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
