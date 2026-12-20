"""Candidates: validate what the agent proposed, snap it, and apply review feedback.

candidates/candidates.json — written by the agent after reading transcript/packed.md:

    {"version": 1, "video_id": "...",
     "candidates": [
       {"id": "c01", "rank": 1, "in": 724.1, "out": 771.0, "cuts": [[741.2, 744.9]],
        "first_words": "the reason nobody ships", "last_words": "and that is the trick",
        "title": "Why nobody ships", "hook": "...", "why": "...",
        "signals": ["heatmap_peak", "comments:14"], "aspect": "9x16",
        "post_caption": "...", "hashtags": ["..."]}]}

`first_words`/`last_words` are checked against the transcript. A candidate whose
quotes are not near its timestamps is dropped rather than cut: that is how a
timestamp an agent drifted by a paragraph gets caught.

After `prepare()`, each candidate also carries `duration`, `status` (pending /
approve / reject / maybe / dropped), `requested` (the pre-snap window) and
`snap_note`. The review page edits in/out/cuts/title/status/aspect/framing and
`apply_review()` folds that back in — re-snapping every moved edge.
"""

from __future__ import annotations

from typing import Any, Callable

from . import snap
from .framing import ASPECTS, LAYOUTS, plan_framing, rules_of, zoom_fields
from .workspace import Workspace, now_iso, slugify

MIN_DUR = 12.0
MAX_DUR = 90.0
TARGET = (20.0, 60.0)


def load(ws: Workspace) -> dict:
    return ws.read_json(ws.candidates, {"version": 1, "candidates": []})


def save(ws: Workspace, data: dict) -> None:
    ws.write_json(ws.candidates, data)


def load_words(ws: Workspace, with_edits: bool = True) -> list[dict]:
    """Base transcript words, with the user's corrections overlaid.

    Edits live in transcript/word_edits.json as {"<index>": "new text"} ("" = drop
    the word from captions). The original file is never rewritten, and timing is
    untouched, so snapping keeps working on a deleted word's edges.
    """
    words = ws.read_json(ws.words, {}).get("words", [])
    if not with_edits:
        return words
    edits = ws.read_json(ws.transcript / "word_edits.json", {})
    if not edits:
        return words
    out = []
    for i, w in enumerate(words):
        e = edits.get(str(i))
        if e is None:
            out.append(w)
        elif e == "":
            out.append({**w, "orig": w["w"], "deleted": True, "edited": True})
        else:
            out.append({**w, "orig": w["w"], "w": e, "edited": True})
    return out


def edit_word(ws: Workspace, index: int, text: str | None) -> dict:
    """Record one correction (text None = revert). Returns the merged word."""
    path = ws.transcript / "word_edits.json"
    edits = ws.read_json(path, {})
    base = ws.read_json(ws.words, {}).get("words", [])
    if not 0 <= index < len(base):
        raise ValueError(f"word index {index} out of range")
    if text is None or text == base[index]["w"]:
        edits.pop(str(index), None)
    else:
        edits[str(index)] = text.strip()
    ws.write_json(path, edits)
    return load_words(ws)[index]


def fixlist(ws: Workspace) -> dict[str, str]:
    """original-word → replacement, for carrying edits onto another provider's transcript."""
    edits = ws.read_json(ws.transcript / "word_edits.json", {})
    base = ws.read_json(ws.words, {}).get("words", [])
    out: dict[str, str] = {}
    for k, v in edits.items():
        try:
            orig = base[int(k)]["w"]
        except (ValueError, IndexError):
            continue
        out[orig.strip().lower().strip(".,!?;:")] = v
    return out


def normalise_cuts(cuts: Any, s: float, e: float, words: list[dict]) -> list[list[float]]:
    out: list[list[float]] = []
    for c in cuts or []:
        try:
            a, b = float(c[0]), float(c[1])
        except (TypeError, ValueError, IndexError):
            continue
        if b <= a:
            continue
        # a cut removes [a, b): its start is a word END and its end a word START
        a2 = snap.snap_end(words, a) - snap.PAD_END
        b2 = snap.snap_start(words, b) + snap.PAD_START
        a2, b2 = max(s, a2), min(e, b2)
        if b2 - a2 >= 0.2:
            out.append([round(a2, 3), round(b2, 3)])
    out.sort()
    merged: list[list[float]] = []
    for a, b in out:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def clean_overrides(items: list, s: float, e: float) -> list[dict]:
    """The review page's manual framing segments, validated: inside the clip, known layouts/targets, ≤ 200."""
    out = []
    for ov in items[:200]:
        try:
            t0, t1 = max(float(ov["t0"]), s), min(float(ov["t1"]), e)
        except (KeyError, TypeError, ValueError):
            continue
        if t1 - t0 < 0.04:
            continue
        o = {"t0": round(t0, 3), "t1": round(t1, 3)}
        if ov.get("layout") in LAYOUTS:
            o["layout"] = ov["layout"]
        tgt = str(ov.get("target") or "")
        if tgt in ("face", "centre", "custom") or (tgt[:1] == "S" and tgt[1:].isdigit()):
            o["target"] = tgt
            if tgt == "custom":
                o["x"] = round(min(max(float(ov.get("x", 0.5)), 0.0), 1.0), 4)
        if isinstance(ov.get("order"), list):
            o["order"] = [str(x) for x in ov["order"]][:2]
        o.update(zoom_fields(ov))
        out.append(o)
    return out


def kept_duration(c: dict) -> float:
    total = float(c["out"]) - float(c["in"])
    for a, b in c.get("cuts") or []:
        total -= max(0.0, min(b, c["out"]) - max(a, c["in"]))
    return round(max(0.0, total), 3)


def prepare(ws: Workspace, progress: Callable[[str, str], None] | None = None,
            framing_mode: str = "auto") -> dict:
    """Validate + snap every candidate, then build the framing plan. Moves the phase to `planned`."""
    say = progress or (lambda step, msg: print(f"[{step}] {msg}", flush=True))
    words = load_words(ws)
    if not words:
        raise RuntimeError("no transcript words — ingest first")
    data = load(ws)
    cands = data.get("candidates") or []
    if not cands:
        raise RuntimeError(f"no candidates in {ws.candidates}")

    kept, dropped = [], []
    for i, c in enumerate(cands, start=1):
        c = dict(c)
        c.setdefault("id", f"c{i:02d}")
        try:
            s_req, e_req = float(c["in"]), float(c["out"])
        except (KeyError, TypeError, ValueError):
            dropped.append({**c, "drop_reason": "missing or non-numeric in/out"})
            continue
        if not snap.quote_matches(words, s_req, c.get("first_words", ""), tail=False):
            dropped.append({**c, "drop_reason": f"first_words {c.get('first_words')!r} not found near {s_req:.1f}s"})
            continue
        if not snap.quote_matches(words, e_req, c.get("last_words", ""), tail=True):
            dropped.append({**c, "drop_reason": f"last_words {c.get('last_words')!r} not found near {e_req:.1f}s"})
            continue
        s, e = snap.snap_range(words, s_req, e_req)
        note = None
        # The floor and ceiling apply to what the viewer sees — the span minus the internal cuts — and are met by
        # moving `out`, never by eating into a kept range before the last cut.
        cuts = normalise_cuts(c.get("cuts"), s, e, words)
        removed = sum(b - a for a, b in cuts)
        last_cut_end = max((b for _, b in cuts), default=s)
        if e - s - removed > MAX_DUR:
            e = snap.snap_end(words, max(e - (e - s - removed - MAX_DUR), last_cut_end + MIN_DUR / 2), window=4.0)
            limit = s + removed + MAX_DUR
            if e > limit:                    # the nearest sentence end was past the ceiling: take the last word before it
                e = max((w["end"] for w in words if s < w["end"] <= limit), default=limit)
            note = f"trimmed to the {MAX_DUR:.0f}s ceiling"
        elif e - s - removed < MIN_DUR:
            e = snap.snap_end(words, e + (MIN_DUR - (e - s - removed)), window=4.0)
            note = f"extended to the {MIN_DUR:.0f}s floor"
        c["requested"] = {"in": round(s_req, 3), "out": round(e_req, 3)}
        c["in"], c["out"] = s, e
        c["cuts"] = normalise_cuts(cuts, s, e, words)
        c["duration"] = kept_duration(c)
        c["status"] = c.get("status") if c.get("status") in ("pending", "approve", "reject", "maybe") else "pending"
        c["aspect"] = c.get("aspect") if c.get("aspect") in ASPECTS else (ws.inputs.get("aspect") or "9x16")
        c["snap_note"] = note
        c.setdefault("title", "")
        c.setdefault("hook", "")
        c.setdefault("why", "")
        c.setdefault("signals", [])
        c.setdefault("post_caption", "")
        c.setdefault("hashtags", [])
        c["slug"] = slugify(c.get("title") or c.get("hook") or c["id"])
        if c.get("visuals"):   # kinetic phrases, bio cards, punch-ins — validated against the snapped clip
            from .visuals import clean as clean_visuals
            c["visuals"], why = clean_visuals(c, words)
            for w in why:
                say("candidates", f"  {c['id']} visual dropped · {w}")
        kept.append(c)

    kept.sort(key=lambda c: (c.get("rank") or 99, c["in"]))
    for i, c in enumerate(kept, start=1):
        c["rank"] = i
    data["candidates"] = kept
    data["dropped"] = dropped + [d for d in data.get("dropped", []) if d.get("drop_reason", "").startswith("review")]
    data["prepared_at"] = now_iso()
    save(ws, data)
    # New proposals invalidate a half-finished review: a stale draft would lay old in/out/cuts over them on load.
    draft = ws.candidates_dir / "review_draft.json"
    if draft.exists():
        draft.unlink()
    say("candidates", f"{len(kept)} candidates snapped to word boundaries"
        + (f", {len(dropped)} dropped (quotes did not match the transcript)" if dropped else ""))
    for d in dropped:
        say("candidates", f"  dropped {d.get('id')}: {d['drop_reason']}")

    plan_framing(ws, mode=framing_mode, progress=say)
    ws.mark_stage("plan", status="ok", candidates=len(kept), dropped=len(dropped))
    ws.set_phase("planned")
    return data


# -------- review -------------------------------------------------------------


def apply_review(ws: Workspace, review: dict, progress: Callable[[str, str], None] | None = None) -> dict:
    """Fold a review_v<N>.json into candidates.json. Every moved edge is re-snapped."""
    say = progress or (lambda step, msg: None)
    words = load_words(ws)
    data = load(ws)
    by_id = {c["id"]: c for c in data.get("candidates", [])}
    changed: list[str] = []
    if isinstance(review.get("house_overrides"), dict):   # "apply to all like this", per visual kind
        from .visuals import FIELDS, _ok
        data["house_overrides"] = {k: {f: x for f, x in (v or {}).items() if _ok(k, f, x)}
                                   for k, v in review["house_overrides"].items() if k in FIELDS}

    for item in review.get("items", []):
        c = by_id.get(item.get("id"))
        if not c:
            continue
        old = (c["in"], c["out"], tuple(map(tuple, c.get("cuts") or [])), c.get("aspect"))
        if item.get("in") is not None and item.get("out") is not None:
            s, e = snap.snap_range(words, float(item["in"]), float(item["out"]))
            c["in"], c["out"] = s, e
        if "cuts" in item:
            c["cuts"] = normalise_cuts(item.get("cuts"), c["in"], c["out"], words)
        if item.get("status") in ("pending", "approve", "reject", "maybe"):
            c["status"] = item["status"]
        if item.get("title") is not None:
            c["title"] = str(item["title"]).strip()
            c["slug"] = slugify(c["title"] or c["id"])
        if item.get("aspect") in ASPECTS:
            c["aspect"] = item["aspect"]
        if item.get("framing_mode") in ("auto", "face", "centre"):
            c["framing_mode"] = item["framing_mode"]
        if isinstance(item.get("captions"), dict):
            c["captions"] = item["captions"]
        if isinstance(item.get("overlay"), dict):   # title motion + SFX → the render route
            c["overlay"] = {"title": "spring" if item["overlay"].get("title") == "spring" else "fade",
                            "sfx": bool(item["overlay"].get("sfx"))}
        if isinstance(item.get("visuals"), list):
            from .visuals import clean as clean_visuals
            c["visuals"], _why = clean_visuals({**c, "visuals": item["visuals"]}, words)
        if isinstance(item.get("word_notes"), list):   # notes pinned to a word or a visual
            c["word_notes"] = [{"at": str(n.get("at", ""))[:40], "text": str(n.get("text", ""))[:600],
                                "status": n.get("status", "open") if n.get("status") in ("open", "done") else "open"}
                               for n in item["word_notes"][:40] if str(n.get("text", "")).strip()]
        if isinstance(item.get("framing_overrides"), list):
            c["framing_overrides"] = clean_overrides(item["framing_overrides"], c["in"], c["out"])
        if isinstance(item.get("framing_rules"), dict):
            c["framing_rules"] = {k: v for k, v in rules_of({"framing_rules": item["framing_rules"]}).items()}
        if item.get("note"):
            c["note"] = str(item["note"])
        if item.get("ratings"):
            c["ratings"] = item["ratings"]
        if "cover" in item:
            cover = item.get("cover")
            if cover is None:
                c.pop("cover", None)
            elif isinstance(cover, (int, float)):
                c["cover"] = round(float(cover), 3)
        c["duration"] = kept_duration(c)
        if (c["in"], c["out"], tuple(map(tuple, c.get("cuts") or [])), c.get("aspect")) != old:
            changed.append(c["id"])

    n = len(by_id)
    for add in review.get("added", []):
        try:
            s, e = snap.snap_range(words, float(add["in"]), float(add["out"]))
        except (KeyError, TypeError, ValueError):
            continue
        if e - s < 3.0:
            continue
        n += 1
        cid = add.get("id") if str(add.get("id", "")).startswith("u") else f"u{n:02d}"
        while cid in by_id:
            n += 1
            cid = f"u{n:02d}"
        first, last = snap.edge_text(words, s, e)
        c = {"id": cid, "rank": n, "in": s, "out": e, "cuts": [], "first_words": first, "last_words": last,
             "title": str(add.get("title") or "").strip(), "hook": first, "why": "added by the user in review",
             "signals": ["user_added"], "aspect": add.get("aspect") if add.get("aspect") in ASPECTS else "9x16",
             "post_caption": "", "hashtags": [], "status": add.get("status") or "approve",
             "note": add.get("note", ""), "requested": {"in": float(add["in"]), "out": float(add["out"])},
             "snap_note": None, "captions": add.get("captions") if isinstance(add.get("captions"), dict) else None,
             "overlay": add.get("overlay") if isinstance(add.get("overlay"), dict) else None}
        if isinstance(add.get("cover"), (int, float)):
            c["cover"] = round(float(add["cover"]), 3)
        c["slug"] = slugify(c["title"] or cid)
        c["duration"] = kept_duration(c)
        by_id[cid] = c
        data["candidates"].append(c)
        changed.append(cid)

    data["last_review"] = {"version": review.get("version"), "final": bool(review.get("final")),
                           "global_note": review.get("global_note", ""), "at": now_iso()}
    save(ws, data)
    if changed:
        say("framing", f"re-planning framing for {len(changed)} changed clip(s)")
        modes = {by_id[i].get("framing_mode", "auto") for i in changed}
        centre_ids = [i for i in changed if by_id[i].get("framing_mode") == "centre"]
        auto_ids = [i for i in changed if by_id[i].get("framing_mode") != "centre"]
        if centre_ids:
            plan_framing(ws, ids=centre_ids, mode="centre", progress=say)
        if auto_ids:
            plan_framing(ws, ids=auto_ids, mode="auto", progress=say)
        _ = modes
    return data


def approved_ids(data: dict) -> list[str]:
    return [c["id"] for c in data.get("candidates", []) if c.get("status") == "approve"]


def write_approval(ws: Workspace, data: dict) -> list[str]:
    ids = approved_ids(data)
    ws.write_json(ws.approved, {"approved_at": now_iso(), "clip_ids": ids})
    ws.set_phase("approved")
    return ids


def kept_ranges(c: dict) -> list[tuple[float, float]]:
    s, e = float(c["in"]), float(c["out"])
    cuts = sorted((float(a), float(b)) for a, b in (c.get("cuts") or []))
    out, cur = [], s
    for a, b in cuts:
        if a > cur:
            out.append((cur, min(a, e)))
        cur = max(cur, b)
    if cur < e:
        out.append((cur, e))
    return out or [(s, e)]
