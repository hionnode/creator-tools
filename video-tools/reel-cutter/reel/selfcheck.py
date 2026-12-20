"""Self-check: the agent looks at its own proposals before the owner does.

`pack` renders exact stills (the real crop + libass path, `render.render_frame`) of every proposed clip at fixed
probe times, tiles them into a contact sheet the way a phone shows them, measures what can be measured, and prints a
markdown pack. The agent looks at the sheet and writes an envelope; `save` validates it — five aspects scored 1–10,
evidence pinned to a probe time that was actually rendered, at most three typed fixes — and, with `apply`, folds the
fixes into `candidates.json` for the next `plan`. Nothing here encodes a reel or touches `approved.json`.

    review/selfcheck/probes.json          {clip: [{"t": source s, "ot": output s, "why": …, "still": path}]}
    review/selfcheck/<clip>/<ot>.jpg      one exact still per probe
    review/selfcheck/<clip>/sheet.jpg     the stills at 360 px wide, five to a row
    review/selfcheck.json                 the latest saved envelope, {"round", "saved_at", "clips": {…}}
    review/selfcheck_v<n>.json            every round kept
"""

from __future__ import annotations

import re
from pathlib import Path

from . import candidates as C
from . import framing as F
from . import render as R
from .brand import with_brand
from .workspace import Workspace, now_iso, run

ASPECTS = ("hook_frame", "caption_legibility", "framing", "safe_zones", "cut_points")
FIX_TYPES = {
    "trim_in": {"t": float},
    "trim_out": {"t": float},
    "caption": {},                      # any of CAPTION_KEYS
    "framing_override": {"t0": float, "t1": float},
    "title": {"text": str},
    "cover": {"t": float},
}
CAPTION_KEYS = {"size": ("s", "m", "l"), "position": ("bottom", "middle", "top"), "words_per_cue": (1, 2, 3, 4),
                "style": ("highlight", "plain", "box"), "uppercase": (True, False)}
MAX_FIXES = 3
PASS = 8
MAX_ROUNDS = 2
STILL_W = 360
SAFE = {"top": 0.14, "bottom": 0.20, "right": 0.15}   # the 9:16 platform-UI bands
SENTENCE_END = re.compile(r"[.?!।]$")


def root(ws: Workspace) -> Path:
    return ws.path / "review" / "selfcheck"


def source_time(c: dict, ot: float) -> float:
    """Output-timeline seconds → source seconds (inverse of `render.output_time`)."""
    acc = 0.0
    ranges = C.kept_ranges(c)
    for s, e in ranges:
        if ot <= acc + (e - s):
            return s + (ot - acc)
        acc += e - s
    return ranges[-1][1]


def probe_times(c: dict, segs: list[dict]) -> list[dict]:
    ranges = C.kept_ranges(c)
    total = sum(e - s for s, e in ranges)
    want: list[tuple[float, str]] = [(0.0, "hook frame"), (0.5, "hook"), (1.5, "hook"), (3.0, "first 3 s")]
    acc = 0.0
    for s, e in ranges[:-1]:
        acc += e - s
        want += [(acc - 0.2, "cut −0.2"), (acc + 0.2, "cut +0.2")]
    for sg in segs:
        if sg["t0"] > float(c["in"]) + 0.3:
            want.append((R.output_time(c, sg["t0"]) + 0.1, f"framing → {sg['layout']} {sg.get('target') or ''}".strip()))
    want += [(total / 2, "midpoint"), (max(total - 1.0, 0.0), "last 1 s")]
    out: list[dict] = []
    for ot, why in sorted(want):
        ot = round(min(max(ot, 0.0), max(total - 0.05, 0.0)), 2)
        if out and ot - out[-1]["ot"] < 0.15:
            continue
        out.append({"ot": ot, "t": round(source_time(c, ot), 3), "why": why})
    return out[:14]


def caption_band(c: dict) -> dict:
    """Where the caption and the title sit, as fractions of the output height (mirrors `render.build_ass`)."""
    cfg = R.caption_cfg(c)
    tall = (c.get("aspect") or "9x16") == "9x16"
    h = R.SIZE_FRAC[cfg["size"]] * (2.4 if cfg["words_per_cue"] > 2 else 1.3)   # one line + outline, ~two when long
    if cfg["position"] == "top":
        top = 0.20 if tall else 0.10
        band = (top, top + h)
    elif cfg["position"] == "middle":
        band = (0.5 - h / 2, 0.5 + h / 2)
    else:
        bottom = 1 - (0.28 if tall else 0.10)
        band = (bottom - h, bottom)
    title_top = 0.11 if tall else 0.06
    return {"caption": [round(band[0], 3), round(band[1], 3)], "title": [title_top, round(title_top + 0.036 * 1.6, 3)],
            "size_frac": R.SIZE_FRAC[cfg["size"]], "enabled": cfg["enabled"], "position": cfg["position"]}


def facts_for(c: dict, words: list[dict], segs: list[dict]) -> dict:
    band = caption_band(c)
    tall = (c.get("aspect") or "9x16") == "9x16"
    cap = band["caption"]
    overlap = tall and band["enabled"] and (cap[0] < SAFE["top"] or cap[1] > 1 - SAFE["bottom"])
    s, e = float(c["in"]), float(c["out"])
    audible = lambda w: min(w["end"], e) - max(w["start"], s) >= 0.12   # noqa: E731 — a 60 ms sliver is not heard
    inside = [w for w in words if w["end"] > s and w["start"] < e and audible(w)]
    slivers = [w["w"] for w in words if w["end"] > s + 0.01 and w["start"] < e - 0.01 and not audible(w)]
    ends = [w["end"] for w in words if SENTENCE_END.search(w.get("w", "").strip())]
    near_out = min((abs(e - x) for x in ends), default=None)
    near_in = min((abs(s - x) for x in ends if x <= s + 0.3), default=None)
    rules = F.rules_of(c)
    ends_sentence = lambda w: bool(SENTENCE_END.search(w.get("w", "").strip()))   # noqa: E731
    return {
        # a clip that opens on the last word of the previous sentence, or closes on the first word of the next one
        "opens_on_sentence_tail": len(inside) > 1 and ends_sentence(inside[0]),
        "closes_on_sentence_head": len(inside) > 1 and ends_sentence(inside[-2]) and not ends_sentence(inside[-1]),
        # words the captions still show (render.build_ass keeps any word overlapping by 10 ms) but nobody hears
        "caption_slivers": slivers,
        "duration_s": round(sum(b - a for a, b in C.kept_ranges(c)), 2),
        "kept_ranges": len(C.kept_ranges(c)),
        "first_words": " ".join(w["w"] for w in inside[:8]),
        "last_words": " ".join(w["w"] for w in inside[-8:]),
        "out_to_sentence_end_s": round(near_out, 2) if near_out is not None else None,
        "in_after_sentence_end_s": round(near_in, 2) if near_in is not None else None,
        "caption_band": cap,
        "caption_position": band["position"],
        "caption_size_frac": band["size_frac"],
        "caption_in_platform_ui": bool(overlap),
        "title_band": band["title"] if c.get("title") else None,
        "framing_segments": [{"t0": sg["t0"], "t1": sg["t1"], "layout": sg["layout"], "target": sg.get("target")} for sg in segs],
        "crop_motion": rules["motion"] if rules["motion"] == "linear" else f"spring · {rules['spring']}",
    }


def contact_sheet(stills: list[Path], dest: Path) -> None:
    cols, n = 5, len(stills)
    inputs = [a for p in stills for a in ("-i", str(p))]
    graph = "".join(f"[{i}]scale={STILL_W}:-2,setsar=1[s{i}];" for i in range(n))
    if n == 1:
        graph += "[s0]null[v]"
    else:
        pos = lambda k, unit: "+".join([unit] * k) or "0"   # noqa: E731 — xstack wants w0+w0…, not numbers
        layout = "|".join(f"{pos(i % cols, 'w0')}_{pos(i // cols, 'h0')}" for i in range(n))
        graph += "".join(f"[s{i}]" for i in range(n)) + f"xstack=inputs={n}:layout={layout}:fill=black[v]"
    proc = run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[v]", "-frames:v", "1",
                "-q:v", "4", str(dest)], check=False)
    if proc.returncode != 0:
        raise RuntimeError("contact sheet failed: " + proc.stderr[-400:])


def proposals(ws: Workspace, ids: list[str] | None = None) -> list[dict]:
    cands = C.load(ws).get("candidates", [])
    return [c for c in cands if c.get("status") not in ("dropped", "reject") and (not ids or c["id"] in ids)]


def pack(ws: Workspace, ids: list[str] | None = None, progress=None) -> str:
    say = progress or (lambda step, msg: None)
    words = C.load_words(ws)
    plan = F.load_plan(ws)
    base = root(ws)
    probes_all: dict[str, list[dict]] = {}
    parts = [f"# Self-check pack — {ws.path.name}", "",
             f"Look at each contact sheet (stills at {STILL_W} px wide, the size a phone shows them). Score each aspect "
             f"1–10: {', '.join(ASPECTS)}. Every piece of evidence cites a probe time (`ot`, output seconds) from the "
             f"table. At most {MAX_FIXES} fixes per clip, types: {', '.join(FIX_TYPES)}. A clip passes at {PASS}+ on "
             f"every aspect; stop after {MAX_ROUNDS} rounds. Save with `reel.py selfcheck save --workspace <id> "
             f"--file <f.json> --apply`.", ""]
    for c in proposals(ws, ids):
        c = with_brand(ws, c)
        entry = (plan.get("candidates") or {}).get(c["id"])
        if entry and entry.get("aspect") != (c.get("aspect") or "9x16"):
            entry = None
        segs = F.resolve_segments(c, entry, words, plan)
        probes = probe_times(c, segs)
        d = base / c["id"]
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.jpg"):
            old.unlink()
        say("selfcheck", f"{c['id']}: {len(probes)} exact stills")
        for p in probes:
            still = d / f"{p['ot']:06.2f}.jpg"
            R.render_frame(ws, c, p["t"], words, still)
            p["still"] = str(still.relative_to(ws.path))
        sheet = d / "sheet.jpg"
        contact_sheet([ws.path / p["still"] for p in probes], sheet)
        probes_all[c["id"]] = probes
        facts = facts_for(c, words, segs)
        parts += [f"## {c['id']} · {c.get('title') or ''}".rstrip(), "",
                  f"- sheet: `{sheet}`",
                  f"- in/out: {c['in']} → {c['out']} (source s) · {facts['duration_s']} s · {facts['kept_ranges']} kept range(s) · {c.get('aspect') or '9x16'}",
                  f"- first words: “{facts['first_words']}” · last words: “{facts['last_words']}”",
                  f"- out → nearest sentence end: {facts['out_to_sentence_end_s']} s · in after a sentence end: {facts['in_after_sentence_end_s']} s"
                  f" · opens on the previous sentence's tail: {facts['opens_on_sentence_tail']} · closes on the next sentence's head: {facts['closes_on_sentence_head']}",
                  f"- captions: {facts['caption_position']}, band {facts['caption_band']} of the height, size {facts['caption_size_frac']} · in the platform UI band: {facts['caption_in_platform_ui']}",
                  f"- title band: {facts['title_band']} · crop motion: {facts['crop_motion']} · caption slivers (shown, not heard): {facts['caption_slivers'] or 'none'}",
                  "", "| ot (output s) | t (source s) | why | still |", "|---|---|---|---|"]
        parts += [f"| {p['ot']} | {p['t']} | {p['why']} | `{p['still']}` |" for p in probes]
        parts.append("")
    ws.write_json(base / "probes.json", {"made_at": now_iso(), "clips": probes_all})
    parts += ["## Envelope", "", "```json",
              '{"clips": {"c01": {"scores": {"hook_frame": {"score": 7, "evidence": [{"ot": 0.0, "note": "…"}]}, …},',
              '                    "fixes": [{"type": "trim_in", "t": 312.8, "why": "…"}], "summary": "…"}}}',
              "```", "Fix fields: trim_in/trim_out {t: source s} · caption {size|position|words_per_cue|style|uppercase} · "
              "framing_override {t0, t1 (source s), layout?, target?} · title {text} · cover {t: source s}.", ""]
    return "\n".join(parts)


def validate(ws: Workspace, env: dict) -> list[str]:
    errs: list[str] = []
    probes = (ws.read_json(root(ws) / "probes.json", {}) or {}).get("clips") or {}
    cands = {c["id"]: c for c in C.load(ws).get("candidates", [])}
    clips = env.get("clips")
    if not isinstance(clips, dict) or not clips:
        return ["`clips` must be an object keyed by clip id"]
    for cid, body in clips.items():
        if cid not in probes:
            errs.append(f"{cid}: no stills were rendered for this clip — run `selfcheck pack` first")
            continue
        c = cands.get(cid)
        shown = [p["ot"] for p in probes[cid]]
        scores = (body or {}).get("scores") or {}
        for a in ASPECTS:
            s = scores.get(a)
            if not isinstance(s, dict):
                errs.append(f"{cid}.{a}: missing")
                continue
            if not isinstance(s.get("score"), int) or not 1 <= s["score"] <= 10:
                errs.append(f"{cid}.{a}: score must be an integer 1–10")
            ev = s.get("evidence") or []
            if not ev:
                errs.append(f"{cid}.{a}: needs at least one piece of evidence")
            for e in ev:
                try:
                    ot = float(e.get("ot"))
                except (TypeError, ValueError, AttributeError):
                    errs.append(f"{cid}.{a}: evidence needs `ot`")
                    continue
                if not any(abs(ot - x) <= 0.05 for x in shown):
                    errs.append(f"{cid}.{a}: ot {ot} is not a rendered still (have {shown})")
                if not str(e.get("note") or "").strip():
                    errs.append(f"{cid}.{a}: evidence at {ot} needs a note")
        for a in scores:
            if a not in ASPECTS:
                errs.append(f"{cid}: unknown aspect {a!r}")
        fixes = (body or {}).get("fixes") or []
        if len(fixes) > MAX_FIXES:
            errs.append(f"{cid}: {len(fixes)} fixes; at most {MAX_FIXES}")
        for f in fixes:
            errs += [f"{cid}: {m}" for m in fix_errors(f, c)]
    return errs


def fix_errors(f: dict, c: dict | None) -> list[str]:
    t = f.get("type")
    if t not in FIX_TYPES:
        return [f"unknown fix type {t!r}"]
    errs = []
    for k, typ in FIX_TYPES[t].items():
        v = f.get(k)
        if typ is float and not isinstance(v, (int, float)):
            errs.append(f"{t}: `{k}` must be a number")
        if typ is str and not (isinstance(v, str) and v.strip()):
            errs.append(f"{t}: `{k}` must be text")
    if errs or not c:
        return errs
    lo, hi = float(c["in"]) - 30, float(c["out"]) + 30
    for k in ("t", "t0", "t1"):
        if k in f and not lo <= float(f[k]) <= hi:
            errs.append(f"{t}: {k}={f[k]} is far outside the clip ({c['in']}–{c['out']})")
    if t == "trim_in" and float(f["t"]) >= float(c["out"]) - 1:
        errs.append("trim_in: would leave less than 1 s")
    if t == "trim_out" and float(f["t"]) <= float(c["in"]) + 1:
        errs.append("trim_out: would leave less than 1 s")
    if t == "framing_override" and float(f["t1"]) - float(f["t0"]) < 0.04:
        errs.append("framing_override: t1 must be after t0")
    if t == "framing_override" and f.get("layout") not in (None, *F.LAYOUTS):
        errs.append(f"framing_override: unknown layout {f.get('layout')!r}")
    if t == "caption":
        keys = [k for k in f if k not in ("type", "why")]
        if not keys:
            errs.append("caption: name at least one of " + ", ".join(CAPTION_KEYS))
        for k in keys:
            if k not in CAPTION_KEYS:
                errs.append(f"caption: unknown key {k!r}")
            elif f[k] not in CAPTION_KEYS[k]:
                errs.append(f"caption: {k} must be one of {CAPTION_KEYS[k]}")
    return errs


def apply_fixes(ws: Workspace, env: dict) -> list[str]:
    """Fold the typed fixes into candidates.json. `plan` snaps the new edges to words afterwards."""
    data = C.load(ws)
    done: list[str] = []
    for c in data.get("candidates", []):
        body = (env.get("clips") or {}).get(c["id"]) or {}
        for f in body.get("fixes") or []:
            t = f["type"]
            if t == "trim_in":
                c["in"] = round(float(f["t"]), 3)
            elif t == "trim_out":
                c["out"] = round(float(f["t"]), 3)
            elif t == "caption":
                c["captions"] = {**(c.get("captions") or {}), **{k: f[k] for k in f if k in CAPTION_KEYS}}
            elif t == "framing_override":
                ov = {"t0": float(f["t0"]), "t1": float(f["t1"])}
                ov.update({k: f[k] for k in ("layout", "target", "x", "order", "scale", "y", "bg") if f.get(k) is not None})
                c["framing_overrides"] = [*(c.get("framing_overrides") or []), ov]
            elif t == "title":
                c["title"] = f["text"].strip()
            elif t == "cover":
                c["cover"] = round(float(f["t"]), 3)
            done.append(f"{c['id']}: {t}")
    C.save(ws, data)
    return done


def save(ws: Workspace, env: dict, apply: bool = False) -> dict:
    errs = validate(ws, env)
    if errs:
        raise ValueError("\n".join(errs))
    prev = ws.read_json(ws.path / "review" / "selfcheck.json", {}) or {}
    rnd = int(prev.get("round") or 0) + 1
    clips = {}
    for cid, body in env["clips"].items():
        scores = {a: body["scores"][a] for a in ASPECTS}
        clips[cid] = {"scores": scores, "fixes": body.get("fixes") or [], "summary": body.get("summary") or "",
                      "passed": all(s["score"] >= PASS for s in scores.values())}
    out = {"round": rnd, "saved_at": now_iso(), "clips": clips, "previous": prev.get("clips"), "applied": apply}
    ws.write_json(ws.path / "review" / f"selfcheck_v{rnd}.json", out)
    ws.write_json(ws.path / "review" / "selfcheck.json", out)
    applied = apply_fixes(ws, env) if apply else []
    more = [cid for cid, b in clips.items() if not b["passed"]] if rnd < MAX_ROUNDS else []
    return {"event": "selfcheck_saved", "round": rnd, "applied": applied,
            "passed": [cid for cid, b in clips.items() if b["passed"]],
            "another_round": more, "next": "reel.py plan --workspace <id>, then selfcheck pack again for: " + ", ".join(more)
            if more else "reel.py plan --workspace <id>, then jobs done"}


def load(ws: Workspace) -> dict:
    return ws.read_json(ws.path / "review" / "selfcheck.json", {}) or {}
