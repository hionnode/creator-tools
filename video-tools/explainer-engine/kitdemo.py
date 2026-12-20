#!/usr/bin/env python3
"""kitdemo — what the kit demo shows and checks, as JSON (pure: reads files, runs nothing).

    python3 $ENGINE/kitdemo.py [--json]

The kit demo (kit/demo, built by `xv kit-demo`) is both the kit's showcase and its test: each scene uses some
helpers, asserts what they are for with D.expect (checked in the headless build) and is recorded in
kit/demo/goldens.json (`xv kit-demo --check`). This lists, per scene: what it is about (its first comment), the
`D.*` helpers it calls, its checks (time + label), how many golden times are recorded, and its contact sheet from
the last build, and its recorded build time (kit/demo/timings.json, from `goldens.py --timings`; a check
flags a scene over +25 %). It also lists every kit helper with the scenes that call it. docgen.py and
tests/test_kit_coverage.py read it.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE / "kit"
DEMO = KIT / "demo"
SCHEMA_VERSION = 1


def strip_comments(code: str) -> str:
    """Scene code without HTML, block and line comments (a helper named in a comment is not a use). Pure."""
    code = re.sub(r"<!--.*?-->", "", code, flags=re.S)
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    return re.sub(r"(?m)(^|[^:\"'])//.*$", r"\1", code)


def kit_helpers(desk_js: str) -> list[str]:
    """The `D.<name> = ` helpers a scene can call, sorted. Pure."""
    return sorted(set(re.findall(r"(?m)^\s*D\.(\w+) = ", desk_js)))


def pure_functions(desk_js: str) -> list[str]:
    """The pure `Desk.<name>` exports (window.Desk = {...}), without scene and version. Pure."""
    m = re.search(r"window\.Desk = \{(.*?)\};", desk_js, flags=re.S)
    return sorted({n.split(":")[0].strip() for n in (m[1].split(",") if m else []) if n.strip()} - {"scene", "version"})


def scene_summary(html: str) -> str:
    """The scene's opening `//` comment, joined into one line. Pure."""
    lines = []
    for ln in (re.search(r"<script>(.*?)</script>", html, re.S) or [None, ""])[1].splitlines():
        s = ln.strip()
        if s.startswith("//"):
            lines.append(s[2:].strip())
        elif s and lines:
            break
    return " ".join(lines)


def scene_checks(html: str) -> list[dict]:
    """[{t, label}] of each D.expect with a literal time and label, in order. Pure."""
    out = []
    for m in re.finditer(r"D\.expect\(\s*([^,]+?)\s*,.*?,\s*\"((?:[^\"\\]|\\.)*)\"\s*\);", strip_comments(html)):
        t = m[1]
        out.append({"t": float(t) if re.fullmatch(r"-?\d+(\.\d+)?", t) else t, "label": m[2].replace('\\"', '"')})
    return out


def scene_helpers(html: str, helpers: list[str]) -> list[str]:
    code = strip_comments(html)
    return [h for h in helpers if re.search(r"\bD\.%s\b" % h, code)]


TIMING_JUMP, TIMING_FLOOR_S = 0.25, 0.1  # flag a scene more than 25 % and 0.1 s slower than recorded


def compare_timings(recorded: dict, current: dict, jump: float = TIMING_JUMP, floor_s: float = TIMING_FLOOR_S) -> dict:
    """Per-scene build time now vs recorded (goldens.py --timings): load_s + probe_s per scene, the change in %,
    and a flag when it is over +jump and +floor_s (one sample on a shared machine is noisy, so both must hold).
    `recorded` is the timings file; `current` is {sid: {load_s, probe_s}}. Pure.
    Idea seen in Graphite (MIT/Apache-2.0)."""
    rec = recorded.get("scenes", {})
    tot = lambda d: round(d.get("load_s", 0) + d.get("probe_s", 0), 3)  # noqa: E731
    rows = []
    for sid in sorted(set(rec) & set(current)):
        a, b = tot(rec[sid]), tot(current[sid])
        pct = round(100 * (b - a) / a, 1) if a > 0 else None
        rows.append({"scene": sid, "recorded_s": a, "now_s": b, "change_pct": pct,
                     "flag": b > a * (1 + jump) and b - a > floor_s})
    return {"schema_version": SCHEMA_VERSION, "jump": jump, "floor_s": floor_s, "rows": rows,
            "flagged": [r["scene"] for r in rows if r["flag"]],
            "not_recorded": sorted(set(current) - set(rec)),
            "total_recorded_s": round(sum(r["recorded_s"] for r in rows), 3),
            "total_now_s": round(sum(r["now_s"] for r in rows), 3)}


def fmt_timings(c: dict) -> list[str]:
    """The timing lines of a check: the totals, then each flagged scene. Pure."""
    out = [f"timing: {len(c['rows'])} scenes, {c['total_now_s']:g} s now vs {c['total_recorded_s']:g} s recorded"
           + (f" · {len(c['flagged'])} slower than +{round(c['jump'] * 100):g} %" if c["flagged"] else "")
           + (f" · not recorded: {', '.join(c['not_recorded'])}" if c["not_recorded"] else "")]
    for r in c["rows"]:
        if r["flag"]:
            out.append(f"  slower: {r['scene']} {r['recorded_s']:g} → {r['now_s']:g} s (+{r['change_pct']:g} %)")
    return out


def describe(demo: Path = DEMO, desk: Path = KIT / "desk.js") -> dict:
    js = desk.read_text()
    helpers = kit_helpers(js)
    timeline = {s["id"]: s for s in json.loads((demo / "timeline.json").read_text())["scenes"]}
    goldens = json.loads((demo / "goldens.json").read_text())["scenes"] if (demo / "goldens.json").exists() else {}
    timings = json.loads((demo / "timings.json").read_text())["scenes"] if (demo / "timings.json").exists() else {}
    scenes = []
    for s in json.loads((demo / "scenes.json").read_text()):
        sid = s["id"]
        html = (demo / "scenes" / f"{sid}.html").read_text()
        sheet = HERE / "demo-render" / "snapshots" / sid / "sheet.png"
        scenes.append({"id": sid, "duration": timeline.get(sid, {}).get("duration"), "summary": scene_summary(html),
                       "helpers": scene_helpers(html, helpers), "checks": scene_checks(html),
                       "golden_times": len(goldens.get(sid, {}).get("states", {})),
                       "build_s": (lambda t: round(t["load_s"] + t["probe_s"], 3) if t else None)(timings.get(sid)),
                       "sheet": str(sheet.relative_to(HERE)) if sheet.exists() else None})
    used = {h: [s["id"] for s in scenes if h in s["helpers"]] for h in helpers}
    return {"schema_version": SCHEMA_VERSION, "kit_version": (re.search(r'version: "(\d+)"', js) or [None, ""])[1],
            "scenes": scenes, "helpers": used, "pure": pure_functions(js)}


def main() -> None:
    ap = argparse.ArgumentParser(description="what the kit demo shows and checks")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    d = describe()
    if a.json:
        print(json.dumps(d, indent=1))
        return
    for s in d["scenes"]:
        print(f"{s['id']:14} {len(s['checks']):2} checks  {s['golden_times']} golden times  {', '.join(s['helpers'])}")
    bare = [h for h, ss in d["helpers"].items() if not ss]
    print(f"{len(d['scenes'])} scenes · {sum(len(s['checks']) for s in d['scenes'])} checks · "
          f"{len(d['helpers']) - len(bare)}/{len(d['helpers'])} helpers shown" + (f" · not shown: {', '.join(bare)}" if bare else ""))


if __name__ == "__main__":
    main()
