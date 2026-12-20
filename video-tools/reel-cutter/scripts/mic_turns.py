# /// script
# requires-python = ">=3.10,<3.13"   # newer Pythons may have no ready-made packages, and uv then compiles them
# dependencies = ["numpy>=1.26"]
# ///
"""Who is talking, from one mic per person: per-mic energy in 100 ms windows → turns on the shoot timeline.

    uv run scripts/mic_turns.py '{"mics": {"<id>": {"path": "a.wav", "start": -0.6}, ...}, "min_turn": 1.5}'

Each mic's windows are compared in dB against its own noise floor (the 20th percentile), so a hot mic and a quiet one
are judged alike. A window belongs to the mic ≥ 6 dB above its floor and ≥ 4 dB above every other mic's level over
its own floor; two mics both open and within 4 dB are "overlap". Silence keeps the previous speaker. Turns shorter
than `min_turn` merge into their neighbour, so a "yeah" never cuts the picture. Prints {"turns": [{mic, a, b}]}.
"""

from __future__ import annotations

import json
import sys
import wave

import numpy as np

HOP = 0.1


def load(path: str) -> tuple[np.ndarray, int]:
    with wave.open(path, "rb") as w:
        sr, n, sw = w.getframerate(), w.getnframes(), w.getsampwidth()
        raw = w.readframes(n)
    x = np.frombuffer(raw, dtype={2: np.int16, 4: np.int32}[sw]).astype(np.float32)
    return x / float(2 ** (8 * sw - 1)), sr


def main() -> int:
    cfg = json.loads(sys.argv[1])
    min_turn = float(cfg.get("min_turn", 1.5))
    ids, levels, t0s = [], [], []
    for mid, m in cfg["mics"].items():
        x, sr = load(m["path"])
        hop = int(sr * HOP)
        k = len(x) // hop
        rms = np.sqrt(np.mean(x[: k * hop].reshape(k, hop) ** 2, axis=1) + 1e-12)
        db = 20 * np.log10(rms)
        ids.append(mid)
        levels.append(db - np.percentile(db, 20))
        t0s.append(float(m["start"]))
    t_start = min(t0s)
    t_end = max(t + len(l) * HOP for t, l in zip(t0s, levels))
    n = int((t_end - t_start) / HOP)
    grid = np.full((len(ids), n), -60.0)
    for i, (t, l) in enumerate(zip(t0s, levels)):
        o = int(round((t - t_start) / HOP))
        grid[i, o:o + len(l)] = l[: n - o]
    who: list[str | None] = []
    prev = None
    for j in range(n):
        col = grid[:, j]
        order = np.argsort(-col)
        top = order[0]
        if col[top] < 6:
            who.append(prev)
            continue
        if len(ids) > 1 and col[order[1]] >= 6 and col[top] - col[order[1]] < 4:
            cur = "overlap"
        else:
            cur = ids[top]
        who.append(cur)
        prev = cur
    turns = []
    for j, w in enumerate(who):
        t = t_start + j * HOP
        if w is None:
            continue
        if turns and turns[-1]["mic"] == w:
            turns[-1]["b"] = t + HOP
        else:
            turns.append({"mic": w, "a": t, "b": t + HOP})
    changed = True
    while changed and len(turns) > 1:
        changed = False
        for i, tr in enumerate(turns):
            if tr["b"] - tr["a"] < min_turn:
                nb = turns[i - 1] if i > 0 else turns[i + 1]
                nb["a"], nb["b"] = min(nb["a"], tr["a"]), max(nb["b"], tr["b"])
                turns.pop(i)
                merged = []
                for x in turns:
                    if merged and merged[-1]["mic"] == x["mic"]:
                        merged[-1]["b"] = x["b"]
                    else:
                        merged.append(x)
                turns[:] = merged
                changed = True
                break
    print(json.dumps({"turns": [{"mic": t["mic"], "a": round(t["a"], 2), "b": round(t["b"], 2)} for t in turns]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
