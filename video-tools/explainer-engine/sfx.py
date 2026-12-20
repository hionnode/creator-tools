"""Synthesise the explainer SFX (stdlib only), so nothing needs a licence.

    python3 $ENGINE/sfx.py            # writes kit/sfx/{tick,whoosh,pop,thump,stamp}.wav

tick    soft UI click (clicks)                      pop     short pitch-drop blip (chips, arrivals)
whoosh  filtered noise swell (screen changes)       thump   low sine knock (gate banner)
stamp   thump + a paper slap (gate sign-off)
Peaks are normalised to −3 dBFS; the final mix sets loudness. Seeded, so every run writes identical files.
"""
import math, random, struct, wave
from pathlib import Path

SR = 48000
OUT = Path(__file__).resolve().parent / "kit" / "sfx"


def write(name: str, xs: list[float]) -> None:
    peak = max(1e-9, max(abs(x) for x in xs))
    g = 10 ** (-3 / 20) / peak
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, x * g)) * 32767)) for x in xs))


def env(i: int, n: int, a: float, r: float) -> float:
    t = i / SR
    return min(1.0, t / a) * math.exp(-t / r) if a else math.exp(-t / r)


def tick() -> list[float]:
    n, rng = int(0.05 * SR), random.Random(1)
    return [(0.6 * math.sin(2 * math.pi * 2400 * i / SR) + 0.4 * rng.uniform(-1, 1)) * env(i, n, 0.0005, 0.006) for i in range(n)]


def pop() -> list[float]:
    n, ph, out = int(0.12 * SR), 0.0, []
    for i in range(n):
        f = 280 + 620 * math.exp(-i / SR / 0.02)
        ph += 2 * math.pi * f / SR
        out.append(math.sin(ph) * env(i, n, 0.002, 0.035))
    return out


def whoosh() -> list[float]:
    n, rng, y, out = int(0.5 * SR), random.Random(2), 0.0, []
    for i in range(n):
        p = i / n
        cutoff = 300 + 3500 * math.sin(math.pi * p) ** 2
        a = 1 - math.exp(-2 * math.pi * cutoff / SR)
        y += a * (rng.uniform(-1, 1) - y)
        out.append(y * math.sin(math.pi * p) ** 1.5)
    return out


def thump() -> list[float]:
    n, ph, out = int(0.35 * SR), 0.0, []
    for i in range(n):
        f = 55 + 60 * math.exp(-i / SR / 0.03)
        ph += 2 * math.pi * f / SR
        out.append(math.sin(ph) * env(i, n, 0.003, 0.09))
    return out


def stamp() -> list[float]:
    base, rng, y = thump(), random.Random(3), 0.0
    for i in range(int(0.08 * SR)):
        y += 0.35 * (rng.uniform(-1, 1) - y)
        base[i] += 0.8 * y * env(i, 0, 0.0005, 0.018)
    return base


if __name__ == "__main__":
    for name, fn in [("tick", tick), ("pop", pop), ("whoosh", whoosh), ("thump", thump), ("stamp", stamp)]:
        write(name, fn())
        print(OUT / f"{name}.wav")
