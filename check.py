#!/usr/bin/env python3
"""Look at this computer and say what you can do now. It installs nothing and changes nothing."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

FULL_FFMPEG = ("/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg", "/usr/local/opt/ffmpeg-full/bin/ffmpeg")
MIN = {"node": (22, 23), "pnpm": (10, 0)}      # older pnpm skips files the carousel maker needs
FIRST = [
    ("Plan a reel and write your lines", "content-calendar", []),
    ("Look at your clips and get better at filming", "shoot-coach", ["ffmpeg"]),
    ("Ten minutes of speaking practice", "voice-training", ["uv", "ffmpeg"]),
]
LATER = [
    ("Cut your takes into a reel here, not on your phone", "video-tools/reel-editor", ["Python 3.11", "uv", "ffmpeg for video"]),
    ("Pull clips out of a long video", "video-tools/reel-cutter", ["Python 3.11", "uv", "ffmpeg for video", "yt-dlp"]),
    ("Slides for LinkedIn and Instagram", "carousel-maker", ["node", "pnpm"]),
    ("Narrated motion graphics", "video-tools/explainer-engine", ["Python 3.11", "uv", "ffmpeg for video", "node"]),
]
HOW = {"Python 3.11": "python.org/downloads", "uv": "brew install uv", "ffmpeg": "brew install ffmpeg-full",
       "ffmpeg for video": "brew install ffmpeg-full; the plain one can't do captions", "yt-dlp": "brew install yt-dlp",
       "node": "nodejs.org, version 22.23 or later", "pnpm": "pnpm.io/installation, version 10 or later"}


def ffmpegs():
    return [x for x in (shutil.which("ffmpeg"), *FULL_FFMPEG) if x and Path(x).exists()]


def has(name):
    if name == "Python 3.11":
        return sys.version_info >= (3, 11)
    if name == "ffmpeg":
        return bool(ffmpegs())
    if name == "ffmpeg for video":
        for x in ffmpegs():
            out = subprocess.run([x, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
            if " ass " in out and " zscale " in out:
                return True
        return False
    if not shutil.which(name):
        return False
    if name not in MIN:
        return True
    try:
        v = subprocess.run([name, "--version"], capture_output=True, text=True, timeout=10).stdout.strip().lstrip("v")
        return tuple(int(x) for x in v.split(".")[:2]) >= MIN[name]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def main():
    if sys.version_info < (3, 9):
        print("Python 3.9 or later is needed. You have " + sys.version.split()[0])
        return 1
    everything = FIRST + LATER
    have = {n: has(n) for _, _, needs in everything for n in needs}
    can = lambda row: all(have[n] for n in row[2])
    print("You can start now:")
    for what, folder, _ in filter(can, everything):
        print(f"  {what}  ({folder})")
    for head, rows in (("When you get to it, these need something first:", FIRST), ("Not needed for a first reel:", LATER)):
        rows = [r for r in rows if not can(r)]
        if rows:
            print("\n" + head)
        for what, _, needs in rows:
            gaps = [n for n in needs if not have[n]]
            print(f"  {what}: " + ("; ".join(f"{n} ({HOW[n]})" for n in gaps) if rows[0] in FIRST or "--all" in sys.argv else "needs " + ", ".join(gaps)))
    if not all(map(can, LATER)) and "--all" not in sys.argv:
        print("\nHow to install those: python3 check.py --all")
    if not all(have.values()) and not shutil.which("brew") and sys.platform == "darwin":
        print("\n\"brew\" is Homebrew, a free installer for the Mac: https://brew.sh")
    if not shutil.which("claude"):
        print("\nClaude Code is missing: https://claude.com/claude-code")
    return 0


if __name__ == "__main__":
    sys.exit(main())
