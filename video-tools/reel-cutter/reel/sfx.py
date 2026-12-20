"""Sound effects synthesized in code: whoosh, pop, click, thump.

Stdlib only (`wave`, `math`, a seeded `random.Random`), so every render gets byte-identical files and there is no
licence to track. 48 kHz mono 16-bit. Written once per name into a cache directory and reused.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

RATE = 48_000
SEED = 16          


def _whoosh(rng: random.Random) -> list[float]:
    """0.45 s of noise through a one-pole low-pass whose cutoff sweeps up then down, under a rise-and-fall envelope."""
    n = int(RATE * 0.45)
    out, y = [], 0.0
    for i in range(n):
        p = i / n
        cutoff = 300 + 5200 * math.sin(math.pi * p) ** 2
        a = 1 - math.exp(-2 * math.pi * cutoff / RATE)
        y += a * (rng.uniform(-1, 1) - y)
        env = math.sin(math.pi * p) ** 1.5
        out.append(y * env * 1.6)
    return out


def _pop(rng: random.Random) -> list[float]:
    """90 ms sine with a pitch drop 900 → 280 Hz and an exponential decay."""
    n, ph, out = int(RATE * 0.09), 0.0, []
    for i in range(n):
        t = i / RATE
        f = 280 + 620 * math.exp(-t * 45)
        ph += 2 * math.pi * f / RATE
        out.append(math.sin(ph) * math.exp(-t * 38) * (min(1.0, i / 48)))
    return out


def _click(rng: random.Random) -> list[float]:
    """30 ms: a 3 ms noise burst over a decaying 2 kHz tone."""
    n, out = int(RATE * 0.03), []
    for i in range(n):
        t = i / RATE
        burst = rng.uniform(-1, 1) * (1 - t / 0.003) if t < 0.003 else 0.0
        out.append(0.6 * burst + 0.5 * math.sin(2 * math.pi * 2000 * t) * math.exp(-t * 180))
    return out


def _thump(rng: random.Random) -> list[float]:
    """250 ms, 70 → 45 Hz sine with a fast attack and decay."""
    n, ph, out = int(RATE * 0.25), 0.0, []
    for i in range(n):
        t = i / RATE
        ph += 2 * math.pi * (45 + 25 * math.exp(-t * 20)) / RATE
        out.append(math.sin(ph) * math.exp(-t * 14) * min(1.0, i / 96))
    return out


VOICES = {"whoosh": _whoosh, "pop": _pop, "click": _click, "thump": _thump}


def synth(name: str) -> list[float]:
    return VOICES[name](random.Random(f"{SEED}:{name}"))


def ensure(name: str, cache: Path) -> Path:
    """The WAV for `name` in `cache`, written on first use, peak-normalised to −1 dBFS."""
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / f"{name}.wav"
    if dest.exists():
        return dest
    s = synth(name)
    peak = max(abs(x) for x in s) or 1.0
    k = 10 ** (-1 / 20) / peak
    tmp = dest.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, x * k)) * 32767)) for x in s))
    tmp.replace(dest)
    return dest
