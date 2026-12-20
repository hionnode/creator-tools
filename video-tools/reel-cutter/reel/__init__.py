"""reel-cutter: turn a horizontal YouTube video into vertical reels.

Stdlib only. The one third-party dependency (mediapipe, for face tracking)
lives in scripts/plan_framing.py as a uv script and is called as a subprocess,
so everything else keeps working when it is missing.
"""

__version__ = "0.3.0"
