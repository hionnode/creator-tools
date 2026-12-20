# /// script
# requires-python = ">=3.11,<3.13"   # newer Pythons may have no ready-made packages, and uv then compiles them
# dependencies = ["scenedetect>=0.7,<0.8", "numpy>=1.26"]   # scenedetect brings opencv-python
# [tool.uv]
# no-build = true   # never compile OpenCV: take the newest version with a ready-made package
# ///
"""Shot boundaries with PySceneDetect — writes analysis/shots.json in the same shape ingest.shots() produces.

Run with `uv run scripts/detect_scenes.py --video <proxy.mp4> --out <shots.json> [--detector adaptive|content|hash]
[--min-shot 0.5] [--fades]`. reel/ingest.py calls this when `uv` is present and falls back to ffmpeg's `scdet`
filter if it fails, so a broken install degrades the shot list, never the run.

Why PySceneDetect over `select='gt(scene,0.25)'`: AdaptiveDetector compares each frame's HSV change with a rolling
window of its neighbours, so a pan, a zoom or a lighting shift does not read as a cut the way a fixed threshold
does; `--fades` adds ThresholdDetector for fade-to-black/white, which scdet misses. Both run on the 720p proxy
(downscaled internally) at roughly 3–6× real time on a laptop CPU.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from scenedetect import AdaptiveDetector, ContentDetector, HashDetector, SceneManager, ThresholdDetector, open_video


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--detector", default="adaptive", choices=("adaptive", "content", "hash"))
    ap.add_argument("--min-shot", type=float, default=0.5, help="seconds; shorter shots merge into the previous one")
    ap.add_argument("--fades", action="store_true", help="also detect fade in/out (ThresholdDetector)")
    ap.add_argument("--threshold", type=float, help="detector threshold override (adaptive 3.0 · content 27 · hash 0.395)")
    args = ap.parse_args()

    t0 = time.time()
    video = open_video(args.video)
    fps = float(video.frame_rate)
    duration = float(video.duration.seconds) if video.duration else 0.0
    min_len = max(1, int(round(args.min_shot * fps)))
    if args.detector == "adaptive":
        det = AdaptiveDetector(adaptive_threshold=args.threshold or 3.0, min_scene_len=min_len)
    elif args.detector == "content":
        det = ContentDetector(threshold=args.threshold or 27.0, min_scene_len=min_len)
    else:
        det = HashDetector(threshold=args.threshold or 0.395, min_scene_len=min_len)
    sm = SceneManager()
    sm.add_detector(det)
    if args.fades:
        sm.add_detector(ThresholdDetector(threshold=12, min_scene_len=min_len, fade_bias=0.0))
    sm.auto_downscale = True
    sm.detect_scenes(video=video, show_progress=False)
    scenes = sm.get_scene_list()

    cuts = [0.0]
    for start, _end in scenes:
        s = round(start.seconds, 3)
        if s - cuts[-1] >= args.min_shot:
            cuts.append(s)
    shots = []
    for i, s in enumerate(cuts):
        e = cuts[i + 1] if i + 1 < len(cuts) else round(duration, 3)
        shots.append({"id": f"s{i + 1:03d}", "start": s, "end": e})
    data = {"method": "pyscenedetect", "detector": args.detector, "fades": bool(args.fades), "min_shot": args.min_shot,
            "fps": round(fps, 3), "seconds": round(time.time() - t0, 1), "shots": shots}
    Path(args.out).write_text(json.dumps(data))
    print(json.dumps({"shots": len(shots), "seconds": data["seconds"], "detector": args.detector}), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
