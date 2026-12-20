"""goldens — recorded element states of a built project, diffed after any kit change.

    python3 $ENGINE/goldens.py record <project> [--times 0,1.5,3] [--scene ID …]
    python3 $ENGINE/goldens.py check  <project> [--scene ID …]

record  probes every built scene (probe.py) at fixed scene-local times, by default 6 evenly spaced from 0 to
        duration − 0.1 s, and writes <project>/goldens.json (schema_version 1).
check   re-probes the same scenes at the recorded times and diffs, within tolerances: 0.5 px for x/y, 0.01 for
        scale/opacity, 0.5° for rotation, exact for visible. Elements that appear or vanish are reported too. Prints
        the counts on both sides, the scenes missing / extra / differing, then one line per difference, and exits 1
        when there is any. It also fails when it compared nothing: an unknown --scene stops with "did you
        mean", and a check that matched no recorded value says the fixture or the extraction is broken.
        --histogram adds, per property, how many values are off and by how much (in multiples of the tolerance).

--timings FILE (opt-in): record writes each scene's load and probe time there (measurements, so never in
goldens.json); check compares against it and flags a scene over +25 % (and +0.1 s). A flag is printed, not failed:
one sample on a shared machine is noisy. Recorded values are written through numfmt.clean (no float noise).

The usual subject is the kit demo (demo-render, built by `xv kit-demo`): record once on a kit
you trust, change the kit, rebuild, check.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA_VERSION = 1
TOL = {"x": 0.5, "y": 0.5, "scale": 0.01, "opacity": 0.01, "rotation": 0.5}
N_TIMES = 6
HIST_BINS = (2, 5, 10)  # --histogram edges, in multiples of a property's tolerance

# --------------------------------------------------------------------------------------------------- pure


def default_times(duration: float, n: int = N_TIMES) -> list[float]:
    """n times evenly spaced from 0 to duration − 0.1 (both included), rounded to 1/1000."""
    end = max(0.0, duration - 0.1)
    return [round(end * i / (n - 1), 3) for i in range(n)] if n > 1 else [0.0]


def diff_states(old: dict, new: dict, tol: dict = TOL) -> list[dict]:
    """Differences between two {t: {target: props}} maps (pure). One row per (t, target, prop), sorted; prop is
    "(element)" when a target exists on one side only, "(time)" when a time is missing."""
    out = []
    for t in sorted(set(old) | set(new), key=float):
        if t not in new or t not in old:
            out.append({"t": t, "target": "", "prop": "(time)", "want": "recorded" if t in old else "absent",
                        "got": "absent" if t in old else "new"})
            continue
        a, b = old[t], new[t]
        for tg in sorted(set(a) | set(b)):
            if tg not in b:
                out.append({"t": t, "target": tg, "prop": "(element)", "want": "present", "got": "gone"})
            elif tg not in a:
                out.append({"t": t, "target": tg, "prop": "(element)", "want": "absent", "got": "new"})
            else:
                for p in sorted(set(a[tg]) | set(b[tg])):
                    x, y = a[tg].get(p), b[tg].get(p)
                    if p in tol and isinstance(x, (int, float)) and isinstance(y, (int, float)):
                        if abs(x - y) > tol[p] + 1e-9:
                            out.append({"t": t, "target": tg, "prop": p, "want": x, "got": y})
                    elif x != y:
                        out.append({"t": t, "target": tg, "prop": p, "want": x, "got": y})
    return out


def diff_goldens(rec: dict, cur: dict, tol: dict = TOL) -> list[dict]:
    """Scene-by-scene diff of two goldens documents (pure); rows carry `scene`."""
    out = []
    for sid in sorted(set(rec["scenes"]) | set(cur["scenes"])):
        if sid not in cur["scenes"]:
            out.append({"scene": sid, "t": "", "target": "", "prop": "(scene)", "want": "recorded", "got": "not built"})
        elif sid not in rec["scenes"]:
            out.append({"scene": sid, "t": "", "target": "", "prop": "(scene)", "want": "absent", "got": "new"})
        else:
            out += [{"scene": sid, **d} for d in diff_states(rec["scenes"][sid]["states"], cur["scenes"][sid]["states"], tol)]
    return out


def fmt_row(d: dict) -> str:
    v = lambda x: f"{x:g}" if isinstance(x, (int, float)) and not isinstance(x, bool) else str(x)
    where = f"{d['scene']} @ {d['t']}s" if d["t"] != "" else d["scene"]
    return f"{where}  {d['target'] or '—'}: {d['prop']} want {v(d['want'])} got {v(d['got'])}"


def select_scenes(only: list[str], recorded: list[str], built: list[str]) -> list[str]:
    """The --scene ids, checked before any browser starts: each must be recorded or in the timeline, else a loud
    failure with "did you mean" (a typo used to filter to nothing and pass). Pure."""
    import probe
    known = sorted(set(recorded) | set(built))
    for sid in only:
        if sid not in known:
            probe.fail(f"no scene '{sid}' recorded or in the timeline", probe.did_you_mean(sid, known))
    return list(only)


def count_compared(rec: dict, cur: dict) -> dict:
    """{prop: n} of the values present on both sides (same scene, time, element and property). Pure."""
    n: dict = {}
    for sid in set(rec["scenes"]) & set(cur["scenes"]):
        a, b = rec["scenes"][sid]["states"], cur["scenes"][sid]["states"]
        for t in set(a) & set(b):
            for tg in set(a[t]) & set(b[t]):
                for p in set(a[t][tg]) & set(b[t][tg]):
                    n[p] = n.get(p, 0) + 1
    return dict(sorted(n.items()))


def check_report(rec: dict, cur: dict, tol: dict = TOL) -> dict:
    """The whole check as data (pure): counts on both sides, scene ids missing / extra / differing, values compared
    per property, and the per-field rows of diff_goldens. Raises SystemExit when nothing was compared (
    an empty fixture or a broken extraction must not pass)."""
    r, c = set(rec["scenes"]), set(cur["scenes"])
    rows = diff_goldens(rec, cur, tol)
    compared = count_compared(rec, cur)
    if not sum(compared.values()):
        raise SystemExit(f"error: compared nothing ({len(r)} scenes recorded, {len(c)} probed, 0 values on both sides): "
                         "the fixture or the extraction is broken\n"
                         "  fix: build the scenes first (xv build / xv kit-demo), check the --scene names, "
                         "or record goldens on a kit you trust")
    return {"schema_version": SCHEMA_VERSION, "recorded": len(r), "built": len(c),
            "missing": sorted(r - c), "extra": sorted(c - r),
            "differing": sorted({d["scene"] for d in rows if d["prop"] != "(scene)"}),
            "compared": compared, "rows": rows}


def histogram(rows: list[dict], compared: dict, tol: dict = TOL) -> dict:
    """Per property: values compared, values off, and the off ones binned by |got − want| in multiples of the
    tolerance (≤2×, ≤5×, ≤10×, more); non-numeric changes (visible, text) count as "changed". Pure.
    Idea seen in Graphite (MIT/Apache-2.0)."""
    out: dict = {}
    for d in rows:
        p = d["prop"]
        if p.startswith("("):
            continue
        h = out.setdefault(p, {"compared": compared.get(p, 0), "off": 0, "bins": {}})
        h["off"] += 1
        x, y = d["want"], d["got"]
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
        if p in tol and num(x) and num(y):
            k = abs(x - y) / tol[p]
            key = next((f"<={e}x" for e in HIST_BINS if k <= e + 1e-9), f">{HIST_BINS[-1]}x")
        else:
            key = "changed"
        h["bins"][key] = h["bins"].get(key, 0) + 1
    order = [f"<={e}x" for e in HIST_BINS] + [f">{HIST_BINS[-1]}x", "changed"]
    for h in out.values():
        h["bins"] = {k: h["bins"][k] for k in order if k in h["bins"]}
    return dict(sorted(out.items()))


def fmt_report(rep: dict, name: str, hist: bool = False, tol: dict = TOL) -> list[str]:
    """The printed check: counts, then missing / extra / differing scene ids, then today's per-field rows (one
    per difference, format unchanged), then the summary line. Pure."""
    rows = rep["rows"]
    out = [f"{name}: recorded {rep['recorded']} scenes · probed {rep['built']} · compared "
           f"{sum(rep['compared'].values())} values"]
    for label, ids in (("missing (recorded, not built)", rep["missing"]), ("extra (built, not recorded)", rep["extra"]),
                       ("differing", rep["differing"])):
        if ids:
            out.append(f"  {label}: {', '.join(ids)}")
    out += [fmt_row(r) for r in rows]
    if hist:
        for p, h in histogram(rows, rep["compared"], tol).items():
            unit = f" (tolerance {tol[p]:g})" if p in tol else ""
            out.append(f"histogram {p}: {h['off']} of {h['compared']} off{unit} · "
                       + " · ".join(f"{k} {v}" for k, v in h["bins"].items()))
    out.append(f"{name}: {rep['built']} scenes checked · {len(rows)} differences"
               + ("" if not rows else " (if the change is intended: goldens.py record)"))
    return out


# --------------------------------------------------------------------------------------------------- I/O


def probe_all(proj: Path, times_for, only: list[str], timings: dict | None = None) -> dict:
    """Probe every built scene (or `only`). With a `timings` dict, fill {sid: {load_s, probe_s}}: wall-clock
    measurements, kept out of the returned document so goldens stay byte-identical."""
    import probe
    ids = probe.scene_ids(proj)
    for sid in only:
        probe.check_scene(proj, sid)
    scenes, reader = {}, ""
    with probe.Session(proj) as ses:
        for sid in ids:
            if (only and sid not in only) or not (proj / "compositions" / f"{sid}.html").exists():
                continue
            t0 = time.perf_counter()
            sc = ses.scene(sid)
            t1 = time.perf_counter()
            ts = probe.norm_times(times_for(sid, sc.meta["duration"]))
            scenes[sid] = {"duration": sc.meta["duration"], "times": ts, "states": sc.states(ts)}
            if timings is not None:
                timings[sid] = {"load_s": round(t1 - t0, 3), "probe_s": round(time.perf_counter() - t1, 3)}
            reader = sc.reader
    return {"schema_version": SCHEMA_VERSION, "project": proj.name, "reader": reader, "tolerances": TOL, "scenes": scenes}


def timings_doc(timings: dict, old: dict | None = None) -> dict:
    """The timings file: {schema_version, unit, scenes: {sid: {load_s, probe_s}}}, merged over `old`. Pure."""
    scenes = {**((old or {}).get("scenes", {})), **timings}
    return {"schema_version": SCHEMA_VERSION, "unit": "s", "scenes": dict(sorted(scenes.items()))}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["record", "check"])
    ap.add_argument("project")
    ap.add_argument("--times", default="", help="record: comma-separated times for every scene (default 6 per scene)")
    ap.add_argument("--scene", action="append", default=[], help="only this scene (repeatable)")
    ap.add_argument("--histogram", action="store_true", help="check: per property, how many values are off and by how much")
    ap.add_argument("--timings", default="", help="record: write per-scene load/probe times here; check: compare "
                    "against it and flag a scene over +25 %% (opt-in)")
    a = ap.parse_args()
    run(a)


def run(a) -> None:
    """record or check for parsed arguments (main's body; xv can call it with its own namespace)."""
    proj = Path(a.project).resolve()
    gf = proj / "goldens.json"
    tf = Path(a.timings).resolve() if getattr(a, "timings", "") else None
    timings: dict | None = {} if tf else None
    if a.action == "record":
        try:
            fixed = [float(x) for x in a.times.split(",") if x.strip()]
        except ValueError:
            raise SystemExit(f"error: --times '{a.times}' is not a list of numbers\n  fix: e.g. --times 0,1.5,3")
        if a.scene:
            import probe
            select_scenes(a.scene, [], probe.scene_ids(proj))
        doc = probe_all(proj, lambda sid, d: fixed or default_times(d), a.scene, timings)
        if a.scene and gf.exists():  # recording some scenes keeps the others
            old = json.loads(gf.read_text())
            doc["scenes"] = {**old.get("scenes", {}), **doc["scenes"]}
        doc["scenes"] = dict(sorted(doc["scenes"].items()))
        if not doc["scenes"]:
            raise SystemExit(f"error: {proj.name}: no built scene to record (0 compositions)\n"
                             "  fix: build the project first (xv build / xv kit-demo)")
        import numfmt
        gf.write_text(json.dumps(numfmt.clean_tree(doc), indent=1))
        n = sum(len(s["times"]) for s in doc["scenes"].values())
        print(f"{proj.name}: recorded {len(doc['scenes'])} scenes, {n} times → {gf}")
        if tf:
            old_t = json.loads(tf.read_text()) if (a.scene and tf.exists()) else None
            tf.write_text(json.dumps(timings_doc(timings, old_t), indent=1) + "\n")
            print(f"timings → {tf}")
        return
    if not gf.exists():
        raise SystemExit(f"error: {proj.name} has no goldens.json\n  fix: goldens.py record {a.project} (on a kit you trust)")
    rec = json.loads(gf.read_text())
    if rec.get("schema_version") != SCHEMA_VERSION:
        raise SystemExit(f"error: goldens.json schema_version {rec.get('schema_version')} ≠ {SCHEMA_VERSION}\n  fix: record again")
    if a.scene:
        import probe
        select_scenes(a.scene, list(rec["scenes"]), probe.scene_ids(proj))
        rec["scenes"] = {k: v for k, v in rec["scenes"].items() if k in a.scene}
    cur = probe_all(proj, lambda sid, d: rec["scenes"].get(sid, {}).get("times") or default_times(d), a.scene, timings)
    if cur["reader"] and rec.get("reader") and cur["reader"] != rec["reader"]:
        print(f"notice: recorded with {rec['reader']}, read now with {cur['reader']}: values may differ for that reason")
    tol = rec.get("tolerances", TOL)
    rep = check_report(rec, cur, tol)
    for line in fmt_report(rep, proj.name, getattr(a, "histogram", False), tol):
        print(line)
    if tf:
        if not tf.exists():
            print(f"notice: no timings recorded at {tf} (record with --timings to compare build times)")
        else:
            import kitdemo
            for line in kitdemo.fmt_timings(kitdemo.compare_timings(json.loads(tf.read_text()), timings)):
                print(line)
    sys.exit(1 if rep["rows"] else 0)


if __name__ == "__main__":
    main()
