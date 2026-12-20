#!/usr/bin/env python3
"""Render only part of a built project (item 8; Theatre.js's "focus range" as a render step).

    python3 partial.py <project> --scene s03[,s04]          # whole scenes
    python3 partial.py <project> --range 24.0-35.5          # every scene the range touches, whole
    (xv render NN --scene … | --range …)

Writes <project>/index.partial.html: the project's own index.html with only the chosen scenes' slots and their
audio (by id: vo-<scene>, sfx-<scene>-N), shifted to start at 0. Then renders it with `hyperframes render -c`,
draft quality, into renders/partial-<label>.mp4, holding the same queue lock as render_batch.py. Also writes
renders/partial-<label>.json (schema_version 1: scenes, source start/end, fingerprint). No finish step: no loudness
pass and no captions; this is for checking a fix, not for delivery.

Before and after: when renders/partial-<label>.mp4 already exists from other sources (another fingerprint),
it is kept as renders/prev-<label>.mp4 (+ .json) once the new render succeeds, so `xv review NN --render` can show
the same range before and after the fix side by side. A failed render leaves both files as they were.

Whole scenes only: a scene cut mid-way would start from a state its own timeline never renders at t = 0.
"""
import argparse
import difflib
import fcntl
import json
import re
import subprocess
import sys
from pathlib import Path

import hf  # the pinned, quiet HyperFrames CLI

HERE = Path(__file__).resolve().parent
SCHEMA_VERSION = 1
SLOT = re.compile(r'<div id="(?P<id>[\w-]+)-slot" data-composition-id="(?P=id)"[^>]*?data-start="(?P<start>-?[\d.]+)"'
                  r'[^>]*?data-duration="(?P<dur>[\d.]+)"[^>]*></div>\n?')
AUDIO = re.compile(r'<audio id="(?P<kind>vo|sfx)-(?P<rest>[\w-]+)"[^>]*?data-start="(?P<start>-?[\d.]+)"[^>]*></audio>\n?')


class PartialError(ValueError):
    pass


def select(scenes: list[dict], ids: list[str] | None = None, span: tuple[float, float] | None = None) -> list[str]:
    """Scene ids to keep, in timeline order. `ids` must all exist (did-you-mean on a typo); `span` keeps every scene
    whose [start, start + duration) overlaps [a, b)."""
    order = [s["id"] for s in scenes]
    if ids:
        for i in ids:
            if i not in order:
                near = difflib.get_close_matches(i, order, n=3)
                raise PartialError(f"no scene {i!r}" + (f"; did you mean {', '.join(near)}?" if near else f"; scenes: {', '.join(order)}"))
        return [i for i in order if i in ids]
    if span:
        a, b = span
        if b <= a:
            raise PartialError(f"range {a}-{b}: the end must be after the start")
        keep = [s["id"] for s in scenes if s["start"] < b and s["start"] + s["duration"] > a]
        if not keep:
            raise PartialError(f"range {a}-{b} touches no scene (the video is {scenes[-1]['start'] + scenes[-1]['duration']:.2f} s)")
        return keep
    raise PartialError("give --scene or --range")


def audio_scene(match: re.Match, ids: list[str]) -> str | None:
    """Which kept scene an audio element belongs to: vo-<scene> or sfx-<scene>-<n>."""
    rest = match["rest"]
    if match["kind"] == "sfx":
        rest = re.sub(r"-\d+$", "", rest)
    return rest if rest in ids else None


def rewrite(html: str, ids: list[str]) -> tuple[str, float, float]:
    """index.html → the partial page: kept slots and their audio shifted so the first kept scene starts at 0.
    Returns (html, source_start, source_end). Pure."""
    slots = {m["id"]: (float(m["start"]), float(m["dur"])) for m in SLOT.finditer(html)}
    missing = [i for i in ids if i not in slots]
    if missing:
        raise PartialError(f"not in index.html: {', '.join(missing)} (rebuild with ./xv build first)")
    t0 = min(slots[i][0] for i in ids)
    t1 = max(slots[i][0] + slots[i][1] for i in ids)
    shift = lambda m, v: m.group(0).replace(f'data-start="{v}"', f'data-start="{round(float(v) - t0, 3)}"', 1)  # noqa: E731
    out = SLOT.sub(lambda m: shift(m, m["start"]) if m["id"] in ids else "", html)
    out = AUDIO.sub(lambda m: shift(m, m["start"]) if audio_scene(m, ids) else "", out)
    out, n = re.subn(r'(<div id="root" data-composition-id="main" data-start="0" data-duration=")[\d.]+"',
                     lambda m: f'{m[1]}{round(t1 - t0, 3)}"', out, count=1)
    if not n:
        raise PartialError("index.html has no root composition to resize")
    return out, t0, t1


def write_if_changed(path: Path, text: str) -> bool:
    """Write only when the content differs (re-running on unchanged input rewrites nothing). True if written."""
    if path.exists() and path.read_text() == text:
        return False
    path.write_text(text)
    return True


def prev_path(out: Path) -> Path:
    """renders/partial-<label>.mp4 → renders/prev-<label>.mp4."""
    return out.with_name("prev-" + out.name.removeprefix("partial-"))


def keep_previous(out: Path, new_fingerprint: str) -> Path | None:
    """Move an existing partial render of the same range aside as prev-<label>.mp4 (+ .json) when it was made from
    other sources; returns the kept path, or None (no earlier render, or the same sources: nothing to compare)."""
    meta = out.with_suffix(".json")
    if not out.exists():
        return None
    old = json.loads(meta.read_text()) if meta.exists() else {}
    if old.get("fingerprint") == new_fingerprint:
        return None
    prev = prev_path(out)
    out.replace(prev)
    if meta.exists():
        meta.replace(prev.with_suffix(".json"))
    else:
        prev.with_suffix(".json").unlink(missing_ok=True)
    return prev


def parse_range(text: str) -> tuple[float, float]:
    m = re.fullmatch(r"\s*([\d.]+)\s*-\s*([\d.]+)\s*", text)
    if not m:
        raise PartialError(f"--range {text!r}: write it as START-END in seconds, e.g. 24.0-35.5")
    return float(m[1]), float(m[2])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="render only some scenes of a built project (draft, no finish)")
    ap.add_argument("project")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--scene", help="scene id(s), comma-separated")
    g.add_argument("--range", help="START-END in seconds; every scene it touches is rendered whole")
    ap.add_argument("--dry-run", action="store_true", help="write index.partial.html and the plan, don't render")
    a = ap.parse_args(argv)
    p = Path(a.project).resolve()
    try:
        tl = json.loads((p / "timeline.json").read_text())
        ids = select(tl["scenes"], ids=a.scene.split(",") if a.scene else None, span=parse_range(a.range) if a.range else None)
        html, t0, t1 = rewrite((p / "index.html").read_text(), ids)
    except (PartialError, FileNotFoundError) as e:
        print(f"partial: {e}", file=sys.stderr)
        return 2
    label = ids[0] if len(ids) == 1 else f"{ids[0]}--{ids[-1]}"
    write_if_changed(p / "index.partial.html", html)
    out = p / "renders" / f"partial-{label}.mp4"
    out.parent.mkdir(exist_ok=True)
    sys.path.insert(0, str(HERE))
    from render_batch import fingerprint, scene_keys
    keys = scene_keys(p)  # what each kept scene reads, so a later render can tell which scenes changed
    meta = {"schema_version": SCHEMA_VERSION, "scenes": ids, "source_start": t0, "source_end": t1,
            "fingerprint": fingerprint(p), "output": str(out.relative_to(p)),
            "scene_keys": {i: keys[i] for i in ids if i in keys}}
    print(f"{len(ids)} scene(s) {', '.join(ids)}: source {t0:.2f}–{t1:.2f} s ({t1 - t0:.2f} s) → {meta['output']}")
    if a.dry_run:
        return 0
    nxt = out.with_name(f"next-{label}.mp4")
    nxt.unlink(missing_ok=True)
    with open(p.parent / ".render.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # queue behind any full render (render_batch.py holds the same lock)
        r = subprocess.run(hf.cmd("render", "-q", "draft", "-c", "index.partial.html", "-o", nxt), env=hf.env(),
                           cwd=p, capture_output=True, text=True)
    if r.returncode or not nxt.exists():
        print("partial render failed:\n" + (r.stdout + r.stderr)[-1200:], file=sys.stderr)
        nxt.unlink(missing_ok=True)
        return 1
    kept = keep_previous(out, meta["fingerprint"])
    nxt.replace(out)
    (out.with_suffix(".json")).write_text(json.dumps(meta, indent=1))
    if kept:
        print(f"before: {kept} (the same range from the previous sources)")
    print(f"ok: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
