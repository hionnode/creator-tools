#!/usr/bin/env python3
"""Build a small synthetic shoot with known answers, for the prep guardrails (evals G11) and by hand.

    python3 scripts/make_test_shoot.py <folder>

Stdlib + ffmpeg. One shared sound (pink noise, seed 7) is heard by three devices at known offsets, so the audio
sync has a right answer; the rest exercise the device rules in reel/shoot.py:

    C0001.MP4                 camera A, 25 fps, 80 s — the reference (starts at 0)
    IMG_4412.MOV              "iPhone" (make=Apple), 30 fps, 60 s, starts +1.84 s
    ZOOM0007.WAV              lav recorder, starts −0.62 s, its own hiss + a low-pass
    GX010045.MP4 GX020045.MP4 GoPro recording 0045 in two chapters, 60 fps, its own sound
    DJI_0042.MP4 + .SRT       drone, 29.97 fps, silent, telemetry sidecar
    VID_…_00_001.insv + LRV_… 360 camera + its proxy

Prints the expected offsets as JSON.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

EXPECT = {"IMG_4412.MOV": 1.84, "ZOOM0007.WAV": -0.62}
# The talking head speaks this script (macOS `say`), with two retakes and a long pause the speech prep must find:
# the half sentence "So the reason the migration failed was, no wait." and the first "The backups had never run."
SCRIPT = ("Hi, welcome back. Today I want to talk about why the migration failed. "
          "So the reason the migration failed was, no wait. [[slnc 600]] So the reason the migration failed is simple. "
          "Nobody owned the cron job. [[slnc 2600]] Here is what the dashboard looked like that morning. "
          "The backups had never run. [[slnc 500]] The backups had never run, not once. That was the moment we knew.")
EXPECT_RETAKES = ["So the reason the migration failed was", "The backups had never run."]


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def main() -> int:
    d = Path(sys.argv[1]).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    base = d / ".base.wav"
    noise = d / ".noise.wav"
    ff("-f", "lavfi", "-i", "anoisesrc=d=95:c=pink:seed=7:a=0.08", "-ar", "48000", "-ac", "1", str(noise))
    speech = d / ".speech.wav"
    if shutil.which("say"):
        # the speech starts 5 s in and repeats until the 95 s bed is full
        subprocess.run(["say", "-o", str(speech), "--file-format=WAVE", "--data-format=LEI16@22050", SCRIPT], check=True)
        ff("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono:d=5", "-i", str(speech), "-i", str(noise),
           "-filter_complex", "[0][1]concat=n=2:v=0:a=1[sp];[sp]apad[sq];[sq][2]amix=inputs=2:duration=shortest:normalize=0[o]",
           "-map", "[o]", "-t", "95", "-ar", "48000", "-ac", "1", str(base))
        speech.unlink()
    else:
        shutil.copy(noise, base)
    noise.unlink()
    t0 = "2026-09-20T10:00:00.000000Z"
    # camera A: base from 0
    ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=80", "-i", str(base), "-t", "80",
       "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
       "-metadata", f"creation_time={t0}", str(d / "C0001.MP4"))
    # iPhone: base from 1.84 s → it started 1.84 s after camera A
    ff("-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=60", "-ss", "1.84", "-i", str(base), "-t", "60",
       "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
       "-metadata", "com.apple.quicktime.make=Apple", "-metadata", "com.apple.quicktime.model=iPhone 15 Pro",
       "-metadata", "creation_time=2026-09-20T10:00:02.000000Z", "-movflags", "use_metadata_tags", str(d / "IMG_4412.MOV"))
    # lav: 0.62 s of its own hiss, then base; low-passed, with hiss mixed under → it started 0.62 s before camera A
    ff("-f", "lavfi", "-i", "anoisesrc=d=0.62:c=white:seed=3:a=0.05", "-i", str(base),
       "-f", "lavfi", "-i", "anoisesrc=d=96:c=white:seed=5:a=0.03",
       "-filter_complex", "[0][1]concat=n=2:v=0:a=1[s];[s]lowpass=f=3500[l];[l][2]amix=inputs=2:duration=first:normalize=0[o]",
       "-map", "[o]", "-t", "90", "-ar", "48000", "-ac", "1", str(d / "ZOOM0007.WAV"))
    # GoPro recording 0045, two chapters, its own sound
    for ch, dur, st in ((1, 20, "10:05:00"), (2, 10, "10:05:20")):
        ff("-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=60:duration={dur}", "-f", "lavfi",
           "-i", f"anoisesrc=d={dur}:c=brown:seed={10 + ch}:a=0.3", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
           "-metadata", f"creation_time=2026-09-20T{st}.000000Z", str(d / f"GX0{ch}0045.MP4"))
    # DJI drone, silent, 29.97, with telemetry
    ff("-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30000/1001:duration=15", "-c:v", "libx264", "-preset", "ultrafast",
       "-an", "-metadata", "creation_time=2026-09-20T10:07:00.000000Z", str(d / "DJI_0042.MP4"))
    lines = []
    for i in range(3):
        lines.append(f"{i + 1}\n00:00:0{i},000 --> 00:00:0{i + 1},000\nFrameCnt: {i * 30}, DiffTime: 33ms\n"
                     f"[iso : 100] [shutter : 1/500.0] [latitude: 10.0{i}46] [longitude: 20.0{i}12] [rel_alt: 4{i}.300 abs_alt: 100.1]\n")
    (d / "DJI_0042.SRT").write_text("\n".join(lines))
    # Insta360: an .insv (an MP4 inside) and its low-res proxy
    ff("-f", "lavfi", "-i", "testsrc2=size=1440x720:rate=30:duration=12", "-f", "lavfi", "-i", "anoisesrc=d=12:c=pink:seed=21:a=0.2",
       "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-f", "mp4",
       "-metadata", "creation_time=2026-09-20T10:09:00.000000Z", str(d / "VID_20260920_100900_00_001.insv"))
    ff("-f", "lavfi", "-i", "testsrc2=size=720x360:rate=30:duration=12", "-c:v", "libx264", "-preset", "ultrafast", "-f", "mp4",
       str(d / "LRV_20260920_100900_01_001.lrv"))
    base.unlink()
    print(json.dumps({"folder": str(d), "expect_offsets": EXPECT, "expect_retakes": EXPECT_RETAKES if shutil.which("say") else []}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
