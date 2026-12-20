"""Ease comparison: one scene rendered once per ease, side by side, for the owner to pick.

    python3 $ENGINE/variants.py <project> <scene> --eases "power3.out,sine.inOut,expo.out" [--window 1.2-3.4]
                                [--include-linear] [--fps 30|15] [--no-authored]

For each ease (plus "authored", the scene as written, unless --no-authored) it loads the scene's built composition
headless (compositions/<scene>.html, as assemble.py's scene check does), sets that ease on every tween that starts
inside the window (scene-local seconds, half-open [a, b) on the 30 fps grid; default the whole scene), seeks the
scene frame by frame and writes:
  review/variants/<scene>/<ease>.mp4   the clip (960 px wide, silent) from a to the end of the last changed tween
  review/variants/<scene>/<ease>.png   a contact sheet of 6 frames across the same span
  review/variants-<scene>.json         the manifest (schema_version 1): window, clip span, eases, tweens changed
  review/variants-<scene>.html         the clips side by side; "Copy choice" gives a line `./xv feedback` files:
                                       - 00-overview s03-radar ease: CHANGE — expo.out for tweens starting …

How the ease is overridden: after the scene script builds `tl`, every tween under it
(tl.getChildren(true, true, false)) whose start (walked up to tl) is inside the window gets `vars.ease` and GSAP's
parsed `_ease` set to the new curve; the start and end values are untouched, so from()/fromTo() tweens keep their
recorded values. Tweens with no duration are never touched; linear ones ("none", camera drift, measured `keys`
curves) only with --include-linear. The page checks the override took (the tween's curve equals gsap.parseEase at
0.3 and 0.7) and fails loudly if a GSAP update changed that internal.

Needs: the scene built (`./xv build NN` or `./xv shots NN <scene> 0`), Python Playwright with Chrome, ffmpeg, and
the network for GSAP (the same CDN script assemble.py injects). The owner picks; nothing here writes script text.
"""
import argparse, difflib, html, json, math, re, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from assemble import GSAP, sheet  # noqa: E402
from fingerprint import num  # noqa: E402

FPS = 30
STRIP_FRAMES = 6
FAMILIES = ["power0", "power1", "power2", "power3", "power4", "quad", "cubic", "quart", "quint", "strong", "sine",
            "expo", "circ", "back", "elastic", "bounce"]
EASES = sorted(["none", "linear"] + [f"{f}.{k}" for f in FAMILIES for k in ("in", "out", "inOut")])
EASE_RE = re.compile(r"^(?P<base>[A-Za-z0-9]+(?:\.(?:in|out|inOut))?)(?P<args>\([\d.,\s]*\))?$")
LINEAR = {"none", "linear", "power0.in", "power0.out", "power0.inOut"}


# ---------------------------------------------------------------- pure
def frame_of(t: float, fps: int = FPS) -> int:
    return math.floor(t * fps + 0.5)


def parse_eases(spec: str) -> list[str]:
    """'power3.out, expo.out' → ['power3.out', 'expo.out']. Unknown names fail with the nearest known ones.
    Parameters are allowed on the families that take them: back.out(1.7), elastic.out(1, 0.3); steps(5)."""
    out = []
    for raw in [s.strip() for s in spec.split(",") if s.strip()]:
        m = EASE_RE.match(raw)
        base = m["base"] if m else raw
        if base not in EASES and base != "steps":
            near = difflib.get_close_matches(base, EASES, n=3, cutoff=0.5)
            raise ValueError(f"unknown ease {raw!r}" + (f"; did you mean {', '.join(near)}?" if near else "")
                             + " (fix: a GSAP ease such as power3.out, sine.inOut, expo.out, back.out(1.7))")
        if base == "steps" and not (m and m["args"]):
            raise ValueError("steps needs a count, e.g. steps(5)")
        if raw not in out:
            out.append(raw)
    if not out:
        raise ValueError("no eases given (fix: --eases \"power3.out,sine.inOut,expo.out\")")
    return out


def parse_window(spec: str, duration: float) -> tuple[float, float]:
    """'1.2-3.4' → (1.2, 3.4) in scene-local seconds; '' → the whole scene (0, duration)."""
    if not spec:
        return 0.0, round(duration, 3)
    m = re.fullmatch(r"\s*([\d.]+)\s*-\s*([\d.]+)\s*", spec)
    if not m:
        raise ValueError(f"window {spec!r} is not a-b in seconds (fix: --window 1.2-3.4)")
    a, b = float(m[1]), float(m[2])
    if not 0 <= a < b <= duration + 1 / FPS:
        raise ValueError(f"window {a}-{b} is outside the scene (0-{duration:.2f} s) or empty")
    return a, b


def in_window(start: float, window: tuple[float, float]) -> bool:
    """A tween starting at `start` (scene-local) is inside [a, b), compared as whole frames."""
    return frame_of(window[0]) <= frame_of(start) < frame_of(window[1])


def select_tweens(tweens: list[dict], window: tuple[float, float], include_linear: bool = False) -> list[int]:
    """Indexes of the tweens an ease override changes: duration > 0, start inside the window, and not linear
    (unless include_linear). Each tween: {start, end, ease} with ease the authored name ('' for a custom function)."""
    out = []
    for i, t in enumerate(tweens):
        if frame_of(t["end"]) <= frame_of(t["start"]) or not in_window(t["start"], window):
            continue
        if not include_linear and (t.get("ease") or "").split("(")[0] in LINEAR | {""}:
            continue
        out.append(i)
    return out


def clip_span(tweens: list[dict], chosen: list[int], window: tuple[float, float], duration: float) -> tuple[float, float]:
    """The part of the scene each variant shows: from the window start to 0.4 s after the last changed tween ends
    (never past the scene); the whole window when nothing changed."""
    end = max([tweens[i]["end"] for i in chosen], default=window[1])
    return window[0], round(min(duration, max(end + 0.4, window[0] + 1.0)), 3)


def span_frames(span: tuple[float, float], fps: int) -> list[float]:
    """Seek times for a clip at `fps`: every frame from span start up to (not including) span end."""
    a, n = span[0], max(1, frame_of(span[1] - span[0], fps))
    return [round(a + k / fps, 4) for k in range(n)]


def strip_times(span: tuple[float, float], n: int = STRIP_FRAMES) -> list[float]:
    a, b = span
    return [round(a + (b - a) * k / (n - 1), 3) for k in range(n)]


def slug(ease: str) -> str:
    return re.sub(r"[^\w.]+", "-", ease).strip("-")


def choice_line(project: str, scene: str, ease: str, window: tuple[float, float], whole: bool) -> str:
    """The 'Copy choice' text, in the shape `./xv feedback` files (- <video> <label>: OK|CHANGE — note)."""
    if ease == "authored":
        return f"- {project} {scene} ease: OK — keep the authored eases"
    where = "for every tween in the scene" if whole else f"for tweens starting {window[0]:.2f}-{window[1]:.2f} s (scene time)"
    return f"- {project} {scene} ease: CHANGE — {ease} {where}"


def manifest(project: str, scene: str, window: tuple[float, float], whole: bool, span: tuple[float, float], fps: int,
             variants: list[dict]) -> dict:
    return {"schema_version": 1, "project": project, "scene": scene, "window": list(window), "whole_scene": whole,
            "span": list(span), "fps": fps, "variants": variants}


def page(m: dict) -> str:
    """The side-by-side page from a manifest. Pure: same manifest → same bytes."""
    e = lambda s: html.escape(str(s), quote=True)  # noqa: E731
    cards = []
    for v in m["variants"]:
        line = choice_line(m["project"], m["scene"], v["ease"], tuple(m["window"]), m["whole_scene"])
        cards.append(f'<section class="card"><h2>{e(v["ease"])}</h2><div class="mono">'
                     + ("as written, for reference" if v["ease"] == "authored" else f'{v["changed"]} tweens changed')
                     + f'</div><video src="{e(v["clip"])}" controls muted loop playsinline preload="auto"></video>'
                     f'<img src="{e(v["strip"])}" alt="frames of {e(v["ease"])}"><button class="primary pick" '
                     f'data-line="{e(line)}">Copy choice</button></section>')
    win = "the whole scene" if m["whole_scene"] else f'tweens starting {m["window"][0]:.2f}-{m["window"][1]:.2f} s'
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport"
content="width=device-width,initial-scale=1"><title>Eases · {e(m["scene"])}</title>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet"><style>
:root{{--paper:#F2F5F8;--card:#FFFFFF;--ink:#16212E;--muted:#6B665C;--line:#D3DBE4;--red:#B5305C}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font:15px/1.5 "IBM Plex Sans",system-ui,sans-serif}}
header{{padding:14px 32px;border-bottom:1px solid var(--line);display:flex;gap:16px;align-items:center;flex-wrap:wrap}}
h1{{font:600 24px/1.2 'IBM Plex Sans',sans-serif;margin:0}}h2{{font:600 20px/1.3 'IBM Plex Sans',sans-serif;margin:0}}
.mono{{font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:12px;color:var(--muted)}}
main{{padding:24px 32px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}}
video,img{{width:100%;display:block;margin-top:8px;border-radius:6px;background:#000}}
button{{border:1px solid var(--line);background:#fff;border-radius:6px;padding:6px 12px;cursor:pointer;font:inherit}}
.primary{{background:var(--red);color:#fff;border:0;margin-top:10px}}
@media (max-width:700px){{header,main{{padding-left:16px;padding-right:16px}}}}
</style></head><body><header><h1>Eases · {e(m["project"])} · {e(m["scene"])}</h1><span class="mono">{e(win)} · clip
{m["span"][0]:.2f}-{m["span"][1]:.2f} s · {m["fps"]} fps</span><button id="all">Play all from the start</button></header>
<main><div class="grid">{"".join(cards)}</div><p class="mono">Pick the one that feels right, click Copy choice, paste it
into Claude Code (./xv feedback files it).</p></main><script>
const vids=[...document.querySelectorAll('video')];
document.getElementById('all').onclick=()=>{{vids.forEach(v=>{{v.pause();v.currentTime=0}});vids.forEach(v=>v.play())}};
document.querySelectorAll('.pick').forEach(b=>b.onclick=()=>navigator.clipboard.writeText(b.dataset.line).then(
()=>{{b.textContent='Copied'}},()=>{{prompt('Copy this:',b.dataset.line)}}));
</script></body></html>
"""


# ---------------------------------------------------------------- browser (I/O)
PROBE = """([sid, ease, win, includeLinear]) => {
  const tl = window.__timelines[sid];
  if (!tl) throw new Error('timeline not registered: ' + sid);
  const all = tl.getChildren(true, true, false);
  const startOf = (tw) => { let t = tw.startTime(), p = tw.parent;
    while (p && p !== tl) { t = p.startTime() + t / p.timeScale(); p = p.parent; } return t; };
  const list = all.map(tw => { const s = startOf(tw), e = typeof tw.vars.ease;
    return { start: s, end: s + tw.duration(), ease: e === 'string' ? tw.vars.ease : (e === 'undefined' ? 'power1.out' : '') }; });
  return { dur: tl.duration(), tweens: list };
}"""

APPLY = """([sid, ease, idx]) => {
  const tl = window.__timelines[sid], all = tl.getChildren(true, true, false), f = gsap.parseEase(ease);
  if (typeof f !== 'function') throw new Error('GSAP does not know the ease ' + ease);
  for (const i of idx) { all[i].vars.ease = ease; all[i]._ease = f; }
  tl.seek(tl.duration(), false); tl.seek(0, false);   // initialise every tween, then back to the start
  for (const i of idx) { const g = all[i]._ease;
    if (typeof g !== 'function' || Math.abs(g(0.3) - f(0.3)) > 1e-9 || Math.abs(g(0.7) - f(0.7)) > 1e-9)
      throw new Error('ease override did not take on tween ' + i + ' (GSAP internals changed? see variants.py)'); }
  return idx.length;
}"""


def harness_src(proj: Path, sid: str) -> str:
    comp = proj / "compositions" / f"{sid}.html"
    src = comp.read_text().replace("<template>", "").replace("</template>", "")
    return src.replace("<head>", f'<head><script src="{GSAP}"></script><link rel="stylesheet" href="kit/desk.css">'
                       '<script src="kit/desk.js"></script><script>window.__timelines = {};</script>', 1)


def load(browser, proj: Path, sid: str):
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    harness = proj / f".harness-variants-{sid}.html"
    harness.write_text(harness_src(proj, sid))
    try:
        page.goto(harness.as_uri(), wait_until="networkidle")
    finally:
        harness.unlink()
    if errors:
        raise SystemExit(f"{sid}: the scene script failed: {errors}\n  fix: ./xv shots {num(proj.name)} {sid} 0")
    page.wait_for_timeout(400)  # local fonts settle, as in assemble.run_scenes
    return page


def shoot(page, sid: str, times: list[float], folder: Path) -> list[Path]:
    files = []
    for k, t in enumerate(times):
        page.evaluate(f'void window.__timelines["{sid}"].seek({t}, false)')
        f = folder / f"f{k:05d}.jpg"
        page.screenshot(path=str(f), type="jpeg", quality=88)
        files.append(f)
    return files


def encode(frames_dir: Path, fps: int, out: Path) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(frames_dir / "f%05d.jpg"),
                    "-vf", "scale=960:-2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(out)], check=True)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Render one scene once per ease, side by side, for the owner to pick.")
    ap.add_argument("project")
    ap.add_argument("scene")
    ap.add_argument("--eases", required=True, help='comma list, e.g. "power3.out,sine.inOut,expo.out"')
    ap.add_argument("--window", default="", help="a-b scene-local seconds; tweens starting inside change (default all)")
    ap.add_argument("--include-linear", action="store_true", help="also change linear tweens (drift, keys curves)")
    ap.add_argument("--no-authored", action="store_true", help="leave out the scene-as-written reference")
    ap.add_argument("--fps", type=int, choices=[30, 15], default=30, help="clip frame rate (15 halves the time)")
    a = ap.parse_args(argv)
    proj = Path(a.project).resolve()
    try:
        eases = parse_eases(a.eases)
    except ValueError as e:
        sys.exit(str(e))
    tlf = proj / "timeline.json"
    if not tlf.exists():
        sys.exit(f"{proj}: no timeline.json (fix: run this on a project folder, after ./xv voice NN)")
    ids = [s["id"] for s in json.loads(tlf.read_text())["scenes"]]
    if a.scene not in ids:
        near = difflib.get_close_matches(a.scene, ids, n=3, cutoff=0.3)
        sys.exit(f"no scene {a.scene!r} in timeline.json" + (f"; did you mean {', '.join(near)}?" if near else ""))
    comp, frag = proj / "compositions" / f"{a.scene}.html", proj / "scenes" / f"{a.scene}.html"
    if not comp.exists() or not (proj / "kit").exists():
        sys.exit(f"{a.scene} is not built.\n  fix: ./xv shots {num(proj.name)} {a.scene} 0   (or ./xv build {num(proj.name)})")
    if frag.exists() and frag.stat().st_mtime > comp.stat().st_mtime:
        sys.exit(f"compositions/{a.scene}.html is older than scenes/{a.scene}.html.\n"
                 f"  fix: ./xv shots {num(proj.name)} {a.scene} 0   (rebuilds the scene)")
    shutil.which("ffmpeg") or sys.exit("ffmpeg not found (fix: brew install ffmpeg)")

    from playwright.sync_api import sync_playwright
    out_dir = proj / "review" / "variants" / a.scene
    out_dir.mkdir(parents=True, exist_ok=True)
    runs = (["authored"] if not a.no_authored else []) + eases
    variants, span, window, whole = [], None, None, not a.window
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(channel="chrome")
        for ease in runs:
            pg = load(browser, proj, a.scene)
            info = pg.evaluate(PROBE, [a.scene, ease, [], a.include_linear])
            if window is None:
                try:
                    window = parse_window(a.window, info["dur"])
                except ValueError as e:
                    sys.exit(str(e))
            chosen = select_tweens(info["tweens"], window, a.include_linear)
            if not chosen:
                sys.exit(f"no tween starts inside {window[0]}-{window[1]} s in {a.scene}"
                         + ("" if a.include_linear else " (linear ones are skipped: --include-linear)"))
            span = span or clip_span(info["tweens"], chosen, window, info["dur"])
            changed = 0 if ease == "authored" else pg.evaluate(APPLY, [a.scene, ease, chosen])
            fdir = Path(tmp) / slug(ease)
            fdir.mkdir()
            shoot(pg, a.scene, span_frames(span, a.fps), fdir)
            encode(fdir, a.fps, out_dir / f"{slug(ease)}.mp4")
            sdir = Path(tmp) / f"{slug(ease)}-strip"
            sdir.mkdir()
            shots = [p.rename(sdir / f"at-{t:05.2f}.jpg") for p, t in
                     zip(shoot(pg, a.scene, strip_times(span), sdir), strip_times(span))]
            sheet(shots, out_dir / f"{slug(ease)}.png")
            pg.close()
            rel = f"variants/{a.scene}/{slug(ease)}"
            variants.append({"ease": ease, "clip": rel + ".mp4", "strip": rel + ".png", "changed": changed})
            print(f"{ease:16} {changed:3} tweens changed → review/{rel}.mp4")
        browser.close()
    m = manifest(proj.name, a.scene, window, whole, span, a.fps, variants)
    (proj / "review" / f"variants-{a.scene}.json").write_text(json.dumps(m, indent=1, sort_keys=True) + "\n")
    out = proj / "review" / f"variants-{a.scene}.html"
    out.write_text(page(m))
    print(out)


if __name__ == "__main__":
    main()
