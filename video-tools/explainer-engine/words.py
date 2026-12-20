"""Measured word timings for the voice-over: the owner's script words, timed from local speech-to-text.

    python3 $ENGINE/words.py <project> [--only s01,s02] [--model small]
    python3 $ENGINE/vo.py <project> --words [--only …] [--stt-model small]     # the same step

For each line in <project>/vo/timings.json it transcribes vo/<id>.wav with the local faster-whisper script
(transcribe_local.py, run with `uv run`; the audio never leaves the machine), aligns the heard
words to the line's text, and writes vo/words.json:

    {"schema_version": 1, "model": "faster-whisper/small",
     "lines": [{"id", "text", "wav_sha256", "duration", "match", "ok", "heard", "diff",
                "words": [{"w", "at", "start", "end", "source"}]}]}

`w` is the script token exactly as written (punctuation kept; " ".join(w) == text), `at` its character offset in
`text`, `source` is "stt" (timed by a heard word) or "interp" (placed between heard neighbours by character length).
`match` is the anchored fraction; a line is `ok` at match >= 0.90. The script is the truth: STT only supplies times,
it never changes a word. Exit 1 lists the lines that are not ok, with what was heard where it differs.

Raw STT is cached in vo/stt/<id>.json with the wav's sha256 and the model, so a re-run on unchanged audio is free
and returns the same numbers.

Normalisation (both sides, one key per token): lower case; everything but a-z0-9 removed ("'Matched'" → matched,
"side's" → sides, "N.P.K." → npk, "sign-off" → signoff); UK spelling → US (vo.UK_US); a single number word → digits
("two" → 2, "forty" → 40). Where the plain diff disagrees, a replaced stretch still anchors when the two sides are the
same once spaces are removed ("N P K" = "NPK"), the same after expanding contractions ("it's" = "it is"), or the
same number ("2024" = "twenty twenty four" or "two thousand twenty four"; "2,024" = 2024; "twenty-four" = 24),
or a known accent mishear from vo.KNOWN_STT ("cart" heard as "card"). Any other mishear is left unanchored.
Not handled (left to interpolation): ordinals ("3rd" vs "third"), decimals, currency and unit words said aloud
("$5" vs "five dollars" anchors "5" only), and acronyms spoken as words.
"""
from __future__ import annotations

import argparse, difflib, hashlib, json, re, shutil, subprocess, sys, tempfile, wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from vo import CONTRACTIONS, KNOWN_STT, UK_US  # noqa: E402  (vo.py imports only the stdlib at the top)

SCHEMA_VERSION = 1
OK_MATCH = 0.90
OUTLIER_S = 0.8
MODELS = ["tiny", "base", "small", "medium"]
TRANSCRIBE = HERE / "transcribe_local.py"
STT_CMD = ["uv", "run", "--quiet"]

UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if i > 1}
NUMBER_WORDS = {**{w: str(i) for i, w in enumerate(UNITS)}, **{w: str(v) for w, v in TENS.items()}}
SCALE = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
CONTRACTED = {k.replace("'", ""): v.replace(" ", "") for k, v in CONTRACTIONS.items()}


class WordsError(ValueError):
    """Bad or missing words data; the message says how to fix it."""


class PhraseNotFound(WordsError):
    """A SAY phrase that is not in the aligned line."""


# ---------------------------------------------------------------- normalising (pure)

def key(token: str) -> str:
    """The comparison key of one token ('' for a token with no letters or digits, such as '—')."""
    k = re.sub(r"[^a-z0-9]", "", token.lower().replace("’", "'"))
    k = UK_US.get(k, k)
    return NUMBER_WORDS.get(k, k)


def tokens(text: str) -> list[tuple[int, str]]:
    """(char offset, token) for every whitespace-separated token, in order."""
    return [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]


def _spoken(tok: str) -> list[str]:
    """Keys of a token read as words: 'twenty-four' → ['20', '4'] (only for number parsing)."""
    return [key(p) for p in re.split(r"[-–]", tok) if key(p)]


def number_values(parts: list[str]) -> set[int]:
    """Every integer a run of number keys can mean: digits, cardinal words, or a year read in pairs.
    ['2024'] → {2024}; ['20', '20', '4'] → {2024}; ['2', 'thousand', '20', '4'] → {2024}; else set()."""
    parts = [p for p in parts if p != "and"]
    if not parts:
        return set()
    if len(parts) == 1 and parts[0].isdigit():
        return {int(parts[0])}
    if not all(p.isdigit() and int(p) < 100 or p in SCALE or p == "oh" for p in parts):
        return set()
    out = set()
    total, cur, ok = 0, 0, "oh" not in parts
    for p in parts:
        if p in SCALE:
            if SCALE[p] == 100:
                cur = (cur or 1) * 100
            else:
                total, cur = total + (cur or 1) * SCALE[p], 0
        elif cur % 10 == 0 and cur % 100 + int(p) < 100 and not (cur % 100 and int(p) >= 10):
            cur += int(p)
        else:
            ok = False
    if ok:
        out.add(total + cur)

    def pair(g: list[str]) -> int | None:  # a two-digit group: 'nineteen', 'twenty four', 'oh five'
        if len(g) == 1 and g[0].isdigit() and 10 <= int(g[0]) < 100:
            return int(g[0])
        if len(g) == 2 and g[1].isdigit() and int(g[1]) < 10:
            if g[0] == "oh":
                return int(g[1])
            if g[0].isdigit() and int(g[0]) % 10 == 0 and 20 <= int(g[0]) <= 90:
                return int(g[0]) + int(g[1])
        return None
    for cut in range(1, len(parts)):
        a, b = pair(parts[:cut]), pair(parts[cut:])
        if a is not None and b is not None and a >= 10:
            out.add(a * 100 + b)
    return out


def _same(script_toks: list[str], heard_toks: list[str]) -> bool:
    """A replaced stretch that is really the same speech: spacing, contractions, a number said another way, or a
    pair in vo.KNOWN_STT (an accent mishear heard on every take of a clean clip: the heard word's time is right)."""
    a = [key(t) for t in script_toks]
    b = [key(t) for t in heard_toks]
    if (" ".join(a), " ".join(b)) in KNOWN_STT:
        return True
    if "".join(a) == "".join(b) or "".join(CONTRACTED.get(k, k) for k in a) == "".join(CONTRACTED.get(k, k) for k in b):
        return True
    va = number_values([k for t in script_toks for k in _spoken(t)])
    return bool(va & number_values([k for t in heard_toks for k in _spoken(t)]))


# ---------------------------------------------------------------- aligning (pure)

def _lerp_offsets(words: list[dict], lo: int, hi: int, t0: float, t1: float, c0: int, c1: int) -> None:
    """Time words[lo:hi] by character offset, mapping offset c0 → t0 and c1 → t1."""
    span = max(c1 - c0, 1)
    for w in words[lo:hi]:
        s = t0 + (t1 - t0) * (w["at"] - c0) / span
        e = t0 + (t1 - t0) * (w["at"] + len(w["w"]) - c0) / span
        w["start"], w["end"] = round(s, 3), round(max(e, s), 3)


def _fill(words: list[dict], anchored: list[bool], left: float, right: float, text_len: int) -> None:
    """Interpolate every unanchored word between its neighbouring anchors (or the clip's speech edges)."""
    idx = [i for i, a in enumerate(anchored) if a]
    bounds = [(-1, left, 0)] + [(i, None, None) for i in idx] + [(len(words), right, text_len)]
    for (i, ti, ci), (j, tj, cj) in zip(bounds, bounds[1:]):
        if j - i <= 1:
            continue
        t0 = words[i]["end"] if i >= 0 else ti
        c0 = words[i]["at"] + len(words[i]["w"]) if i >= 0 else ci
        t1 = words[j]["start"] if j < len(words) else tj
        c1 = words[j]["at"] if j < len(words) else cj
        _lerp_offsets(words, i + 1, j, t0, max(t1, t0), c0, c1)
        for w in words[i + 1:j]:
            w["source"] = "interp"


def _worst_outlier(words: list[dict], anchored: list[bool]) -> tuple[int, float] | None:
    """The anchor furthest (> OUTLIER_S) from where its two neighbouring anchors put it by character offset."""
    idx = [i for i, a in enumerate(anchored) if a]
    worst = None
    for p, k, n in zip(idx, idx[1:], idx[2:]):
        c0, c1 = words[p]["at"] + len(words[p]["w"]), words[n]["at"]
        t0, t1 = words[p]["end"], words[n]["start"]
        expect = t0 + (t1 - t0) * (words[k]["at"] - c0) / max(c1 - c0, 1)
        off = abs(words[k]["start"] - expect)
        if off > OUTLIER_S and (worst is None or off > worst[1]):
            worst = (k, off)
    return worst


def align(script_text: str, stt_words: list[dict], duration: float | None = None) -> dict:
    """Time every script word from heard words. Returns {"words": [...], "match": float, "diff": [[script, heard]]}.

    stt_words: [{"w", "start", "end"}] in time order (the transcribe_local.py schema). The output words are exactly
    the script's tokens in order. Matched keys (difflib, autojunk off) are anchors; a replaced stretch that is the
    same speech (see _same) anchors too, its words spread over the heard span by character length. Outliers: the
    anchor furthest from the character-length interpolation between its two neighbouring anchors is downgraded, one
    at a time, until none is more than OUTLIER_S off (first and last anchors have one neighbour and are not
    checked). Unanchored words are then placed between neighbouring anchors by character offset; before the first
    anchor the edge is the first heard word's start, after the last it is the last heard word's end (clamped to
    `duration` when given). match = anchored / words that have a key."""
    toks = tokens(script_text)
    if not toks:
        raise WordsError("empty script line: nothing to align (is the line's text in vo/timings.json?)")
    heard = [w for w in stt_words if key(w["w"])]
    if not heard:
        raise WordsError("the speech-to-text heard no words: is the clip silent or the wrong file?")
    words = [{"w": t, "at": at, "start": 0.0, "end": 0.0, "source": "interp"} for at, t in toks]
    a = [key(t) for _, t in toks]
    b = [key(w["w"]) for w in heard]
    anchored = [False] * len(words)
    diff = []
    ai = [i for i, k in enumerate(a) if k]  # script positions that take part (a bare '—' does not)
    sm = difflib.SequenceMatcher(None, [a[i] for i in ai], b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        si = ai[i1:i2]
        if op == "equal":
            for s, j in zip(si, range(j1, j2)):
                words[s].update(start=heard[j]["start"], end=heard[j]["end"], source="stt")
                anchored[s] = True
            continue
        said, got = [words[s]["w"] for s in si], [w["w"] for w in heard[j1:j2]]
        if op == "replace" and _same(said, got):
            c0, c1 = words[si[0]]["at"], words[si[-1]]["at"] + len(words[si[-1]]["w"])
            _lerp_offsets(words, si[0], si[-1] + 1, heard[j1]["start"], heard[j2 - 1]["end"], c0, c1)
            for s in si:
                words[s]["source"] = "stt"
                anchored[s] = True
            continue
        diff.append([" ".join(said), " ".join(got)])
    while (hit := _worst_outlier(words, anchored)) is not None:
        anchored[hit[0]] = False
        words[hit[0]]["source"] = "interp"
    first = min(heard[0]["start"], *(w["start"] for w, x in zip(words, anchored) if x)) if any(anchored) \
        else heard[0]["start"]
    last = max(heard[-1]["end"], *(w["end"] for w, x in zip(words, anchored) if x)) if any(anchored) \
        else heard[-1]["end"]
    if duration is not None:
        last = min(last, duration)
    _fill(words, anchored, first, last, len(script_text))
    for w in words:
        if duration is not None:
            w["start"], w["end"] = min(w["start"], duration), min(w["end"], duration)
    starts = [w["start"] for w in words]
    if any(y < x for x, y in zip(starts, starts[1:])):
        raise WordsError(f"word times are not in order after aligning ({starts}); the STT output looks corrupt: "
                         "delete vo/stt/ for this line and run again")
    match = round(sum(anchored[i] for i in ai) / len(ai), 3) if ai else 0.0
    return {"words": words, "match": match, "diff": diff}


# ---------------------------------------------------------------- SAY phrases (pure)

def _line_words(words_line) -> list[dict]:
    return words_line["words"] if isinstance(words_line, dict) else words_line


def phrase_span(words_line, phrase: str) -> tuple[int, int]:
    """(first, last) word index of the first whole-word occurrence of `phrase` (keys compared, so case and
    punctuation don't matter). Raises PhraseNotFound naming the closest run of words in the line."""
    words = _line_words(words_line)
    want = [key(t) for t in phrase.split() if key(t)]
    if not want:
        raise PhraseNotFound(f'SAY("{phrase}") has no words to look for')
    idx = [i for i, w in enumerate(words) if key(w["w"])]
    have = [key(words[i]["w"]) for i in idx]
    n = len(want)
    for s in range(len(have) - n + 1):
        if have[s:s + n] == want:
            return idx[s], idx[s + n - 1]
    best, score = None, -1.0
    for s in range(max(len(have) - n + 1, 1)):
        r = difflib.SequenceMatcher(None, " ".join(want), " ".join(have[s:s + n]), autojunk=False).ratio()
        if r > score:
            best, score = s, r
    hint = ""
    if best is not None and have:
        near = " ".join(words[i]["w"] for i in idx[best:best + n])
        hint = f' Did you mean "{near}"?'
    line_id = words_line.get("id", "the line") if isinstance(words_line, dict) else "the line"
    raise PhraseNotFound(f'SAY("{phrase}") is not in {line_id}.{hint} Fix: quote the words as they are written '
                         "in SCRIPT.md (whole words), or re-run `xv words` if the line was reworded.")


def phrase_time(words_line, phrase: str) -> tuple[float, float]:
    """(start, end) in seconds from the start of the clip, for the first occurrence of `phrase`."""
    i, j = phrase_span(words_line, phrase)
    words = _line_words(words_line)
    return words[i]["start"], words[j]["end"]


# ---------------------------------------------------------------- files (I/O)

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wav_duration(path: Path) -> float:
    try:
        with wave.open(str(path)) as f:
            return round(f.getnframes() / f.getframerate(), 3)
    except wave.Error:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(path)], capture_output=True, text=True, check=True).stdout
        return round(float(out.strip()), 3)


def load_words(proj: Path, check_wavs: bool = True) -> dict:
    """vo/words.json, validated. With check_wavs, every line's vo/<id>.wav must still have the sha256 it was timed
    from (a re-made take makes the times wrong). Raises WordsError with the command that fixes it."""
    f = Path(proj) / "vo" / "words.json"
    if not f.exists():
        raise WordsError(f"{f} is missing. Fix: `python3 {HERE / 'words.py'} {proj}` (or `xv words NN`)")
    doc = json.loads(f.read_text())
    if doc.get("schema_version") != SCHEMA_VERSION:
        raise WordsError(f"{f}: schema_version {doc.get('schema_version')!r}, expected {SCHEMA_VERSION}. "
                         "Fix: run the words step again")
    for ln in doc.get("lines", []):
        missing = {"id", "text", "match", "ok", "words"} - set(ln)
        if missing or any({"w", "start", "end", "source"} - set(w) for w in ln["words"]):
            raise WordsError(f"{f}: line {ln.get('id')} is missing fields {sorted(missing) or 'in its words'}. "
                             "Fix: run the words step again")
    if check_wavs:
        stale = [ln["id"] for ln in doc["lines"] if not _wav_matches(Path(proj), ln)]
        if stale:
            raise WordsError(f"vo/{stale[0]}.wav" + (f" (and {len(stale) - 1} more)" if len(stale) > 1 else "")
                             + " changed since its words were timed (a new take?). Fix: `xv words NN --only "
                             + ",".join(stale) + "`")
    return doc


def _wav_matches(proj: Path, ln: dict) -> bool:
    wav = proj / "vo" / f"{ln['id']}.wav"
    return wav.exists() and sha256(wav) == ln.get("wav_sha256")


def line_words(doc: dict, line_id: str, text: str | None = None) -> dict:
    """One line of a words doc. Raises WordsError if it's missing, or stale (its text differs from `text`)."""
    lines = {ln["id"]: ln for ln in doc["lines"]}
    if line_id not in lines:
        near = difflib.get_close_matches(line_id, list(lines), 1)
        raise WordsError(f"vo/words.json has no line {line_id}" + (f" (did you mean {near[0]}?)" if near else "")
                         + ". Fix: run the words step with --only " + line_id)
    ln = lines[line_id]
    if text is not None and ln["text"] != text:
        raise WordsError(f"vo/words.json line {line_id} was timed for different text (the line was reworded). "
                         f"Fix: run the words step with --only {line_id}")
    return ln


def transcribe(wav: Path, cache: Path, model: str) -> dict:
    """Raw STT for a clip, from vo/stt/<id>.json when the wav's sha256 and the model match, else by running
    transcribe_local.py (then cached)."""
    digest = sha256(wav)
    if cache.exists():
        c = json.loads(cache.read_text())
        if c.get("schema_version") == SCHEMA_VERSION and c.get("sha256") == digest and c.get("model") == model:
            return c["stt"]
    if not shutil.which(STT_CMD[0]):
        raise WordsError("`uv` is not on PATH; it runs the local speech-to-text. Fix: install uv (astral.sh/uv)")
    if not TRANSCRIBE.exists():
        raise WordsError(f"{TRANSCRIBE} is missing (it ships next to words.py)")
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "stt.json"
        r = subprocess.run([*STT_CMD, str(TRANSCRIBE), "--audio", str(wav), "--out", str(out), "--model", model,
                            "--language", "en"], capture_output=True, text=True)
        if r.returncode or not out.exists():
            raise WordsError(f"speech-to-text failed on {wav.name}:\n{(r.stderr or r.stdout)[-1500:]}")
        stt = json.loads(out.read_text())
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps({"schema_version": SCHEMA_VERSION, "sha256": digest, "model": model, "stt": stt},
                                indent=1, ensure_ascii=False))
    return stt


def fmt_diff(diff: list) -> str:
    return "; ".join(f"'{x}' → '{y}'" if x and y else (f"'{x}' not heard" if x else f"heard extra '{y}'")
                     for x, y in diff)


def run(proj: Path, only: set[str] | None = None, model: str = "small") -> int:
    """The words step for a project. Returns the exit code (1 if any line is below OK_MATCH)."""
    proj = Path(proj).resolve()
    vo = proj / "vo"
    tf = vo / "timings.json"
    if not tf.exists():
        raise WordsError(f"{tf} is missing. Fix: make the voice-over first (`vo.py {proj} --auto`)")
    lines = json.loads(tf.read_text())["lines"]
    ids = [ln["id"] for ln in lines]
    for x in sorted(only or ()):
        if x not in ids:
            padded = re.sub(r"^([a-z]*)(\d)$", r"\g<1>0\2", x)
            near = [padded] if padded in ids else difflib.get_close_matches(x, ids, 1)
            raise WordsError(f"--only {x}: no such line" + (f" (did you mean {near[0]}?)" if near else "")
                             + f". Lines: {', '.join(ids)}")
    out = vo / "words.json"
    old = {}
    if out.exists() and only:
        old = {ln["id"]: ln for ln in load_words(proj, check_wavs=False)["lines"]}
    rows = {}
    for ln in lines:
        if only and ln["id"] not in only:
            if ln["id"] in old and _wav_matches(proj, old[ln["id"]]):
                rows[ln["id"]] = old[ln["id"]]
                continue
            if ln["id"] not in old:
                continue
            print(f"{ln['id']}  vo/{ln['id']}.wav changed since it was timed: timing it again", flush=True)
        wav = vo / f"{ln['id']}.wav"
        if not wav.exists():
            raise WordsError(f"{wav} is missing. Fix: `vo.py {proj} --only {ln['id']}`")
        stt = transcribe(wav, vo / "stt" / f"{ln['id']}.json", model)
        dur = wav_duration(wav)
        res = align(ln["text"], stt["words"], duration=dur)
        rows[ln["id"]] = {"id": ln["id"], "text": ln["text"], "model": stt.get("model", model),
                          "wav_sha256": sha256(wav), "duration": dur,
                          "match": res["match"], "ok": res["match"] >= OK_MATCH,
                          "heard": " ".join(w["w"] for w in stt["words"]), "diff": res["diff"],
                          "words": res["words"]}
        r = rows[ln["id"]]
        print(f"{r['id']}  match {r['match']:.3f}  {'ok' if r['ok'] else 'LOW'}  "
              f"{sum(w['source'] == 'interp' for w in r['words'])} interp  {fmt_diff(r['diff'])}", flush=True)
    doc = {"schema_version": SCHEMA_VERSION, "model": f"faster-whisper/{model}",
           "lines": [rows[i] for i in ids if i in rows]}
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    bad = [r for r in doc["lines"] if not r["ok"]]
    print(f"{out.relative_to(proj)}: {len(doc['lines']) - len(bad)} of {len(doc['lines'])} lines ok "
          f"(match >= {OK_MATCH})")
    for r in bad:
        print(f"  {r['id']} match {r['match']:.3f}: {fmt_diff(r['diff'])}\n    script: {r['text']}\n"
              f"    heard:  {r['heard']}")
    if bad:
        print("  Fix: listen to these clips; re-make a wrong take (`vo.py <project> --auto --only …`). A clean clip "
              "the STT mishears still gets usable times, but the unmatched words are guesses (source: interp).")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("project")
    ap.add_argument("--only", default="", help="comma-separated line ids, e.g. s01,s02")
    ap.add_argument("--model", default="small", choices=MODELS)
    a = ap.parse_args(argv)
    try:
        return run(Path(a.project), set(filter(None, a.only.split(","))), a.model)
    except WordsError as e:
        print(f"words: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
