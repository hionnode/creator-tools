"""Visuals on a reel: kinetic phrases, bio cards, punch-ins (the editor's Overlays and Motion lanes).

A clip carries `visuals`, each pinned to the words it covers, in source seconds:

    {"id": "V-01", "kind": "kinetic" | "bio" | "punch", "t0": 731.21, "t1": 732.07,
     "set": {"text": "nobody owned it", "highlight": "#FF5A36"}}          # only what is set *here*

Every other value is inherited, in this order (later wins), and the page shows which layer a value came from:

    house     HOUSE[kind] — the desk's defaults for the template
    brand     the channel's brand kit (colours, fonts, spring preset) where the kind maps them
    all       candidates.json `house_overrides[kind]` — "apply to all like this" for this run
    here      the visual's own `set`

`resolve` returns (values, sources). ui/app.js mirrors it for the inspector and the live preview; the renderer and
the EDL use this one. The agent writes visuals into candidates.json from the owner's notes; `clean` validates them
(known kind, inside a kept range, a kinetic phrase quotes the words it sits on, at most MAX per clip).
"""

from __future__ import annotations

import re

from . import framing as F

MAX = 12
KINDS = ("kinetic", "bio", "punch")
LABEL = {"kinetic": "Kinetic phrase", "bio": "Bio card", "punch": "Punch-in"}
HOUSE: dict[str, dict] = {
    "kinetic": {"text": "", "y": 0.55, "color": "#FFFFFF", "highlight": "#FFE500", "face": "Helvetica",
                "underline": True, "stagger": 0.18, "spring": "snappy", "shake": 0.0},
    "bio": {"name": "", "role": "", "corner": "lower-left", "plate": "#0B0B0D", "accent": "#FFD24A",
            "color": "#FFFFFF", "face": "Helvetica"},
    "punch": {"zoom": 1.12, "in": 0.35, "out": 0.4, "spring": "default", "shake": 0.0, "shake_speed": 0.5,
              "anchor_y": 0.38},
}
# brand-kit key paths each kind takes, per field
BRAND_MAP: dict[str, dict[str, tuple[str, str]]] = {
    "kinetic": {"color": ("palette", "text"), "highlight": ("palette", "highlight"), "face": ("fonts", "caption"),
                "spring": ("motion", "spring")},
    "bio": {"plate": ("palette", "bg"), "accent": ("palette", "accent"), "color": ("palette", "text"),
            "face": ("fonts", "title")},
    "punch": {"spring": ("motion", "spring")},
}
FIELDS: dict[str, dict[str, tuple]] = {        # type, and bounds or choices, for `clean`
    "kinetic": {"text": (str,), "y": (float, 0.15, 0.85), "color": ("hex",), "highlight": ("hex",), "face": (str,),
                "underline": (bool,), "stagger": (float, 0.0, 0.6), "spring": ("enum", tuple(F.SPRINGS)),
                "shake": (float, 0.0, 1.0)},
    "bio": {"name": (str,), "role": (str,), "corner": ("enum", ("lower-left", "lower-right", "upper-left")),
            "plate": ("hex",), "accent": ("hex",), "color": ("hex",), "face": (str,)},
    "punch": {"zoom": (float, 1.0, 1.6), "in": (float, 0.05, 2.0), "out": (float, 0.05, 2.0),
              "spring": ("enum", tuple(F.SPRINGS)), "shake": (float, 0.0, 1.0), "shake_speed": (float, 0.1, 3.0),
              "anchor_y": (float, 0.1, 0.9)},
}
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def resolve(v: dict, kit: dict | None, overrides: dict | None = None) -> tuple[dict, dict]:
    kind = v.get("kind")
    vals = dict(HOUSE.get(kind, {}))
    src = {k: "house" for k in vals}
    for field, (a, b) in BRAND_MAP.get(kind, {}).items():
        x = ((kit or {}).get(a) or {}).get(b)
        if x:
            vals[field], src[field] = x, "brand"
    for k, x in ((overrides or {}).get(kind) or {}).items():
        if k in vals:
            vals[k], src[k] = x, "all"
    for k, x in (v.get("set") or {}).items():
        if k in vals:
            vals[k], src[k] = x, "here"
    return vals, src


def _ok(kind: str, k: str, x) -> bool:
    spec = FIELDS[kind].get(k)
    if not spec:
        return False
    t = spec[0]
    if t == "hex":
        return isinstance(x, str) and bool(HEX.match(x))
    if t == "enum":
        return x in spec[1]
    if t is bool:
        return isinstance(x, bool)
    if t is float:
        return isinstance(x, (int, float)) and spec[1] <= float(x) <= spec[2]
    return isinstance(x, str) and len(x) <= 120


def clean(c: dict, words: list[dict]) -> tuple[list[dict], list[str]]:
    """Keep the valid visuals of a clip; return (kept, reasons for what was dropped)."""
    from .candidates import kept_ranges
    kept, why = [], []
    ranges = kept_ranges(c)
    seen: set[str] = set()
    for i, v in enumerate(c.get("visuals") or []):
        vid = str(v.get("id") or f"V-{i + 1:02d}")
        kind = v.get("kind")
        try:
            t0, t1 = float(v["t0"]), float(v["t1"])
        except (KeyError, TypeError, ValueError):
            why.append(f"{vid}: needs t0 and t1")
            continue
        if kind not in KINDS:
            why.append(f"{vid}: unknown kind {kind!r}")
        elif t1 - t0 < 0.2:
            why.append(f"{vid}: shorter than 0.2 s")
        elif not any(a - 0.05 <= t0 and t1 <= b + 0.05 for a, b in ranges):
            why.append(f"{vid}: {t0}–{t1} is not inside one kept range")
        elif vid in seen:
            why.append(f"{vid}: duplicate id")
        else:
            st = {k: x for k, x in (v.get("set") or {}).items() if _ok(kind, k, x)}
            bad = sorted(set(v.get("set") or {}) - set(st))
            if bad:
                why.append(f"{vid}: ignored {', '.join(bad)} (unknown or out of range)")
            if kind == "kinetic":
                heard = " ".join(w["w"] for w in words if w["end"] > t0 + 0.02 and w["start"] < t1 - 0.02)
                text = (st.get("text") or "").strip() or heard
                if norm(text) not in norm(heard):
                    why.append(f"{vid}: kinetic text {text!r} is not what is said between {t0} and {t1} ({heard!r})")
                    continue
                st["text"] = text
            if kind == "bio" and not (st.get("name") or "").strip():
                why.append(f"{vid}: a bio card needs a name")
                continue
            seen.add(vid)
            kept.append({"id": vid, "kind": kind, "t0": round(t0, 3), "t1": round(t1, 3), "set": st})
        if len(kept) >= MAX:
            break
    return sorted(kept, key=lambda x: x["t0"]), why


def norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", " ", s, flags=re.UNICODE).strip().lower()


# -------- render helpers: punch-in zoom as an ffmpeg expression ---------------


def _step_expr(u: str, w: float, z: float) -> str:
    """Closed-form damped spring step response in ffmpeg's expression language (0 for u < 0)."""
    wd = w * (1 - z * z) ** 0.5
    k = z / (1 - z * z) ** 0.5
    return f"(gte({u},0)*(1-exp(-{z * w:.4f}*{u})*(cos({wd:.4f}*{u})+{k:.4f}*sin({wd:.4f}*{u}))))"


def zoom_expr(punches: list[dict]) -> str:
    """Z(t) on the output timeline: 1 + Σ dz · (spring up at a) · (1 − spring down at b − out)."""
    terms = []
    for p in punches:
        w, z = F.SPRINGS.get(p["spring"], F.SPRINGS["default"])
        a, b, dz = p["a"], p["b"], p["zoom"] - 1
        up = _step_expr(f"(t-{a:.3f})", w, z)
        down = _step_expr(f"(t-{max(a, b - p['out']):.3f})", w, z)
        terms.append(f"{dz:.4f}*{up}*(1-{down})")
    return "1+" + "+".join(terms) if terms else "1"


def shake_expr(punches: list[dict], axis: int, amp_px: float) -> str:
    """Deterministic camera shake inside each punch: a sum of incommensurate sines, gated to the window."""
    terms = []
    for p in punches:
        if p["shake"] <= 0:
            continue
        s = p["shake_speed"] * 6.2832
        ph = 1.3 if axis else 0.0
        terms.append(f"between(t,{p['a']:.3f},{p['b']:.3f})*{p['shake'] * amp_px:.2f}*"
                     f"(0.6*sin({s * 1.0:.3f}*t+{ph})+0.3*sin({s * 2.37:.3f}*t+{ph + 0.7})+0.1*sin({s * 5.11:.3f}*t))")
    return "+".join(terms) if terms else "0"


def ui_spec() -> dict:
    """The house defaults, the brand map and each field's editor, for the page (it mirrors `resolve`)."""
    fields = {}
    for kind, spec in FIELDS.items():
        out = {}
        for k, t in spec.items():
            if t[0] == "hex":
                out[k] = {"type": "hex"}
            elif t[0] == "enum":
                out[k] = {"type": "enum", "options": list(t[1])}
            elif t[0] is bool:
                out[k] = {"type": "bool"}
            elif t[0] is float:
                out[k] = {"type": "float", "min": t[1], "max": t[2]}
            else:
                out[k] = {"type": "text"}
        fields[kind] = out
    return {"defaults": HOUSE, "brand_map": {k: {f: list(p) for f, p in m.items()} for k, m in BRAND_MAP.items()},
            "labels": LABEL, "fields": fields}
