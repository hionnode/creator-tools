# /// script
# requires-python = ">=3.10,<3.13"   # newer Pythons may have no ready-made packages, and uv then compiles them
# dependencies = ["opentimelineio>=0.17", "otio-fcp-adapter", "otio-fcpx-xml-adapter"]
# ///
"""Read an exported timeline back with OpenTimelineIO's own FCP readers and compare it to what the desk meant.

    uv run scripts/verify_export.py --expect expected.json timeline.fcpxml timeline.xml

`expected.json` is `reel.timeline.summary(tl)`: per track, each item's source frames in/out and timeline frame `at`.
A reader we did not write parsing our file into the same cuts, frame for frame, is the check that runs on this
machine; the editor test kit is the check in a real NLE. Test-only dependency — never imported by reel/.
Prints one JSON document; exit 0 when every file matches, 2 otherwise.
"""
from __future__ import annotations

import argparse
import json
import sys

import xml.etree.ElementTree as ET
from fractions import Fraction

import opentimelineio as otio


def frames(rt, rate: float) -> int:
    return int(round(rt.to_seconds() * rate))


def read(path: str, rate: float) -> dict:
    adapter = "fcpx_xml" if path.endswith(".fcpxml") else "fcp_xml"
    tl = otio.adapters.read_from_file(path, adapter_name=adapter)
    if isinstance(tl, otio.schema.SerializableCollection):
        tl = next(iter(tl.find_children(descended_from_type=otio.schema.Timeline)), None) or list(tl)[0]
    tracks = []
    for tr in tl.tracks:
        items = []
        for cl in tr.find_clips():
            rng = tr.range_of_child(cl) if cl.parent() is tr else cl.range_in_parent()
            try:
                at = frames(cl.transformed_time_range(cl.trimmed_range(), tl.tracks).start_time, rate)
            except Exception:
                at = frames(rng.start_time, rate)
            items.append({"name": cl.name, "in": frames(cl.source_range.start_time, rate),
                          "out": frames(cl.source_range.start_time + cl.source_range.duration, rate), "at": at,
                          "url": getattr(cl.media_reference, "target_url", None)})
        tracks.append({"kind": str(tr.kind).lower(), "items": sorted(items, key=lambda x: x["at"])})
    markers = []
    for m in list(tl.tracks.markers) + [m for tr in tl.tracks for c in tr.find_clips() for m in c.markers]:
        markers.append(m.name)
    return {"adapter": adapter, "tracks": tracks, "markers": markers}


def _secs(v: str | None) -> Fraction:
    if not v:
        return Fraction(0)
    v = v.rstrip("s")
    return Fraction(*map(int, v.split("/"))) if "/" in v else Fraction(v)


def read_fcpxml_spec(path: str, rate: float) -> dict:
    """A reader that follows the FCPXML time model literally, in rational seconds: a spine element's `offset` is
    sequence time; a connected clip's `offset` is in its parent's time, which starts at the parent's `start` (a gap's
    too). Written separately from reel/timeline.py, from the format's rules, because OpenTimelineIO's fcpx reader
    counts offsets in each clip's own frame rate and so misplaces clips on mixed-rate timelines."""
    root = ET.parse(path).getroot()
    spine = root.find(".//sequence/spine")
    tracks: dict[str, list] = {}
    markers = []

    def f(x: Fraction) -> int:
        return int(round(float(x) * rate))

    for el in spine:
        p_off, p_start = _secs(el.get("offset")), _secs(el.get("start"))
        if el.tag == "asset-clip":
            tracks.setdefault("0", []).append({"in": f(p_start), "out": f(p_start) + f(_secs(el.get("duration"))), "at": f(p_off)})
        for ch in el:
            if ch.tag == "asset-clip":
                at = p_off + (_secs(ch.get("offset")) - p_start)
                st = _secs(ch.get("start"))
                tracks.setdefault(ch.get("lane", "0"), []).append({"in": f(st), "out": f(st) + f(_secs(ch.get("duration"))), "at": f(at)})
                markers += [m.get("value") for m in ch if m.tag in ("marker", "chapter-marker")]   # a marker may hang on a connected clip
            elif ch.tag in ("marker", "chapter-marker"):
                markers.append(ch.get("value"))
    return {"adapter": "fcpxml-spec", "tracks": [{"kind": k, "items": sorted(v, key=lambda x: x["at"])} for k, v in tracks.items()],
            "markers": markers}


def compare(got: dict, want: dict) -> list[str]:
    errs = []
    want_items = sorted((it["in"], it["out"], it["at"]) for tr in want["tracks"] for it in tr["items"])
    got_items = sorted((it["in"], it["out"], it["at"]) for tr in got["tracks"] for it in tr["items"])
    if want_items != got_items:
        missing = [x for x in want_items if x not in got_items][:5]
        extra = [x for x in got_items if x not in want_items][:5]
        errs.append(f"cuts differ: {len(want_items)} meant, {len(got_items)} read; missing {missing} extra {extra}")
    want_m = sorted(m["name"] for m in want["markers"])
    got_m = sorted(n.replace("Chapter: ", "") for n in got["markers"])
    if want_m and sorted(set(want_m)) != sorted(set(got_m)):
        errs.append(f"markers differ: meant {want_m[:5]}…, read {got_m[:5]}…")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--expect", required=True)
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    want = json.load(open(a.expect))
    rate = want["fps"][0] / want["fps"][1]
    report, ok = [], True
    mixed = bool(want.get("mixed_rates"))
    for f in a.files:
        readers = [("otio", read)] + ([("spec", read_fcpxml_spec)] if f.endswith(".fcpxml") else [])
        for name, fn in readers:
            try:
                got = fn(f, rate)
                errs = compare(got, want)
            except Exception as exc:   # a reader that cannot parse the file is a failure of the file
                got, errs = {}, [f"{type(exc).__name__}: {exc}"]
            # OpenTimelineIO's fcpx reader is known-wrong on mixed rates: informational there, binding elsewhere
            binding = not (name == "otio" and f.endswith(".fcpxml") and mixed)
            if binding:
                ok &= not errs
            report.append({"file": f, "reader": name, "binding": binding, "ok": not errs, "errors": errs,
                           "clips": sum(len(t["items"]) for t in got.get("tracks", [])), "markers": len(got.get("markers", []))})
    print(json.dumps({"ok": ok, "files": report}, indent=1))
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
