# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["faster-whisper>=1.1", "av<19"]  # faster-whisper 1.2.1 fails on PyAV 19 (metadata_errors)
# ///
"""Local word-level transcription with faster-whisper — run by words.py through `uv run`.

    uv run transcribe_local.py --audio <16k mono flac/wav> --out <words.json> [--model small] [--language en]

Writes {"words": [{"w", "start", "end", "speaker", "conf"}]}. The first run downloads the
model (~half a GB for `small`). CPU int8 on Apple Silicon does roughly 5-8x
realtime with `small`; `base` is faster and noticeably worse on names.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="small")
    ap.add_argument("--language", default=None)
    args = ap.parse_args()

    from faster_whisper import WhisperModel

    t0 = time.time()
    print(f"loading whisper {args.model} (downloads on first use)", flush=True)
    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        args.audio, language=args.language, word_timestamps=True, vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 300}, beam_size=5, condition_on_previous_text=False,
    )
    words = []
    n_seg = 0
    for seg in segments:
        n_seg += 1
        for w in seg.words or []:
            text = (w.word or "").strip()
            if not text:
                continue
            words.append({"w": text, "start": round(float(w.start), 3), "end": round(float(w.end), 3),
                          "speaker": None, "conf": round(float(w.probability), 3)})
        if n_seg % 50 == 0:
            print(f"  {n_seg} segments · {words[-1]['end'] if words else 0:.0f}s", flush=True)
    for a, b in zip(words, words[1:]):
        if a["end"] > b["start"]:
            a["end"] = round(max(a["start"] + 0.05, b["start"]), 3)
    out = {"provider": "local", "model": f"faster-whisper/{args.model}", "language": info.language, "words": words}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False))
    print(f"{len(words)} words · language {info.language} · {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
