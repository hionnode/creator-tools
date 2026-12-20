"""probe — the one headless primitive of the engine: load one built scene, seek its timeline, return JSON.

    python3 $ENGINE/probe.py <project> <scene> [--times 0,1.5,3] [--target SEL …] [--out file.json]
                             [--geometry] [--settle sync|frame]

A built project has compositions/<scene>.html (xv build / assemble.py). The scene is loaded exactly as the build's
headless run loads it (assemble.open_scene: GSAP + kit/desk.js, template unwrapped); nothing is rendered to video.

Output (schema_version 1):
  {schema_version, project, scene, duration, timeline_duration, reader, times: [t…],
   states: {"t.ttt": {target: {x, y, scale, opacity, visible, rotation}}},
   tweens: [{start, end, target, targets, props, ease, from}]}

  times     scene-local seconds, rounded to 1/1000, sorted ascending; states are read in that order after a forced
            render at 0, so the same request always gives the same answer.
  tweens    every tween of the scene's own timeline (tl.getChildren(true, true, false): nested timelines' tweens
            included, with absolute start times). `set`s are kept (start == end). `target` is the first target's
            description (" +N" when a tween has N more); `targets` lists them all. `from` holds the start values of a
            fromTo for opacity/autoAlpha/visibility/display (what flash_before_entry needs).
  geometry  (only with --geometry) {"t.ttt": {target: {m, det, s_max, s_min, degenerate, cause, box, text,
            font_px, text_px, parent, visible, opacity}}}: m = [a, b, c, d], the 2x2 part of the element's transform to
            the scene ([[a, c], [b, d]], camera and every parent included); s_max / s_min its singular values (the
            largest and smallest stretch, right under rotation and shear); degenerate "zero" when det is exactly 0 and
            "non-finite" when the matrix holds NaN or ∞ (null otherwise; never fudged into a tiny box), cause "self"
            when the element's own transform is the singular one, else "ancestor"; box [left, top, width, height] in
            scene px; text_px = font_px × s_min for an element with its own text (null otherwise); parent the
            description of its parent (the audit groups boxes by it). States stay exactly as without the flag.
  settle    how a seek is confirmed before reading: every seek gets an id and values are read only once the
            page confirms that id. "sync" (default) confirms right after the forced render; "frame" after two
            animation frames, so a paint has happened. A seek that is not confirmed is an error.
  reader    "Desk.readProps" when the kit has it; otherwise "probe-fallback" (gsap.getProperty for x, y, scale,
            rotation; computed opacity; checkVisibility for `visible`). Goldens record it, so a switch shows up.

Tracked elements (states), when no --target is given, in document order:
  [data-dk-probe] elements (a scene can name what it wants tracked; D.expect's automatic probe-N tags are not tracked), the kit's camera layers .dk-cam and .dk-drift,
  every direct child of .dk-over (the cursor, highlights, glows, toasts the helpers add), and every element any tween
  animates. Plain-object tween targets (D.count's counters) are listed in tweens as object#N(keys) but have no state.

Target descriptions are stable across builds and are valid selectors inside the scene root:
  [data-dk-probe="name"] → #id → a class that is unique in the scene (.dk-cam) → a child path from the nearest such
  ancestor (".dk-over > div.dk-glow:nth-child(3)"). Helper-made elements get path names: stable per build, not pretty.
"""
from __future__ import annotations

import argparse
import difflib
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

SCHEMA_VERSION = 1
PROPS = ("x", "y", "scale", "opacity", "visible", "rotation")
SETTLE = ("sync", "frame")

# --------------------------------------------------------------------------------------------------- pure helpers


def fail(msg: str, fix: str) -> None:
    raise SystemExit(f"error: {msg}\n  fix: {fix}")


def did_you_mean(word: str, options: list[str]) -> str:
    near = difflib.get_close_matches(word, options, n=3, cutoff=0.4)
    return f"did you mean {', '.join(near)}?" if near else f"known: {', '.join(options[:12])}"


def norm_times(times: list[float]) -> list[float]:
    """Round to 1/1000, drop duplicates, sort ascending (the only order states are read in)."""
    return sorted({round(float(t), 3) for t in times})


def tkey(t: float) -> str:
    return f"{round(t, 3):.3f}"


def composition_meta(html: str) -> dict:
    """The constants assemble.compose_scene wrote into a composition: DUR, VO, VO_LEN, OV and SPOKEN (the voice line
    and its estimated char-offset → clip-seconds map, the same data SAY() reads)."""
    m = re.search(r"const DUR = ([\d.]+), VO = ([\d.]+), VO_LEN = ([\d.]+), OV = ([\d.]+);", html)
    if not m:
        fail("composition has no DUR/VO constants", "rebuild it with the current assemble.py (xv build)")
    sp = re.search(r"const SPOKEN = (\{.*?\});\n", html)
    spoken = json.loads(sp[1]) if sp else {}
    return {"duration": float(m[1]), "vo": float(m[2]), "vo_len": float(m[3]), "overlay": float(m[4]), "spoken": spoken}


def scene_ids(proj: Path) -> list[str]:
    tl = proj / "timeline.json"
    if not tl.exists():
        fail(f"{proj} has no timeline.json", "run timeline.py (xv voice) or pass the project folder")
    return [s["id"] for s in json.loads(tl.read_text())["scenes"]]


def check_scene(proj: Path, sid: str) -> Path:
    ids = scene_ids(proj)
    if sid not in ids:
        fail(f"no scene '{sid}' in {proj.name}/timeline.json", did_you_mean(sid, ids))
    comp = proj / "compositions" / f"{sid}.html"
    if not comp.exists():
        fail(f"{proj.name}: scene {sid} is not built (no compositions/{sid}.html)", "run `xv build` (or assemble.py --only)")
    return comp


def singular_values(m: list[float]) -> tuple[float, float]:
    """(s_max, s_min) of the 2x2 matrix [[a, c], [b, d]] given as [a, b, c, d] (pure): the square roots of the
    eigenvalues of MᵀM, closed form. For a plain scale they are the two axis scales; they stay right under rotation and
    shear, where gsap's scaleX does not. Non-finite input gives (nan, nan).
    Idea seen in Graphite (MIT/Apache-2.0)."""
    a, b, c, d = m
    if not all(math.isfinite(v) for v in m):
        return (math.nan, math.nan)
    p, q = a * a + b * b, c * c + d * d          # MᵀM = [[p, r], [r, q]]
    r = a * c + b * d
    half = (p + q) / 2
    disc = math.sqrt(max(0.0, half * half - (p * q - r * r)))
    return (math.sqrt(half + disc), math.sqrt(max(0.0, half - disc)))


def degenerate(m: list[float]) -> str | None:
    """"non-finite" when the matrix holds NaN or ∞, "zero" when its determinant is exactly 0, else None (pure). We
    report a singular transform; we never add a small identity to make box maths go through (a rule)."""
    if not all(math.isfinite(v) for v in m):
        return "non-finite"
    return "zero" if m[0] * m[3] - m[1] * m[2] == 0 else None


def _num(v: float, nd: int = 4):
    return round(v, nd) if isinstance(v, (int, float)) and math.isfinite(v) else None


def enrich_geometry(g: dict) -> dict:
    """One element's raw geometry from the page → the probe's geometry record (pure; see the docstring)."""
    m = [float(v) if v is not None else math.nan for v in g["m"]]
    smax, smin = singular_values(m)
    deg = degenerate(m)
    own = g.get("own_det")
    cause = None
    if deg:
        cause = "self" if (own is None or not math.isfinite(float(own)) or float(own) == 0) else "ancestor"
    return {"m": [_num(v, 6) for v in m], "det": _num(m[0] * m[3] - m[1] * m[2], 6),
            "s_max": _num(smax), "s_min": _num(smin), "degenerate": deg, "cause": cause,
            "box": [_num(v, 3) for v in g["box"]], "text": bool(g["text"]), "font_px": _num(g["font_px"], 3),
            "text_px": _num(g["font_px"] * smin, 3) if g["text"] and math.isfinite(smin) else None,
            "parent": g["parent"], "visible": bool(g["visible"]), "opacity": _num(g["opacity"], 3)}


# --------------------------------------------------------------------------------------------------- browser side

PROBE_JS = r"""
(() => {
  if (window.__dkProbe) return;
  const RESERVED = new Set(["duration", "ease", "delay", "repeat", "repeatDelay", "yoyo", "yoyoEase", "immediateRender",
    "overwrite", "stagger", "id", "data", "lazy", "startAt", "paused", "reversed", "runBackwards", "callbackScope",
    "inherit", "keyframes", "parent", "autoRevert", "stringFilter", "defaults", "smoothChildTiming", "onUpdateParams",
    "onCompleteParams", "onStartParams", "onRepeatParams", "onReverseCompleteParams", "onInterruptParams"]);
  const FROM_KEYS = ["opacity", "autoAlpha", "visibility", "display"];
  const r3 = (v) => Math.round(v * 1000) / 1000;
  const cssq = (s) => (window.CSS && CSS.escape) ? CSS.escape(s) : s;

  function describe(root, el) {
    if (el === root) return ":scope";
    const own = (e) => {
      // a hand-given name only: D.expect's automatic "probe-N" tags must not rename elements (or adding a check
      // would churn the goldens)
      if (e.dataset && e.dataset.dkProbe && !/^probe-\d+$/.test(e.dataset.dkProbe)) return `[data-dk-probe="${e.dataset.dkProbe}"]`;
      if (e.id && root.querySelectorAll("#" + cssq(e.id)).length === 1) return "#" + cssq(e.id);
      for (const c of e.classList) if (root.querySelectorAll("." + cssq(c)).length === 1) return "." + cssq(c);
      return null;
    };
    const steps = [];
    let e = el;
    while (e && e !== root) {
      const o = own(e);
      if (o) { steps.unshift(o); return steps.join(" > "); }
      const p = e.parentElement;
      const i = [...p.children].indexOf(e) + 1;
      const c = e.classList[0] ? "." + cssq(e.classList[0]) : "";
      steps.unshift(`${e.tagName.toLowerCase()}${c}:nth-child(${i})`);
      e = p;
    }
    return ":scope > " + steps.join(" > ");
  }

  function fallbackRead(el) {
    const g = (p) => +gsap.getProperty(el, p) || 0;
    const cs = getComputedStyle(el);
    const vis = el.checkVisibility ? el.checkVisibility({ opacityProperty: true, visibilityProperty: true })
      : (cs.display !== "none" && cs.visibility !== "hidden" && +cs.opacity > 0);
    return { x: g("x"), y: g("y"), scale: g("scaleX"), opacity: +cs.opacity, visible: !!vis, rotation: g("rotation") };
  }

  function load(sid) {
    const tl = window.__timelines[sid], root = document.getElementById(sid);
    if (!tl || !root) return { error: "timeline or scene root not registered" };
    const hasKit = typeof Desk.readProps === "function";
    const read = hasKit ? Desk.readProps : fallbackRead;
    const objIds = new Map();
    const tdesc = (t) => {
      if (t instanceof Element) return describe(root, t);
      if (!objIds.has(t)) objIds.set(t, `object#${objIds.size + 1}(${Object.keys(t).sort().join(",")})`);
      return objIds.get(t);
    };
    const abs = (c) => {
      let s = c.startTime(), p = c.parent;
      while (p && p !== tl) { s = p.startTime() + s / (p.timeScale() || 1); p = p.parent; }
      return s;
    };
    const flat = (vars, pre = "") => Object.keys(vars).filter((k) => !RESERVED.has(k) && !/^on[A-Z]/.test(k))
      .flatMap((k) => (vars[k] && typeof vars[k] === "object" && !Array.isArray(vars[k]) && (k === "attr" || k === "css"))
        ? flat(vars[k], k + ".") : [pre + k]);
    const tweens = [], elTargets = new Set();
    for (const tw of tl.getChildren(true, true, false)) {
      const targets = tw.targets();
      targets.forEach((t) => { if (t instanceof Element) elTargets.add(t); });
      const descs = targets.map(tdesc);
      const start = abs(tw), e = tw.vars.ease;
      const from = {};
      const sa = tw.vars.startAt || {};
      for (const k of FROM_KEYS) if (k in sa && (typeof sa[k] === "number" || typeof sa[k] === "string")) from[k] = sa[k];
      tweens.push({ start: r3(start), end: r3(start + tw.totalDuration() / (tl.timeScale() || 1)),
        target: descs.length ? descs[0] + (descs.length > 1 ? ` +${descs.length - 1}` : "") : "(none)",
        targets: descs, props: [...new Set(flat(tw.vars))].sort(),
        ease: typeof e === "string" ? e : (e ? "custom" : "default"), from });
    }
    const def = [...root.querySelectorAll('[data-dk-probe]:not([data-dk-probe^="probe-"]), .dk-cam, .dk-drift, .dk-over > *'), ...elTargets];
    const tracked = [...new Set(def)].filter((el) => root.contains(el))
      .sort((a, b) => a === b ? 0 : (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    const byDesc = new Map();
    for (const el of tracked) byDesc.set(describe(root, el), el);
    window.__dkProbe = { sid, tl, root, read, byDesc, reader: hasKit ? "Desk.readProps" : "probe-fallback", seq: 0, confirmed: 0 };
    return { tweens, tracked: [...byDesc.keys()], reader: window.__dkProbe.reader, tl_duration: r3(tl.duration()) };
  }

  // Every seek carries an id (idea seen in Graphite (MIT/Apache-2.0), its render-id queue): a value is read
  // only once the page has confirmed the seek with that id. settle "sync" confirms right after the forced render (the
  // reads below recompute style); "frame" confirms inside the second animation frame after the seek, so at least one
  // paint has happened with it. A seek that is not confirmed in 2 s is an error, never a silent stale read.
  function seek(P, t, settle) {
    const id = ++P.seq;
    P.tl.render(t, false, true);
    if (settle !== "frame") { P.confirmed = id; return Promise.resolve(id); }
    return new Promise((ok, no) => {
      const timer = setTimeout(() => no(new Error(`seek ${id} (t=${t}) not confirmed within 2 s`)), 2000);
      requestAnimationFrame(() => requestAnimationFrame(() => { P.confirmed = id; clearTimeout(timer); ok(id); }));
    });
  }

  // The linear (2x2) part of an element's transform to the scene, as [a, b, c, d] = [[a, c], [b, d]]. HTML:
  // the product of every ancestor's computed CSS transform (translations and origins do not change the 2x2 part; a 3D
  // transform contributes its m11 m12 m21 m22). SVG: getCTM() up to each owner <svg>, then that <svg>'s CSS chain.
  const lin = (e) => {
    const tf = getComputedStyle(e).transform;
    if (!tf || tf === "none") return [1, 0, 0, 1];
    const m = new DOMMatrixReadOnly(tf);
    return [m.a, m.b, m.c, m.d];
  };
  const mul = (p, q) => [p[0] * q[0] + p[2] * q[1], p[1] * q[0] + p[3] * q[1], p[0] * q[2] + p[2] * q[3], p[1] * q[2] + p[3] * q[3]];
  function screenMatrix(el, root) {
    let acc = [1, 0, 0, 1], e = el;
    while (e instanceof SVGElement && e.ownerSVGElement) {
      const c = e.getCTM && e.getCTM();
      if (c) acc = mul([c.a, c.b, c.c, c.d], acc);
      e = e.ownerSVGElement;
    }
    for (; e && e.nodeType === 1; e = e.parentElement) acc = mul(lin(e), acc);
    return acc;
  }
  function ownText(el) {
    let s = "";
    for (const n of el.childNodes) if (n.nodeType === 3) s += n.textContent;
    return s.trim().length > 0;
  }
  const r6 = (v) => Number.isFinite(v) ? Math.round(v * 1e6) / 1e6 : v;
  function geometryOf(el, root, rr) {
    const b = el.getBoundingClientRect(), cs = getComputedStyle(el), m = screenMatrix(el, root);
    const own = lin(el);
    return { m: m.map(r6), own_det: r6(own[0] * own[3] - own[1] * own[2]),
      box: [r3(b.left - rr.left), r3(b.top - rr.top), r3(b.width), r3(b.height)],
      text: ownText(el), font_px: r3(parseFloat(cs.fontSize) || 0),
      parent: el.parentElement && el.parentElement !== root && root.contains(el.parentElement) ? describe(root, el.parentElement) : ":scope" };
  }

  async function states(times, sels, opts = {}) {
    const P = window.__dkProbe, out = {}, geo = {}, els = [], missing = [];
    const want = sels && sels.length ? sels : [...P.byDesc.keys()];
    for (const s of want) {
      let el = P.byDesc.get(s);
      if (!el) { try { el = P.root.querySelector(s); } catch (e) { el = null; } }
      if (el) els.push([s, el]); else missing.push(s);
    }
    if (missing.length) return { missing, known: [...P.byDesc.keys()] };
    P.tl.pause(); P.tl.render(0, false, true);
    for (const t of times) {
      let id;
      try { id = await seek(P, t, opts.settle); } catch (e) { return { error: String(e.message || e) }; }
      if (P.confirmed !== id) return { error: `seek ${id} (t=${t}) read before it was confirmed (confirmed ${P.confirmed})` };
      const row = {}, grow = {}, rr = opts.geometry ? P.root.getBoundingClientRect() : null;
      for (const [s, el] of els) {
        const v = P.read(el, P.root), o = {};
        for (const k of ["x", "y", "scale", "opacity", "visible", "rotation"])
          o[k] = typeof v[k] === "boolean" ? v[k] : r3(+v[k] || 0);
        row[s] = o;
        if (opts.geometry) grow[s] = { ...geometryOf(el, P.root, rr), visible: o.visible, opacity: o.opacity };
      }
      out[t.toFixed(3)] = row;
      if (opts.geometry) geo[t.toFixed(3)] = grow;
    }
    return opts.geometry ? { states: out, geometry: geo, seeks: P.seq } : { states: out, seeks: P.seq };
  }
  window.__dkProbeApi = { load, states };
})();
"""


class Session:
    """One Chrome for many probe calls (an audit over 17 scenes must not launch Chrome 17 times).

        with Session(proj) as s:
            sc = s.scene("s03-radar")          # loads it once
            sc.tweens, sc.tracked
            sc.states([0, 1.5])                # {"0.000": {target: props}}
    """

    def __init__(self, proj: Path, settle: str = "sync"):
        if settle not in SETTLE:
            fail(f"settle '{settle}' is not known", did_you_mean(settle, list(SETTLE)))
        self.proj = Path(proj).resolve()
        self.settle = settle

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._b = self._pw.chromium.launch(channel="chrome")
        self._page = None
        return self

    def __exit__(self, *exc):
        if self._page:
            self._page.close()
        self._b.close()
        self._pw.stop()

    def scene(self, sid: str) -> "LoadedScene":
        from assemble import open_scene
        comp = check_scene(self.proj, sid)
        if self._page:
            self._page.close()
        page, errors = open_scene(self._b, self.proj, sid)
        self._page = page
        if errors:
            fail(f"{sid}: the scene script failed: {errors}", f"xv shots {self.proj.name} {sid} 0 shows the error")
        page.evaluate("() => document.fonts.ready.then(() => true)")
        page.evaluate(PROBE_JS)
        r = page.evaluate("(sid) => window.__dkProbeApi.load(sid)", sid)
        if r.get("error"):
            fail(f"{sid}: {r['error']}", "rebuild the project (xv build)")
        meta = composition_meta(comp.read_text())
        return LoadedScene(self.proj, sid, page, meta, r, self.settle)


class LoadedScene:
    def __init__(self, proj: Path, sid: str, page, meta: dict, r: dict, settle: str = "sync"):
        self.proj, self.sid, self.page, self.meta, self.settle = proj, sid, page, meta, settle
        self.seeks = 0
        self.tweens = sorted(r["tweens"], key=lambda w: (w["start"], w["target"], w["props"], w["end"]))
        self.tracked = r["tracked"]
        self.reader = r["reader"]
        self.tl_duration = r["tl_duration"]

    def _read(self, times: list[float], targets: list[str] | None, geometry: bool) -> dict:
        ts = norm_times(times)
        r = self.page.evaluate("([ts, sels, o]) => window.__dkProbeApi.states(ts, sels, o)",
                               [ts, targets or [], {"settle": self.settle, "geometry": geometry}])
        if r.get("missing"):
            bad = r["missing"][0]
            fail(f"{self.sid}: no element '{bad}' in the scene", did_you_mean(bad, r["known"]))
        if r.get("error"):
            fail(f"{self.sid}: {r['error']}", "a seek was never confirmed by the page; try --settle sync, or rebuild")
        self.seeks = r["seeks"]
        return r

    def states(self, times: list[float], targets: list[str] | None = None) -> dict:
        return self._read(times, targets, False)["states"]

    def geometry(self, times: list[float], targets: list[str] | None = None) -> dict:
        """{"t.ttt": {target: geometry record}} (see the module docstring); states are not returned."""
        g = self._read(times, targets, True)["geometry"]
        return {t: {tg: enrich_geometry(v) for tg, v in row.items()} for t, row in g.items()}


def result(sc: LoadedScene, times: list[float], targets: list[str] | None = None, geometry: bool = False) -> dict:
    ts = norm_times(times)
    r = {"schema_version": SCHEMA_VERSION, "project": sc.proj.name, "scene": sc.sid,
         "duration": sc.meta["duration"], "timeline_duration": sc.tl_duration, "reader": sc.reader,
         "times": ts, "states": sc.states(ts, targets), "tweens": sc.tweens}
    if geometry:
        r["geometry"] = sc.geometry(ts, targets)
    return r


def probe(proj: Path, sid: str, times: list[float], targets: list[str] | None = None, geometry: bool = False,
          settle: str = "sync") -> dict:
    """The probe JSON for one scene (one Chrome launch). For many scenes, use Session."""
    with Session(proj, settle) as s:
        return result(s.scene(sid), times, targets, geometry)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("scene")
    ap.add_argument("--times", default="0", help="comma-separated scene-local seconds (default 0)")
    ap.add_argument("--target", action="append", default=[], help="a tracked element description or a selector "
                    "inside the scene (repeatable; default: every tracked element)")
    ap.add_argument("--out", default="", help="write the JSON here instead of stdout")
    ap.add_argument("--geometry", action="store_true", help="also report each element's screen matrix, singular "
                    "values, degenerate flag and box")
    ap.add_argument("--settle", choices=SETTLE, default="sync", help="confirm each seek right after the forced render "
                    "(sync, default) or after two animation frames (frame)")
    a = ap.parse_args()
    try:
        times = [float(x) for x in a.times.split(",") if x.strip()]
    except ValueError:
        fail(f"--times '{a.times}' is not a list of numbers", "e.g. --times 0,1.5,3")
    r = probe(Path(a.project), a.scene, times, a.target, a.geometry, a.settle)
    text = json.dumps(r, indent=1)
    if a.out:
        Path(a.out).write_text(text)
        print(f"{a.scene}: {len(r['times'])} times × {len(next(iter(r['states'].values()), {}))} elements, "
              f"{len(r['tweens'])} tweens → {a.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
