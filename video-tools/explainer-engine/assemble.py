"""Assemble an explainer video's HyperFrames project from authored scene fragments and the design screens.

    python3 $ENGINE/assemble.py <project> --design <design>
    python3 $ENGINE/assemble.py <project> --design … --only s03-watering --shots 0.5,3,6.2

--only builds one scene's composition and runs it headless without touching index.html, kit/ or assets/ (safe for
several agents working on different scenes at once); --shots also saves frames of that scene alone at the given
scene-local times to snapshots/<id>/at-<t>.png (and a contact sheet), the fast loop while authoring a scene.

Inputs in <project>:
  timeline.json            scene order, starts, durations, voice clips (timeline.py)
  scenes/<id>.html         one authored fragment per scene (format below)
  .map/<Screen>.json       element boxes per screen (screen_map.py)
  vo/<id>.wav              the voice clips
Writes:
  compositions/<id>.html   one templated sub-composition per scene: the paper ground, the camera rig, the real screen
                           markup (body of <design>/screens/<Screen>.html, images → assets/), the overlays, the script
  index.html               the master: one host slot per scene, the voice <audio> clips, the SFX cues
  kit/                     copied from the engine's kit/ (desk.css, desk.js, fonts, sfx)
  assets/                  the design images the screens use
  cues.json                every SFX cue in global time

Fragment format (scenes/<id>.html):
  <!-- screens: Board, s01-4 -->          screen layers, bottom to top; the first is visible at t = 0
  <!-- sfx: tick@2.4 whoosh@9.1 -->       cues in scene-local seconds (kit/sfx/<name>.wav)
  <!-- overlay: 0.5 -->                   the slot starts 0.5 s early and ends 0.5 s late on track 2, over the
                                          neighbouring scenes, with a transparent ground (chapter cards, end card);
                                          scene-local time 0 is then 0.5 s before the scene's own start
  <style> … </style>                      optional scene CSS (scope it under #<id>)
  <!-- stage --> … <!-- /stage -->        optional markup in SCREEN pixels, above the screens
  <!-- root --> … <!-- /root -->          optional markup in FRAME pixels (1920×1080), above the camera
  <script> … </script>                    the scene timeline. In scope: tl (paused), D (Desk.scene), MAP,
                                          DUR (scene length), VO / VO_LEN (voice start and length, scene-local),
                                          SAY("phrase") → scene-local time the phrase is spoken (estimated from the
                                          clip's pauses and the text), $ (querySelector inside this scene)
"""
import argparse, json, re, shutil, subprocess, sys, wave
from pathlib import Path

KIT = Path(__file__).resolve().parent / "kit"
GSAP = "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"


def fontface(prefix: str, proj: Path | None = None) -> str:
    css = (KIT / "fonts" / "fonts.css").read_text()
    if proj is not None:
        css += project_fonts(proj)
    return css.replace("url('fonts/", f"url('{prefix}fonts/")


def lib_tags(proj: Path) -> str:
    """<script> tags for the approved libraries the project's libs.json asks for (libs.py), copied into its
    kit/libs after a hash check. Loaded after GSAP and before the kit. No libs.json: no tags."""
    import hashlib
    import libs as L
    tags = []
    for e in L.project_libs(proj):
        src = L.LIB / e["file"]
        if hashlib.sha256(src.read_bytes()).hexdigest() != e["sha256"]:
            raise SystemExit(f"libs: {e['file']} does not match its pinned sha256 (libs.py check)")
        dest = proj / "kit" / "libs" / e["file"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copy2(src, dest)
        tags.append(f'<script src="kit/libs/{e["file"]}"></script>')
    return "".join(tags)


def project_fonts(proj: Path) -> str:
    """extra families a project asks for in fonts.json ({"schema_version": 1, "families": [...]}), copied
    from the engine's shared fonts/ library into the project's kit/fonts and returned as @font-face rules. A
    project without fonts.json gets only the kit's own families."""
    f = proj / "fonts.json"
    if not f.exists():
        return ""
    import fonts as F
    spec = json.loads(f.read_text())
    if spec.get("schema_version") != 1 or not isinstance(spec.get("families"), list):
        raise SystemExit(f"{f}: want {{\"schema_version\": 1, \"families\": [...]}}")
    entries = F.entries_for(F.load_manifest(), spec["families"])
    dest = proj / "kit" / "fonts"
    dest.mkdir(parents=True, exist_ok=True)
    for e in entries:
        if not (dest / e["file"]).exists():
            shutil.copy2(F.LIB / e["file"], dest / e["file"])
    return F.font_face_css(entries)


KIT_FAMILIES = ["IBM Plex Sans", "IBM Plex Mono", "Newsreader"]  # the kit's own fonts (kit/fonts)


def write_notices(proj: Path) -> Path:
    """kit/NOTICES.txt in the project's kit copy: licence, version and source of every third-party library and
    font family this project loads (libs.json, the kit's fonts, fonts.json). Deterministic; a missing licence fails."""
    import fonts as F
    import libs as L
    fam = list(KIT_FAMILIES)
    f = proj / "fonts.json"
    if f.exists():
        fam += json.loads(f.read_text()).get("families", [])
    text = "\n".join(x for x in (L.notices([e["name"] for e in L.project_libs(proj)]), F.notices(fam)) if x)
    out = proj / "kit" / "NOTICES.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n")
    return out


def speech_segments(wav: Path) -> list[tuple[float, float]]:
    """Non-silent stretches of a clip (silencedetect at -40 dB, 0.25 s)."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "silencedetect=n=-40dB:d=0.25", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    dur = float(re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()[2]) + \
        60 * float(re.search(r"Duration: (\d+):(\d+)", err).groups()[1])
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    segs, t = [], 0.0
    for s, e in zip(starts, ends + [dur] * (len(starts) - len(ends))):
        if s > t:
            segs.append((t, s))
        t = e
    if t < dur:
        segs.append((t, dur))
    return [(round(a, 3), round(b, 3)) for a, b in segs if b - a > 0.05]


def phrase_times(text: str, segs: list[tuple[float, float]]) -> dict:
    """Map each word position of `text` to a time, spreading characters over the speech-only time."""
    speech = sum(b - a for a, b in segs) or 1.0
    out, n = {}, len(text)
    for m in re.finditer(r"\S+", text):
        f = m.start() / n * speech
        acc = 0.0
        for a, b in segs:
            if acc + (b - a) >= f:
                out[m.start()] = round(a + (f - acc), 3)
                break
            acc += b - a
    return out


_WARNED: set = set()


def spoken_at(proj: Path, scene: dict) -> dict:
    """{character offset: seconds into the clip} for SAY(). Measured word starts from vo/words.json when it exists
    (the character spread was off by a median 0.24 s, max 1.64 s); a stale or reworded words.json fails loudly.
    Without it, the old estimate (characters spread over speech time) with one warning per project."""
    if (proj / "vo" / "words.json").exists():
        import words as W
        doc = W.load_words(proj)  # checks schema_version and each clip's sha256
        ln = W.line_words(doc, Path(scene["vo"]).stem, scene["text"])
        return {w["at"]: round(w["start"], 3) for w in ln["words"]}
    if proj not in _WARNED:
        _WARNED.add(proj)
        print(f"  (no vo/words.json: SAY times are estimated from characters; ./xv words {proj.name} measures them)")
    return phrase_times(scene["text"], speech_segments(proj / scene["vo"]))


def screen_markup(design: Path, name: str, assets: set) -> str:
    raw = (design / "screens" / f"{name}.html").read_text()
    body = re.search(r"<body[^>]*>(.*)</body>", raw, re.S)[1]
    for a in re.findall(r"\.\./assets/([\w.\-]+)", body):
        assets.add(a)
    return body.replace("../assets/", "assets/")


def parse_fragment(src: str) -> dict:
    def block(tag):
        m = re.search(rf"<!-- {tag} -->(.*?)<!-- /{tag} -->", src, re.S)
        return m[1].strip() if m else ""
    screens = re.search(r"<!-- screens: (.*?) -->", src)
    sfx = re.search(r"<!-- sfx: (.*?) -->", src)
    overlay = re.search(r"<!-- overlay: ([\d.]+) -->", src)
    style = re.search(r"<style>(.*?)</style>", src, re.S)
    script = re.search(r"<script>(.*?)</script>", src, re.S)
    return {
        "screens": [s.strip() for s in screens[1].split(",") if s.strip() and s.strip() != "none"] if screens else [],
        "sfx": [(n, float(t)) for n, t in re.findall(r"([\w-]+)@([\d.]+)", sfx[1])] if sfx else [],
        "style": style[1] if style else "", "stage": block("stage"), "root": block("root"),
        "script": script[1] if script else "",
        "overlay": float(overlay[1]) if overlay else 0.0,
    }


def compose_scene(sid: str, frag: dict, scene: dict, design: Path, proj: Path, assets: set) -> str:
    screens = "".join(f'<div class="dk-screen" data-screen="{n}">{screen_markup(design, n, assets)}</div>'
                      for n in frag["screens"])
    mp = {}
    for n in frag["screens"]:
        rows = json.loads((proj / ".map" / f"{n}.json").read_text())
        mp[n] = [[r["text"], r["x"], r["y"], r["w"], r["h"], r.get("words", [])] for r in rows if r["text"]]
    ov = frag["overlay"]
    scene = {**scene, "duration": round(scene["duration"] + 2 * ov, 3)}
    if "vo_local" in scene:
        scene["vo_local"] = round(scene["vo_local"] + ov, 3)
    vo_local = scene.get("vo_local", 0.0)
    vo_len = scene.get("vo_duration", 0.0)
    times = {}
    if scene.get("vo"):
        times = {"text": scene["text"], "at": spoken_at(proj, scene), "source": "chars"}
        times["source"] = "words" if (proj / "vo" / "words.json").exists() else "chars"
    if frag["screens"]:
        stage = (f'<div class="dk-stagepos"><div class="dk-stage">{screens}{frag["stage"]}'
                 f'<div class="dk-over"></div></div></div>')
    else:
        stage = f'{frag["stage"]}<div class="dk-over" style="left:110px;top:9px;transform:scale(1.18);transform-origin:0 0"></div>'
    return f"""<!doctype html>
<html><head><meta charset="UTF-8" /></head>
<body>
<template>
<style>
{fontface("kit/", proj)}
#{sid} {{ position: absolute; inset: 0; }}
{frag["style"]}
</style>
<div id="{sid}" data-composition-id="{sid}" data-width="1920" data-height="1080">
<div class="dk-root{' dk-clear' if ov else ''}">
<div class="dk-paper"{' style="opacity:0"' if ov else ''}></div>
<div class="dk-cam"><div class="dk-drift">{stage}</div></div>
{frag["root"]}
</div>
</div>
<script>
(function () {{
  const root = document.getElementById("{sid}");
  const $ = (s) => root.querySelector(s);
  const MAP = {json.dumps(mp, separators=(",", ":"))};
  const DUR = {scene["duration"]}, VO = {vo_local}, VO_LEN = {vo_len}, OV = {ov};
  const SPOKEN = {json.dumps(times, separators=(",", ":"))};
  const SAY = (phrase) => {{
    const i = (SPOKEN.text || "").toLowerCase().indexOf(phrase.toLowerCase());
    if (i < 0) throw new Error("SAY: phrase not in the voice line: " + phrase);
    const keys = Object.keys(SPOKEN.at).map(Number).sort((a, b) => a - b);
    let k = keys[0];
    for (const x of keys) if (x <= i) k = x;
    return VO + SPOKEN.at[k];
  }};
  const tl = gsap.timeline({{ paused: true }});
  const D = Desk.scene(root, MAP);
{frag["script"]}
  window.__timelines["{sid}"] = tl;
  (window.__hfCues = window.__hfCues || {{}})["{sid}"] = D.cues;
  (window.__hfChecks = window.__hfChecks || {{}})["{sid}"] = D.checks || [];
}})();
</script>
</template>
</body></html>
"""


STAGES = ("card", "bleed")


def stage_mode(proj: Path) -> str:
    """The project's stage: "card" (default; the 1440×900 screen as a card on the paper ground) or "bleed"
    (the screen fills the frame edge to edge with a 2.5 % overscan: 1968×1230, 24 px past each side, 75 px top and bottom), from stage.json
    {"schema_version": 1, "stage": "bleed"}. Fails loudly on anything else."""
    f = proj / "stage.json"
    if not f.exists():
        return "card"
    v = json.loads(f.read_text()).get("stage", "card")
    if v not in STAGES:
        sys.exit(f"{f}: stage must be one of {', '.join(STAGES)} (got {v!r})")
    return v


def stage_tag(proj: Path) -> str:
    """The <script> that tells the kit its stage before desk.js runs; empty for the default card."""
    return '<script>document.documentElement.dataset.dkStage = "bleed";</script>' if stage_mode(proj) == "bleed" else ""


def open_scene(browser, proj: Path, sid: str):
    """Load one built scene headless (template unwrapped) with GSAP + the kit, as the build and the probe both do.
    Returns (page, errors): `errors` lists the page's script errors and console.error messages, in the order they
    happened; the page stays open for the caller."""
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    src = (proj / "compositions" / f"{sid}.html").read_text().replace("<template>", "").replace("</template>", "")
    src = src.replace("<head>", f'<head><script src="{GSAP}"></script>{lib_tags(proj)}'
                      f'{stage_tag(proj)}<link rel="stylesheet" href="kit/desk.css"><script src="kit/desk.js"></script>'
                      '<script>window.__timelines = {};</script>', 1)
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    # console.error counts as a failure too (a helper that logs instead of throwing); warnings and logs do not
    page.on("console", lambda m: errors.append(f"console.error: {m.text}") if m.type == "error" else None)
    harness = proj / f".harness-{sid}.html"
    harness.write_text(src)
    try:
        page.goto(harness.as_uri(), wait_until="networkidle")
        for wait in (2000, 5000):  # GSAP comes from a CDN: one dropped connection must not fail a long build
            if page.evaluate("typeof gsap !== 'undefined'"):
                break
            page.wait_for_timeout(wait)
            errors.clear()
            page.reload(wait_until="networkidle")
    finally:
        harness.unlink(missing_ok=True)
    return page, errors


# Evaluates every D.expect entry of one loaded scene: seek, Desk.readProps, Desk.checkProps. Seeks run in the
# order the checks were declared; the timeline is rendered forced so a check at t = 0 sees the t = 0 sets.
CHECKS_JS = """(sid) => {
  const checks = (window.__hfChecks || {})[sid] || [];
  if (!checks.length) return {n: 0, failures: []};
  if (typeof Desk.readProps !== "function" || typeof Desk.checkProps !== "function")
    return {n: checks.length, error: "the kit has no Desk.readProps / Desk.checkProps (update the engine's kit/)"};
  const tl = window.__timelines[sid], root = document.getElementById(sid), out = [];
  for (const c of checks) {
    const el = typeof c.sel === "string" ? root.querySelector(c.sel) : c.sel;
    const label = c.label || String(c.sel);
    if (!el) { out.push({label, t: c.t, prop: "(element)", want: String(c.sel), got: "not found in the scene"}); continue; }
    tl.pause(c.t); tl.render(c.t, false, true);
    for (const f of Desk.checkProps(Desk.readProps(el, root), c.props, c.tol)) out.push({label, t: c.t, ...f});
  }
  return {n: checks.length, failures: out};
}"""


def check_failures(sid: str, res: dict) -> list[str]:
    """Build-error lines for the result of CHECKS_JS (pure)."""
    if res.get("error"):
        return [f"{sid}: {res['n']} expect checks but {res['error']}"]
    fmt = lambda v: f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else json.dumps(v)
    return [f'{sid}: expect "{f["label"]}" at {fmt(f["t"])}s: {f["prop"]} want {fmt(f["want"])} got {fmt(f["got"])}'
            for f in res["failures"]]


# a family the scene's text asks for first, declared with @font-face, must have loaded; otherwise the browser
# silently renders a fallback (a title in Georgia would still pass every other check). Generic and system
# families (no @font-face) are not judged.
FONTS_JS = """async (sid) => {
  const root = document.getElementById(sid);
  await document.fonts.ready;
  const declared = new Map();
  for (const f of document.fonts) {
    const fam = f.family.replace(/["']/g, "");
    if (!declared.has(fam)) declared.set(fam, []);
    declared.get(fam).push(f.status);
  }
  const used = new Set();
  for (const e of root.querySelectorAll("*")) {
    if (![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    used.add(getComputedStyle(e).fontFamily.split(",")[0].trim().replace(/["']/g, ""));
  }
  return [...used].sort().filter((f) => declared.has(f) && !declared.get(f).includes("loaded"));
}"""


def font_failures(sid: str, families: list[str]) -> list[str]:
    """Readable failures for families that never loaded (pure)."""
    return [f"{sid}: font '{f}' is declared but never loaded: the text renders in a fallback (check the woff2 path, "
            "fonts.json and fonts.py check)" for f in families]


# the kit's ready gate (Desk.ready) — fonts, every <img> decoded, and each libs.json library's global present —
# must pass before a scene counts as built; a frame is never made with a missing resource.
READY_JS = """async ([sid, libs]) => {
  const root = document.getElementById(sid);
  if (!window.Desk || !window.Desk.ready) return ["kit has no Desk.ready (kit older than v6)"];
  return (await window.Desk.ready(root, { libs, strict: false })).failures;
}"""


def ready_failures(sid: str, lines: list[str]) -> list[str]:
    """The ready gate's lines as build failures, prefixed with the scene; its font lines are left to FONTS_JS, which
    reports the same rule, so a missing font is reported once (pure)."""
    return [f"{sid}: {x}" for x in lines if not x.startswith("font '")]


def run_scenes(proj: Path, sids: list[str], shots: list[float] | None = None) -> dict:
    """Load every scene headless (template unwrapped) with GSAP + the kit, so a script error or a failed D.expect
    check fails the assembly here, and collect the SFX cues the kit helpers recorded. Needs Python Playwright + Chrome."""
    from playwright.sync_api import sync_playwright
    import libs as L
    lib_names = [e["name"] for e in L.project_libs(proj)]
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        for sid in sids:
            page, errors = open_scene(b, proj, sid)
            res = page.evaluate(f"""() => ({{ cues: (window.__hfCues || {{}})["{sid}"] || [],
                                          len: window.__timelines["{sid}"] ? window.__timelines["{sid}"].duration() : -1 }})""")
            if errors or res["len"] < 0:
                raise SystemExit("\n".join(f"{sid}: {e}" for e in errors or ["timeline not registered"])
                                 + f"\n{sid}: script failed: fix the errors above (xv shots <video> {sid} 0 reruns it alone)")
            failed = check_failures(sid, page.evaluate(CHECKS_JS, sid))
            if failed:
                raise SystemExit("\n".join(failed) + f"\n{sid}: {len(failed)} expect check(s) failed: fix the scene "
                                 "script or the D.expect values (xv shots shows the frame)")
            failed = font_failures(sid, page.evaluate(FONTS_JS, sid))
            failed += ready_failures(sid, page.evaluate(READY_JS, [sid, lib_names]))
            if failed:
                raise SystemExit("\n".join(dict.fromkeys(failed)))
            out[sid] = res
            if shots:
                page.wait_for_timeout(400)  # fonts are local; give them a beat to settle
                d = proj / "snapshots" / sid
                d.mkdir(parents=True, exist_ok=True)
                files = []
                for t in shots:
                    page.evaluate(f'void window.__timelines["{sid}"].seek({t}, false)')
                    page.wait_for_timeout(60)
                    f = d / f"at-{t:05.2f}.png"
                    page.screenshot(path=str(f))
                    files.append(f)
                sheet(files, d / "sheet.png")
                print(f"shots: {d}/sheet.png")
            page.close()
        b.close()
    return out


def sheet(files: list[Path], out: Path) -> None:
    """A contact sheet of the shots (3 across, 640 px each), via ffmpeg. One shot is simply copied."""
    if len(files) == 1:
        shutil.copy2(files[0], out)
        return
    cols = min(3, len(files))
    rows = -(-len(files) // cols)
    args = []
    for f in files:
        args += ["-i", str(f)]
    labels = "".join(f"[{i}:v]scale=640:-1,drawtext=text='{f.stem[3:]}s':x=10:y=10:fontsize=28:fontcolor=white:"
                     f"box=1:boxcolor=black@0.6[v{i}];" for i, f in enumerate(files))
    pad = "".join(f"color=c=black:s=640x360:d=1[p{j}];" for j in range(cols * rows - len(files)))
    ins = "".join(f"[v{i}]" for i in range(len(files))) + "".join(f"[p{j}]" for j in range(cols * rows - len(files)))
    layout = "|".join(f"{(k % cols) * 640}_{(k // cols) * 360}" for k in range(cols * rows))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args, "-filter_complex",
                    f"{labels}{pad}{ins}xstack=inputs={cols * rows}:layout={layout}", "-frames:v", "1", str(out)], check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--design", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--shots", default="")
    a = ap.parse_args()
    proj, design = Path(a.project).resolve(), Path(a.design).resolve()
    tl = json.loads((proj / "timeline.json").read_text())

    if a.only:
        sc = next(s for s in tl["scenes"] if s["id"] == a.only)
        if not (proj / "kit").exists():
            shutil.copytree(KIT, proj / "kit")
        write_notices(proj)
        assets: set = set()
        frag = parse_fragment((proj / "scenes" / f"{a.only}.html").read_text())
        (proj / "compositions").mkdir(exist_ok=True)
        (proj / "compositions" / f"{a.only}.html").write_text(compose_scene(a.only, frag, sc, design, proj, assets))
        (proj / "assets").mkdir(exist_ok=True)
        for a_ in sorted(assets):
            if not (proj / "assets" / a_).exists():
                shutil.copy2(design / "assets" / a_, proj / "assets" / a_)
        shots = [float(x) for x in a.shots.split(",") if x.strip()]
        r = run_scenes(proj, [a.only], shots)[a.only]
        print(f"{a.only}: ok · timeline {r['len']:.2f}s of {sc['duration'] + 2 * frag['overlay']:.2f}s · {len(r['cues'])} sfx cues")
        return

    if (proj / "kit").exists():
        shutil.rmtree(proj / "kit")
    shutil.copytree(KIT, proj / "kit")
    write_notices(proj)
    (proj / "compositions").mkdir(exist_ok=True)
    (proj / "assets").mkdir(exist_ok=True)

    assets, cues, slots, audio, built = set(), [], [], [], []
    sfx_len = {w.stem: round(wave.open(str(w)).getnframes() / wave.open(str(w)).getframerate(), 3)
               for w in (proj / "kit" / "sfx").glob("*.wav")}
    # each sound starts early by its own measured peak time, so its loudest moment lands on the cue (the kit
    # whoosh peaks 242 ms in and used to land a quarter-second late). cues.json keeps the intended time `t`.
    import sfxscreen
    sfx_peak = {w.stem: round(sfxscreen.hit_times(sfxscreen.samples(w, 48000), 48000)["peak_ms"] / 1000, 3)
                for w in sorted((proj / "kit" / "sfx").glob("*.wav"))}
    lanes: list[float] = []  # SFX tracks 6, 7, …: when each lane is free again

    def lane(start: float, end: float) -> int:
        for i, free in enumerate(lanes):
            if free <= start:
                lanes[i] = end
                return 6 + i
        lanes.append(end)
        return 6 + len(lanes) - 1

    frags = {}
    for sc in tl["scenes"]:
        sid = sc["id"]
        frag_path = proj / "scenes" / f"{sid}.html"
        if not frag_path.exists():
            print(f"skip {sid}: no scenes/{sid}.html yet")
            continue
        frags[sid] = frag = parse_fragment(frag_path.read_text())
        (proj / "compositions" / f"{sid}.html").write_text(compose_scene(sid, frag, sc, design, proj, assets))
        built.append(sid)
    for a_ in sorted(assets):
        shutil.copy2(design / "assets" / a_, proj / "assets" / a_)
    ran = run_scenes(proj, built)

    for sc in tl["scenes"]:
        sid = sc["id"]
        if sid not in ran:
            continue
        ov = frags[sid]["overlay"]
        slots.append(f'<div id="{sid}-slot" data-composition-id="{sid}" data-composition-src="compositions/{sid}.html" '
                     f'data-start="{round(sc["start"] - ov, 3)}" data-duration="{round(sc["duration"] + 2 * ov, 3)}" '
                     f'data-track-index="{2 if ov else 1}" data-width="1920" data-height="1080"></div>')
        scene_cues = [(n, t, 0.55) for n, t in frags[sid]["sfx"]] + [tuple(c) for c in ran[sid]["cues"]]
        for j, (name, t, vol) in enumerate(scene_cues):
            if t >= sc["duration"] + 2 * ov:
                continue
            g = round(sc["start"] - ov + t, 3)
            st = round(max(0.0, g - sfx_peak.get(name, 0.0)), 3)
            cues.append({"scene": sid, "sfx": name, "t": g, "start": st, "volume": vol})
            audio.append(f'<audio id="sfx-{sid}-{j}" src="kit/sfx/{name}.wav" data-start="{st}" '
                         f'data-duration="{sfx_len[name]}" data-track-index="{lane(st, st + sfx_len[name])}" '
                         f'data-volume="{vol}"></audio>')
        if sc.get("vo"):
            audio.append(f'<audio id="vo-{sid}" src="{sc["vo"]}" data-start="{sc["vo_start"]}" '
                         f'data-duration="{sc["vo_duration"]}" data-track-index="5" data-volume="1"></audio>')
        over = " (timeline longer than the scene!)" if ran[sid]["len"] > sc["duration"] + 2 * ov + 0.05 else ""
        print(f"{sid:18} {', '.join(frags[sid]['screens']) or '—':24} tl {ran[sid]['len']:5.2f}/{sc['duration']:5.2f}s"
              f"  sfx {len(scene_cues)}{over}")

    (proj / "cues.json").write_text(json.dumps(cues, indent=1))
    total = tl["total"]
    (proj / "index.html").write_text(f"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1920, height=1080" />
<script src="{GSAP}"></script>
{lib_tags(proj)}
{stage_tag(proj)}
<link rel="stylesheet" href="kit/desk.css" />
<script src="kit/desk.js"></script>
<style>
{fontface("kit/", proj)}
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
html, body {{ margin: 0; width: 1920px; height: 1080px; overflow: hidden; background: #F2F5F8; }}
#root {{ position: relative; width: 100%; height: 100%; overflow: hidden; background: #F2F5F8; }}
</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total}" data-width="1920" data-height="1080">
{chr(10).join(slots)}
{chr(10).join(audio)}
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
window.__timelines["main"] = tl;
</script>
</body>
</html>
""")
    print(f"index.html: {len(slots)} scenes, {len(audio)} audio clips, {total:.2f}s; assets {len(assets)}")


if __name__ == "__main__":
    main()
