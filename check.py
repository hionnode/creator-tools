#!/usr/bin/env python3
"""Look at this computer and say which tools are ready. It installs nothing and changes nothing."""
import shutil
import subprocess
import sys

MIN = {"node": (22, 23), "pnpm": (10, 0)}      # older pnpm skips files the carousel maker needs
TOOLS = [
    ("content-calendar", [], "plan your reels"),
    ("shoot-coach", ["ffmpeg"], "learn to film in your own places"),
    ("voice-training", ["uv", "ffmpeg"], "ten minutes of speaking practice"),
    ("video-tools/reel-editor", ["python 3.11", "uv", "ffmpeg"], "cut your own takes into a reel"),
    ("carousel-maker", ["node", "pnpm"], "slides for LinkedIn and Instagram"),
]
HOW = {"python 3.11": "https://www.python.org/downloads/ (this ran on " + sys.version.split()[0] + ")", "uv": "https://docs.astral.sh/uv/", "ffmpeg": "https://ffmpeg.org/download.html (Mac: brew install ffmpeg)",
       "node": "https://nodejs.org/ (version 22.23 or later)", "pnpm": "https://pnpm.io/installation (version 10 or later)"}


def has(name):
    if name == "python 3.11":
        return sys.version_info >= (3, 11)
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
    have = {n: has(n) for _, needs, _ in TOOLS for n in needs}
    for name, needs, what in TOOLS:
        missing = [n for n in needs if not have[n]]
        print(f"{'ready  ' if not missing else 'missing'}  {name:<30} {what}")
        for n in missing:
            print(f"           needs {n}: {HOW[n]}")
    print("\nClaude Code is " + ("here." if shutil.which("claude") else "missing: https://claude.com/claude-code"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
