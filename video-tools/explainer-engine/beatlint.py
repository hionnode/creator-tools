"""Beat lint: every SAY("phrase") in a scene checked against the measured word timings (vo/words.json).

    python3 $ENGINE/beatlint.py <project> [--only s02-sources,…] [--tail 0.5] [--json]

Codes (per SAY phrase, in the order the scene uses them; a repeated phrase is checked once):
  say_missing  error  the phrase is not in the scene's aligned voice line (whole words; says the closest words)
  say_in_tail  error  the phrase starts in the last `tail` seconds of the scene, where a transition can swallow it
  say_weak     warn   a word of the phrase was placed by interpolation, not heard: its time is a guess

Times are scene-local, the same clock as SAY() in the scene script: the voice starts at `vo_local` (timeline.json),
and an overlay scene (`<!-- overlay: x -->`) starts x seconds early and runs 2x longer, as assemble.py builds it.
Exit 1 when there is any error; 2 when the words data is missing or stale (with the command that fixes it).
"""
from __future__ import annotations

import argparse, difflib, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from assemble import parse_fragment  # noqa: E402  (stdlib-only imports)
from words import WordsError, PhraseNotFound, line_words, load_words, phrase_span  # noqa: E402

SCHEMA_VERSION = 1
SAY_RE = re.compile(r'SAY\("([^"]+)"\)')  # the same pattern xv.py lint_scene uses
LEVEL = {"say_missing": "error", "say_in_tail": "error", "say_weak": "warn"}
CODES = list(LEVEL)


def says(script: str) -> list[str]:
    """SAY phrases of a scene script, first use order, each once."""
    return list(dict.fromkeys(SAY_RE.findall(script)))


def lint_beats(scene_id: str, says: list[str], words_line, vo_offset: float, scene_duration: float,
               tail: float = 0.5) -> list[dict]:
    """Findings for one scene. words_line: a vo/words.json line (or its words list); vo_offset: scene-local time the
    voice clip starts; scene_duration: scene length in the same clock. Pure."""
    out = []
    words = words_line["words"] if isinstance(words_line, dict) else words_line

    def add(code, phrase, t, msg):
        out.append({"scene": scene_id, "code": code, "level": LEVEL[code], "phrase": phrase,
                    "t": None if t is None else round(t, 3), "message": msg})
    for phrase in dict.fromkeys(says):
        try:
            i, j = phrase_span(words_line, phrase)
        except PhraseNotFound as e:
            add("say_missing", phrase, None, str(e))
            continue
        t = vo_offset + words[i]["start"]
        if t >= scene_duration - tail:
            add("say_in_tail", phrase, t, f'SAY("{phrase}") at {t:.2f}s is in the last {tail:g}s of the scene '
                f"({scene_duration:.2f}s); a transition may swallow it. Fix: give the scene more `tail` in "
                "scenes.json, or key the beat to an earlier word")
        guessed = [w["w"] for w in words[i:j + 1] if w["source"] != "stt"]
        if guessed:
            add("say_weak", phrase, t, f'SAY("{phrase}") at {t:.2f}s: {", ".join(guessed)} not heard by the STT, '
                "so the time is interpolated. Fix: listen to the clip near this time; nudge the beat by eye if needed")
    return out


def lint_project(proj: Path, only: set[str] | None = None, tail: float = 0.5) -> list[dict]:
    """All findings for a project, in timeline order. Raises WordsError when words.json is missing or stale."""
    tl = json.loads((proj / "timeline.json").read_text())["scenes"]
    ids = [s["id"] for s in tl]
    for x in sorted(only or ()):
        if x not in ids:
            near = difflib.get_close_matches(x, ids, 1)
            raise WordsError(f"--only {x}: no such scene" + (f" (did you mean {near[0]}?)" if near else ""))
    doc = None
    out = []
    for sc in tl:
        f = proj / "scenes" / f"{sc['id']}.html"
        if (only and sc["id"] not in only) or not f.exists():
            continue
        frag = parse_fragment(f.read_text())
        phrases = says(frag["script"])
        if not phrases:
            continue
        if not sc.get("vo"):
            out += [{"scene": sc["id"], "code": "say_missing", "level": "error", "phrase": p, "t": None,
                     "message": f'SAY("{p}") in a scene with no voice line'} for p in phrases]
            continue
        doc = doc or load_words(proj)
        ln = line_words(doc, Path(sc["vo"]).stem, sc.get("text"))
        ov = frag["overlay"]
        out += lint_beats(sc["id"], phrases, ln, sc.get("vo_local", 0.0) + ov, sc["duration"] + 2 * ov, tail)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project")
    ap.add_argument("--only", default="", help="comma-separated scene ids")
    ap.add_argument("--tail", type=float, default=0.5)
    ap.add_argument("--json", action="store_true", help="print the findings as JSON")
    a = ap.parse_args(argv)
    proj = Path(a.project).resolve()
    try:
        found = lint_project(proj, set(filter(None, a.only.split(","))), a.tail)
    except WordsError as e:
        print(f"beatlint: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"schema_version": SCHEMA_VERSION, "findings": found}, indent=1, ensure_ascii=False))
    else:
        for f in found:
            print(f"  {f['scene']}: {f['level']}: {f['code']}: {f['message']}")
        n_err = sum(f["level"] == "error" for f in found)
        print(f"beatlint: {n_err} errors, {len(found) - n_err} warnings")
    return 1 if any(f["level"] == "error" for f in found) else 0


if __name__ == "__main__":
    sys.exit(main())
