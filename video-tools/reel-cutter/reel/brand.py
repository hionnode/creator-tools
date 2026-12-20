"""Brand kit: the channel's look — palette, fonts, caption preset, crop motion.

The file on disk is authoritative, beside the channel's videos, and mirrored into `channels.settings_json.brand`:

    data/channels/<UC>/brand/brand.json
      {"version": 1,
       "palette": {"text": "#FFFFFF", "highlight": "#FFD400", "accent": "#FF5A36", "bg": "#101014"},
       "fonts": {"caption": "Avenir Next", "title": "Futura"},
       "caption_preset": {"style": "highlight", "position": "bottom", "size": "m", "uppercase": false, "words_per_cue": 3},
       "motion": {"motion": "spring", "spring": "default"},
       "source": {"kind": "thumbnails" | "reference", "refs": [...]},
       "saved_at": "…"}
    data/channels/<UC>/brand/style_guide.md     what to take, what to skip, in the agent's words
    data/channels/<UC>/brand/refs/              the frames and swatch the kit was read from

`pack` gathers the evidence (the channel's newest thumbnails or a reference image/video → a contact sheet and a
palette swatch with its hex values); the agent writes the kit; `save` validates it in code — hex colours, fonts the
renderer can resolve, WCAG contrast of text on the card background ≥ 4.5 and of the highlight ≥ 3. A saved kit is the
default under every clip's own caption settings (`with_brand`), so the render, the exact frame, the self-check and the
page all see the same captions.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from . import framing as F
from . import render as R
from .workspace import Workspace, now_iso, run

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
ROLES = ("text", "highlight", "accent", "bg")
MIN_TEXT, MIN_HIGHLIGHT = 4.5, 3.0
CAPTION_KEYS = {"style": ("highlight", "plain", "box"), "position": ("bottom", "middle", "top"), "size": ("s", "m", "l"),
                "uppercase": (True, False), "words_per_cue": (1, 2, 3, 4)}
UI_FONTS = ("Instrument Sans", "Bricolage Grotesque", "JetBrains Mono")


def brand_dir(channel_dir: Path) -> Path:
    return channel_dir / "brand"


def load(channel_dir: Path) -> dict | None:
    p = brand_dir(channel_dir) / "brand.json"
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except json.JSONDecodeError:
        return None


def for_workspace(ws: Workspace) -> dict | None:
    """data/channels/<UC>/videos/<id>/reel → the channel's kit; legacy workspaces have none."""
    parts = ws.path.parts
    if "channels" in parts and "videos" in parts:
        i = parts.index("videos")
        return load(Path(*parts[:i]))
    return None


def caption_defaults(kit: dict | None) -> dict:
    """DEFAULT_CAPTIONS with the kit laid over them — what a clip without its own settings gets."""
    out = dict(R.DEFAULT_CAPTIONS)
    if kit:
        pal, fonts = kit.get("palette") or {}, kit.get("fonts") or {}
        out.update({k: v for k, v in (kit.get("caption_preset") or {}).items() if k in CAPTION_KEYS})
        if pal.get("text"):
            out["color"] = pal["text"].upper()
        if pal.get("highlight"):
            out["highlight"] = pal["highlight"].upper()
        if fonts.get("caption"):
            out["font"] = fonts["caption"]
    return out


def framing_defaults(kit: dict | None) -> dict:
    out = dict(F.RULES)
    m = (kit or {}).get("motion") or {}
    if m.get("motion") in ("linear", "spring"):
        out["motion"] = m["motion"]
    if m.get("spring") in F.SPRINGS:
        out["spring"] = m["spring"]
    return out


def with_brand(ws: Workspace, c: dict) -> dict:
    """The clip with the kit as the default under its own caption settings and framing rules."""
    kit = for_workspace(ws)
    if not kit:
        return c
    return {**c, "captions": {**caption_defaults(kit), **(c.get("captions") or {})},
            "framing_rules": {**{k: v for k, v in framing_defaults(kit).items() if k in ("motion", "spring")},
                              **(c.get("framing_rules") or {})}}


# -------- contrast ------------------------------------------------------------


def luminance(hex_color: str) -> float:
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# -------- pack / validate / save ----------------------------------------------


def swatch(image: Path, dest: Path, colours: int = 8) -> list[str]:
    """ffmpeg palettegen on an image → the palette's distinct colours as hex."""
    proc = run(["ffmpeg", "-y", "-v", "error", "-i", str(image), "-vf",
                f"palettegen=max_colors={colours}:reserve_transparent=0:stats_mode=full", str(dest)], check=False)
    if proc.returncode != 0:
        return []
    data = subprocess.run(["ffmpeg", "-v", "error", "-i", str(dest), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                          capture_output=True).stdout   # bytes: run() decodes text
    seen: list[str] = []
    for i in range(0, len(data) - 2, 3):
        h = "#%02X%02X%02X" % (data[i], data[i + 1], data[i + 2])
        if h not in seen:
            seen.append(h)
    return seen[:colours]


def gather(channel_dir: Path, src: str) -> tuple[list[Path], str]:
    if src == "thumbnails":
        thumbs = sorted((channel_dir / "videos").glob("*/thumb.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
        return thumbs[:12], "thumbnails"
    p = Path(src).expanduser()
    if p.is_dir():
        return sorted(x for x in p.iterdir() if x.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))[:12], "reference"
    if p.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv"):
        out = brand_dir(channel_dir) / "refs" / "frames"
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("*.jpg"):
            old.unlink()
        run(["ffmpeg", "-y", "-v", "error", "-i", str(p), "-vf", "fps=1/2,scale=640:-2", "-frames:v", "12",
             str(out / "f%02d.jpg")], check=False)
        return sorted(out.glob("*.jpg")), "reference"
    return [p], "reference"


def pack(channel_dir: Path, src: str = "thumbnails") -> str:
    refs, kind = gather(channel_dir, src)
    if not refs:
        raise ValueError(f"nothing to read the look from ({src})")
    d = brand_dir(channel_dir) / "refs"
    d.mkdir(parents=True, exist_ok=True)
    sheet = d / "sheet.jpg"
    n = len(refs)
    cols = min(4, n)
    graph = "".join(f"[{i}]scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:(ow-iw)/2:(oh-ih)/2,setsar=1[s{i}];" for i in range(n))
    if n == 1:
        graph += "[s0]null[v]"
    else:
        pos = lambda k, unit: "+".join([unit] * k) or "0"   # noqa: E731
        graph += "".join(f"[s{i}]" for i in range(n)) + "xstack=inputs=%d:layout=%s:fill=black[v]" % (
            n, "|".join(f"{pos(i % cols, 'w0')}_{pos(i // cols, 'h0')}" for i in range(n)))
    proc = run(["ffmpeg", "-y", "-v", "error", *[a for p in refs for a in ("-i", str(p))], "-filter_complex", graph,
                "-map", "[v]", "-frames:v", "1", "-q:v", "4", str(sheet)], check=False)
    if proc.returncode != 0:
        raise RuntimeError("reference sheet failed: " + proc.stderr[-400:])
    colours = swatch(sheet, d / "palette.png")
    current = load(channel_dir)
    lines = [f"# Brand kit pack — {channel_dir.name}", "",
             f"Read the look from `{sheet}` ({n} {kind}). **Take** palette, type and caption treatment; **skip** faces, "
             "subjects and other people's logos.", "",
             f"- palette swatch (ffmpeg palettegen, 8 colours): {' '.join(colours) or '(none)'}",
             f"- fonts the renderer resolves: {', '.join(R.FONT_CHOICES)}",
             f"- contrast rules checked on save: text on bg ≥ {MIN_TEXT}:1, highlight on bg ≥ {MIN_HIGHLIGHT}:1",
             f"- current kit: {'yes, saved ' + current.get('saved_at', '?') if current else 'none'}", "",
             "Write two files, then `reel.py brand save --file brand.json --guide style_guide.md`:", "",
             "```json",
             json.dumps({"palette": {r: "#RRGGBB" for r in ROLES}, "fonts": {"caption": R.FONT_CHOICES[0], "title": R.FONT_CHOICES[0]},
                         "caption_preset": {"style": "highlight", "position": "bottom", "size": "m", "uppercase": False, "words_per_cue": 3},
                         "motion": {"motion": "spring", "spring": "default"},
                         "source": {"kind": kind, "refs": [str(p) for p in refs]}}, indent=1, ensure_ascii=False),
             "```", "",
             "`style_guide.md`: 10–25 lines — the palette with a role for each colour, the type, how captions and "
             "titles sit, the motion, and a *skip* list (what in the references is not the brand)."]
    return "\n".join(lines)


def validate(kit: dict) -> list[str]:
    errs: list[str] = []
    pal = kit.get("palette") or {}
    for r in ROLES:
        if not HEX.match(str(pal.get(r) or "")):
            errs.append(f"palette.{r}: must be #RRGGBB")
    if not errs:
        t, h = contrast(pal["text"], pal["bg"]), contrast(pal["highlight"], pal["bg"])
        if t < MIN_TEXT:
            errs.append(f"contrast: text on bg is {t:.1f}:1, needs ≥ {MIN_TEXT}:1")
        if h < MIN_HIGHLIGHT:
            errs.append(f"contrast: highlight on bg is {h:.1f}:1, needs ≥ {MIN_HIGHLIGHT}:1")
    for k in ("caption", "title"):
        f = (kit.get("fonts") or {}).get(k)
        if f not in R.FONT_CHOICES:
            errs.append(f"fonts.{k}: {f!r} is not one the renderer resolves ({', '.join(R.FONT_CHOICES)})")
    for k, v in (kit.get("caption_preset") or {}).items():
        if k not in CAPTION_KEYS:
            errs.append(f"caption_preset: unknown key {k!r}")
        elif v not in CAPTION_KEYS[k]:
            errs.append(f"caption_preset.{k}: must be one of {CAPTION_KEYS[k]}")
    m = kit.get("motion") or {}
    if m and (m.get("motion") not in ("linear", "spring") or m.get("spring", "default") not in F.SPRINGS):
        errs.append(f"motion: {{motion: linear|spring, spring: {'|'.join(F.SPRINGS)}}}")
    return errs


def save(channel_dir: Path, kit: dict, guide: str | None = None) -> dict:
    errs = validate(kit)
    if errs:
        raise ValueError("\n".join(errs))
    out = {"version": 1, **{k: kit[k] for k in ("palette", "fonts", "caption_preset", "motion", "source") if k in kit},
           "saved_at": now_iso()}
    out["palette"] = {r: out["palette"][r].upper() for r in ROLES}
    d = brand_dir(channel_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / "brand.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    if guide is not None:
        (d / "style_guide.md").write_text(guide)
    return out
