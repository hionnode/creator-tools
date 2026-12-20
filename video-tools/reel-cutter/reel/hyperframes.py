"""The overlay pass of an `ffmpeg+overlay` EDL.

ffmpeg has already rendered the reel: cuts, framing, captions (libass), all in one encode per range. This module
draws only what ffmpeg cannot, and lays it on:

1. `title_composition` writes a HyperFrames project whose one clip is the title card, sprung in with the same
   closed-form spring as the crop motion (`framing.ramp_response`'s step-response sibling, here in JS), on a
   transparent page. `npx hyperframes render --format mov` captures only those 2.6 s as ProRes 4444 with alpha.
2. `composite` overlays that on the joined reel, mixes the EDL's SFX (`reel/sfx.py`, delayed and gained per clip)
   under the speech, and re-encodes once; `render.normalise` then brings it back to −14 LUFS.

Captions, crop and loudness therefore stay exactly what the plain path renders; the parity gaps (caption
size mapping, loudnorm on HyperFrames output, stacked/wide layouts) do not arise. Node ≥ 22 and a pinned HyperFrames
are needed (`doctor` checks both); without them an overlay EDL falls back to the plain render with a warning.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

from . import sfx as SFX
from .workspace import run, which

HF_VERSION = "0.8.82"
TITLE_SPRING = (12.0, 0.8)       # ω, ζ: type is heavy — a small, visible settle, no bounce
GSAP = "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"


def available() -> tuple[bool, str]:
    node = which("node")
    if not node:
        return False, "node not found"
    v = run([node, "--version"], check=False).stdout.strip()
    m = re.match(r"v(\d+)", v)
    if not m or int(m.group(1)) < 22:
        return False, f"node {v or '?'} (need ≥ 22)"
    if not which("npx"):
        return False, "npx not found"
    return True, f"node {v} · hyperframes {HF_VERSION} (npx)"


def title_composition(dest: Path, text: str, size: tuple[int, int], style: dict, dur: float) -> Path:
    """A standalone composition: transparent page, the title box springing down into place at the top."""
    W, H = size
    dest.mkdir(parents=True, exist_ok=True)
    w, z = TITLE_SPRING
    font_px = round(H * 0.036 * 0.66 * 1.35)     # ASS title size → CSS px (measured: × 0.66), a touch larger than the fade card
    top = round(H * style.get("top_frac", 0.11))
    side = round(W * 0.07)
    # System fonts need an @font-face local() declaration, or HyperFrames' lint cannot vouch for them.
    families = [f.strip().strip("'\"") for f in style["font"].split(",")]
    faces = "\n".join(f"@font-face {{ font-family: '{f}'; src: local('{f}'); }}" for f in families
                      if f and f not in ("sans-serif", "serif", "system-ui", "monospace"))
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width={W}, height={H}">
<title>title overlay</title>
<script src="{GSAP}"></script>
<style>
{faces}
html, body {{ margin: 0; background: transparent; }}
#root {{ position: relative; width: 100%; height: 100%; overflow: hidden; background: transparent; }}
#card {{ position: absolute; top: {top}px; left: {side}px; right: {side}px; display: flex; justify-content: center; }}
#box {{ display: block; max-width: 100%; padding: {round(font_px * 0.28)}px {round(font_px * 0.5)}px; border-radius: {round(font_px * 0.18)}px;
        background: {style['bg']}; color: {style['color']}; font-family: {style['font']}; font-weight: 800;
        font-size: {font_px}px; line-height: 1.18; text-align: center; opacity: 0; }}
</style>
</head>
<body>
<div id="root" data-composition-id="title" data-start="0" data-width="{W}" data-height="{H}" data-duration="{dur:.2f}">
  <section id="card" class="clip" data-start="0" data-duration="{dur:.2f}"><div id="box">{html.escape(text)}</div></section>
</div>
<script>
  // Step response of a damped spring (ω={w}, ζ={z}) — a pure function of time, so every seek draws the same frame.
  const W = {w}, Z = {z}, WD = W * Math.sqrt(1 - Z * Z), T = 1.1;
  const step = (t) => 1 - Math.exp(-Z * W * t) * (Math.cos(WD * t) + (Z / Math.sqrt(1 - Z * Z)) * Math.sin(WD * t));
  const spring = (p) => step(p * T);
  const tl = gsap.timeline({{ paused: true }});
  tl.set("#box", {{ y: -{round(font_px * 1.4)}, scale: 0.9, opacity: 0 }}, 0);
  tl.to("#box", {{ y: 0, scale: 1, duration: T, ease: spring }}, 0);
  tl.to("#box", {{ opacity: 1, duration: 0.14, ease: "none" }}, 0);
  tl.to("#box", {{ opacity: 0, duration: 0.35, ease: "none" }}, {max(dur - 0.35, 0):.2f});
  window.__timelines["title"] = tl;
</script>
</body>
</html>
"""
    (dest / "index.html").write_text(doc)
    return dest


def _faces(font: str) -> tuple[str, str]:
    families = [f.strip().strip("'\"") for f in font.split(",")]
    faces = "\n".join(f"@font-face {{ font-family: '{f}'; src: local('{f}'); }}" for f in families
                      if f and f not in ("sans-serif", "serif", "system-ui", "monospace"))
    stack = ", ".join(f"'{f}'" if " " in f else f for f in families)
    return faces, stack


def _spring_js(w: float, z: float) -> str:
    return (f"const W = {w}, Z = {z}, WD = W * Math.sqrt(1 - Z * Z);\n"
            "  const step = (t) => 1 - Math.exp(-Z * W * t) * (Math.cos(WD * t) + (Z / Math.sqrt(1 - Z * Z)) * Math.sin(WD * t));")


def graphic_composition(dest: Path, kind: str, vals: dict, size: tuple[int, int], dur: float) -> Path:
    """A standalone transparent composition for one visual: a kinetic phrase (words sprung in one after another,
    an underline drawn under the phrase) or a bio card (a plate that slides in from its corner)."""
    from .framing import SPRINGS
    W, H = size
    dest.mkdir(parents=True, exist_ok=True)
    w, z = SPRINGS.get(vals.get("spring", "snappy"), SPRINGS["snappy"]) if kind == "kinetic" else (12.0, 0.8)
    faces, stack = _faces(f"{vals.get('face', 'Helvetica')}, Noto Sans Devanagari, sans-serif")
    T = 0.9
    if kind == "kinetic":
        words = [x for x in (vals.get("text") or "").split() if x]
        px = round(H * 0.048)
        spans = "".join(f'<span class="w" id="w{i}" style="color: {vals["highlight"] if i == len(words) - 1 else vals["color"]};">{html.escape(x)}</span>'
                        for i, x in enumerate(words))
        body = (f'<section id="card" class="clip" data-start="0" data-duration="{dur:.2f}">'
                f'<div id="phrase">{spans}</div><div id="bar"></div></section>')
        css = (f"#card {{ position: absolute; left: {round(W * 0.07)}px; right: {round(W * 0.07)}px; top: {round(H * float(vals['y']))}px;"
               f" display: flex; flex-direction: column; align-items: center; gap: {round(px * 0.18)}px; }}\n"
               f"#phrase {{ display: flex; flex-wrap: wrap; justify-content: center; gap: 0 {round(px * 0.3)}px; }}\n"
               f".w {{ display: block; font-family: {stack}; font-weight: 800; font-size: {px}px; line-height: 1.25;"
               f" text-shadow: 0 {round(px * 0.06)}px 0 #000, 0 0 {round(px * 0.18)}px rgba(0,0,0,.75); opacity: 0; }}\n"
               f"#bar {{ display: {'block' if vals.get('underline', True) else 'none'}; width: 70%; height: {max(4, round(px * 0.08))}px;"
               f" background: {vals['highlight']}; border-radius: 3px; transform-origin: 0 50%; }}")
        stag = float(vals.get("stagger", 0.18))
        shake = float(vals.get("shake", 0))
        js = [f"tl.set('#w{i}', {{ y: {round(px * 0.6)}, opacity: 0 }}, 0);\n"
              f"  tl.to('#w{i}', {{ y: 0, duration: T, ease: spring }}, {i * stag:.2f});\n"
              f"  tl.to('#w{i}', {{ opacity: 1, duration: 0.1, ease: 'none' }}, {i * stag:.2f});" for i in range(len(words))]
        js.append(f"tl.set('#bar', {{ scaleX: 0 }}, 0);\n  tl.to('#bar', {{ scaleX: 1, duration: 0.5, ease: spring }}, {len(words) * stag:.2f});")
        if shake > 0:
            amp = round(px * 0.08 * shake, 2)
            js.append(f"for (let k = 0; k < {int(dur * 12)}; k++) tl.set('#phrase', {{ x: {amp} * Math.sin(k * 2.1), y: {amp} * Math.sin(k * 3.3 + 1) }}, k / 12);")
        js.append(f"tl.to('#card', {{ opacity: 0, duration: 0.25, ease: 'none' }}, {max(dur - 0.25, 0):.2f});")
    else:
        px = round(H * 0.030)
        left = vals.get("corner", "lower-left") != "lower-right"
        top = round(H * (0.14 if vals.get("corner") == "upper-left" else 0.47))
        body = (f'<section id="card" class="clip" data-start="0" data-duration="{dur:.2f}"><div id="plate">'
                f'<span id="name">{html.escape(vals.get("name", ""))}</span><span id="role">{html.escape(vals.get("role", ""))}</span>'
                f'</div></section>')
        side = f"{'left' if left else 'right'}: {round(W * 0.06)}px;"
        css = (f"#card {{ position: absolute; top: {top}px; {side} }}\n"
               f"#plate {{ display: flex; flex-direction: column; gap: {round(px * 0.2)}px; padding: {round(px * 0.5)}px {round(px * 0.8)}px;"
               f" background: {vals['plate']}; border-{'left' if left else 'right'}: {round(px * 0.22)}px solid {vals['accent']}; opacity: 0; }}\n"
               f"#name {{ font-family: {stack}; font-weight: 800; font-size: {px}px; color: {vals['color']}; }}\n"
               f"#role {{ font-family: {stack}; font-size: {round(px * 0.62)}px; color: {vals['color']}; opacity: 0.8; }}")
        dx = -round(W * 0.2) if left else round(W * 0.2)
        js = [f"tl.set('#plate', {{ x: {dx}, opacity: 0 }}, 0);\n  tl.to('#plate', {{ x: 0, duration: T, ease: spring }}, 0);\n"
              f"  tl.to('#plate', {{ opacity: 1, duration: 0.12, ease: 'none' }}, 0);\n"
              f"  tl.to('#plate', {{ opacity: 0, duration: 0.3, ease: 'none' }}, {max(dur - 0.3, 0):.2f});"]
    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width={W}, height={H}">
<title>{kind} overlay</title>
<script src="{GSAP}"></script>
<style>
{faces}
html, body {{ margin: 0; background: transparent; }}
#root {{ position: relative; width: 100%; height: 100%; overflow: hidden; background: transparent; }}
{css}
</style>
</head>
<body>
<div id="root" data-composition-id="g" data-start="0" data-width="{W}" data-height="{H}" data-duration="{dur:.2f}">
  {body}
</div>
<script>
  {_spring_js(w, z)}
  const T = {T};
  const spring = (p) => step(p * T);
  const tl = gsap.timeline({{ paused: true }});
  {chr(10).join("  " + x for x in js)}
  window.__timelines["g"] = tl;
</script>
</body>
</html>
"""
    (dest / "index.html").write_text(doc)
    return dest


def render_overlay(project: Path, out: Path, timeout: float = 600) -> None:
    npx = which("npx")
    proc = run([npx, "--yes", f"hyperframes@{HF_VERSION}", "render", str(project), "-o", str(out), "--format", "mov",
                "--quiet"], check=False, timeout=timeout)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError("hyperframes render failed: " + (proc.stderr or proc.stdout)[-800:])


def composite(joined: Path, out: Path, overlays: list[tuple[Path, float]] | Path | None, fx: list[dict], cache: Path,
              codec: list[str], fps: int, motion: dict | None = None, size: tuple[int, int] = (1080, 1920)) -> None:
    """joined reel → (punch-in zoom + shake) → alpha overlays, each at its own start → SFX mixed under the speech,
    in one re-encode. `motion` = {"zoom": expr, "sx": expr, "sy": expr, "anchor_y": 0.38} in output seconds `t`."""
    if isinstance(overlays, Path):
        overlays = [(overlays, 0.0)]
    overlays = overlays or []
    W, H = size
    inputs = ["-i", str(joined)]
    graph: list[str] = []
    v, k = "0:v", 1
    if motion and motion.get("zoom", "1") != "1":
        z = motion["zoom"]
        graph.append(f"[0:v]scale=w='trunc({W}*({z})/2)*2':h='trunc({H}*({z})/2)*2':eval=frame:flags=bicubic,"
                     f"crop={W}:{H}:x='(iw-{W})/2+({motion.get('sx', '0')})':"
                     f"y='(ih-{H})*{motion.get('anchor_y', 0.38):.3f}+({motion.get('sy', '0')})',setsar=1[m]")
        v = "m"
    for i, (mov, at) in enumerate(overlays):
        inputs += ["-itsoffset", f"{at:.3f}", "-i", str(mov)]
        graph.append(f"[{v}][{k}:v]overlay=0:0:eof_action=pass:format=auto[o{i}]")
        v, k = f"o{i}", k + 1
    if v != "0:v":
        graph.append(f"[{v}]format=yuv420p[v]")
        v = "v"
    mix = ["[0:a]"]
    for i, cl in enumerate(fx):
        inputs += ["-i", str(SFX.ensure(cl["name"], cache))]
        ms = int(round(cl["at"] * 1000))
        graph.append(f"[{k}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={ms}|{ms},"
                     f"volume={cl.get('gain_db', -6)}dB[fx{i}]")
        mix.append(f"[fx{i}]")
        k += 1
    a = "0:a"
    if fx:
        graph.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0[a]")
        a = "a"
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs]
    if graph:
        cmd += ["-filter_complex", ";".join(graph)]
    reencode = v == "v"
    cmd += ["-map", "[v]" if reencode else "0:v", "-map", "[a]" if a == "a" else "0:a"]
    cmd += [*([*codec, "-pix_fmt", "yuv420p", "-r", str(fps)] if reencode else ["-c:v", "copy"]),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    proc = run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError("overlay composite failed: " + proc.stderr[-800:])


def write_project_note(project: Path, edl: dict) -> None:
    (project / "edl.json").write_text(json.dumps(edl, indent=1, ensure_ascii=False))


def cleanup(project: Path) -> None:
    shutil.rmtree(project, ignore_errors=True)
