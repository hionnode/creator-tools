#!/usr/bin/env python3
"""Build a synthetic two-person podcast with known speaker turns, for the angle prep.

    python3 scripts/make_test_podcast.py <folder>

macOS `say` + ffmpeg. Two voices take turns; a two-channel recorder has one lav per person (each hears the other
20 dB down, as lavs do); two cameras each hear the room mix and start at known offsets. Prints the expected turns
(recorder time) and offsets as JSON.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

LINES = [("A", "Welcome to the show. Today my guest has spent ten years building databases that never lose a byte."),
         ("B", "Thanks for having me. It is mostly about being paranoid in the right places."),
         ("A", "Where does that paranoia start?"),
         ("B", "With the backups. Nobody tests a restore until the day they need one, and by then it is too late."),
         ("A", "So what do you do on day one?"),
         ("B", "Restore last night's backup into a scratch machine, every single morning, and page someone if it fails.")]
VOICES = {"A": "Daniel", "B": "Samantha"}
GAP = 0.6
LEAD = 2.0
OFFSETS = {"CAM_A.MP4": 0.0, "CAM_B.MP4": 1.3}


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def dur(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True, check=True).stdout
    return float(out)


def main() -> int:
    d = Path(sys.argv[1]).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / ".tmp"
    tmp.mkdir(exist_ok=True)
    t, turns, parts = LEAD, [], {"A": [], "B": []}
    for i, (who, text) in enumerate(LINES):
        p = tmp / f"{i}.wav"
        voice = VOICES[who]
        try:
            subprocess.run(["say", "-v", voice, "-o", str(p), "--file-format=WAVE", "--data-format=LEI16@22050", text], check=True, capture_output=True)
        except subprocess.CalledProcessError:
            subprocess.run(["say", "-o", str(p), "--file-format=WAVE", "--data-format=LEI16@22050", text], check=True)
        n = dur(p)
        turns.append({"who": who, "a": round(t, 2), "b": round(t + n, 2)})
        parts[who].append((t, p))
        t += n + GAP
    total = t + 2.0
    # one track per voice: each line placed at its time
    tracks = {}
    for who, items in parts.items():
        ins, fil = [], []
        for k, (at, p) in enumerate(items):
            ins += ["-i", str(p)]
            fil.append(f"[{k}]aresample=48000,adelay={int(at * 1000)}:all=1[d{k}]")
        fil.append("".join(f"[d{k}]" for k in range(len(items))) + f"amix=inputs={len(items)}:normalize=0,apad,atrim=0:{total:.3f}[o]")
        out = tmp / f"voice_{who}.wav"
        ff(*ins, "-filter_complex", ";".join(fil), "-map", "[o]", "-ar", "48000", "-ac", "1", str(out))
        tracks[who] = out
    # the recorder: ch1 = A's lav (A loud, B −20 dB), ch2 = B's lav; plus a little hiss each
    ff("-i", str(tracks["A"]), "-i", str(tracks["B"]), "-f", "lavfi", "-i", f"anoisesrc=d={total:.3f}:c=white:seed=4:a=0.004",
       "-filter_complex", "[0]asplit[a1][a2];[1]asplit[b1][b2];[2]asplit[n1][n2];"
       "[b1]volume=0.1[bq];[a2]volume=0.1[aq];"
       "[a1][bq][n1]amix=inputs=3:normalize=0[l];[b2][aq][n2]amix=inputs=3:normalize=0[r];[l][r]join=inputs=2:channel_layout=stereo[o]",
       "-map", "[o]", "-ar", "48000", "-c:a", "pcm_s16le", str(d / "ZOOM0012.WAV"))
    # the room mix both cameras hear
    room = tmp / "room.wav"
    ff("-i", str(tracks["A"]), "-i", str(tracks["B"]), "-f", "lavfi", "-i", f"anoisesrc=d={total + 5:.3f}:c=pink:seed=9:a=0.01",
       "-filter_complex", "[0][1]amix=inputs=2:normalize=0,apad[m];[m][2]amix=inputs=2:duration=shortest:normalize=0[o]",
       "-map", "[o]", "-ar", "48000", "-ac", "1", str(room))
    for name, off in OFFSETS.items():
        size, src = ("1920x1080", "testsrc2") if name == "CAM_A.MP4" else ("1920x1080", "testsrc")
        ff("-f", "lavfi", "-i", f"{src}=size={size}:rate=25:duration={total - off:.3f}", "-ss", f"{off:.3f}", "-i", str(room),
           "-t", f"{total - off:.3f}", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
           "-metadata", "creation_time=2026-09-21T15:00:00.000000Z", str(d / name))
    for p in tmp.iterdir():
        p.unlink()
    tmp.rmdir()
    print(json.dumps({"folder": str(d), "turns": turns, "expect_offsets": OFFSETS, "total": round(total, 2)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
