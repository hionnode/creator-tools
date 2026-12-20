"""Voice-over for an explainer video: SCRIPT.md → one clip per line → verified → measured timings.

    python3 $ENGINE/vo.py <project> --auto [--speaker shubh] [--pace 1.0] [--only s03,s07]   # the usual
    python3 $ENGINE/vo.py <project> [--speaker NAME] [--pace 1.0] [--only s03,s07] [--kokoro]
    python3 $ENGINE/vo.py <project> --verify [--only …]
    python3 $ENGINE/vo.py <project> --recorded        # clips you recorded yourself: measure vo/<id>.wav, call nothing
    python3 $ENGINE/vo.py <project> --audition anushka,abhilash,... [--line 1]
    python3 $ENGINE/vo.py <project> --words [--only …] [--stt-model small]   # measured word times (words.py)

Reads <project>/SCRIPT.md: `## Line N — label (Frame N)` sections, `**File:** vo/<id>.wav`, the spoken text
indented 4 spaces, and an optional `**Pace:** 0.85` that overrides --pace for that line. Writes vo/<id>.txt,
vo/<id>.wav, vo/voice.json and vo/timings.json (per line: words, audio seconds, wpm).

--auto is the whole loop (tuned on 19 videos with Sarvam bulbul:v3):
  1. generate the lines (all, or --only);
  2. a line faster than MAX_WPM gets a slower `**Pace:**` written into SCRIPT.md (1.0 → 0.85 → 0.8) and is redone;
  3. verify every clip by STT; a line with a real difference is re-generated (Sarvam is not deterministic), up to
     --tries takes; the take with the fewest differences is kept;
  4. print what is left to check by ear, and write timings.
--verify transcribes each clip back (saaras:v3, `transcribe`; `translit` if the answer is not in Latin script) and
compares it with the script after normalising what the STT changes but a listener would not notice: contractions,
UK/US spelling, number words, spelled-out acronyms. Differences in KNOWN_STT (accent pairs the STT mishears on
every take, e.g. "cart" → "card") are reported as `stt` (probably fine), not as errors. Results in vo/verify.json:
each line is `ok`, `stt` or `check`.

Engines: Sarvam (SARVAM_API_KEY from the environment, or the nearest .env at or above the current directory; only its
presence is ever printed)
or, with --kokoro or no key, `npx hyperframes tts` (local Kokoro; no verify).
"""
import argparse, base64, difflib, json, os, re, shutil, subprocess, sys
from pathlib import Path
import hf  # the pinned, quiet HyperFrames CLI

MODEL = "bulbul:v3"
BREATH = 0.3
MAX_WPM = 225
PACE_STEPS = [0.85, 0.8]

CONTRACTIONS = {"don't": "do not", "doesn't": "does not", "didn't": "did not", "isn't": "is not", "aren't": "are not",
                "wasn't": "was not", "weren't": "were not", "haven't": "have not", "hasn't": "has not", "won't": "will not",
                "can't": "cannot", "couldn't": "could not", "shouldn't": "should not", "wouldn't": "would not",
                "it's": "it is", "that's": "that is", "there's": "there is", "what's": "what is", "you'll": "you will",
                "you're": "you are", "you've": "you have", "we're": "we are", "they're": "they are", "let's": "let us",
                "i'm": "i am", "here's": "here is", "who's": "who is"}
UK_US = {"neighbour": "neighbor", "neighbours": "neighbors", "colour": "color", "colours": "colors", "sceptical":
         "skeptical", "favourite": "favorite", "organise": "organize", "recognise": "recognize", "centre": "center",
         "analyse": "analyze", "programme": "program", "licence": "license", "behaviour": "behavior", "catalogue":
         "catalog", "labelled": "labeled", "labelling": "labeling", "travelled": "traveled", "cancelled": "canceled",
         "modelling": "modeling", "judgement": "judgment", "prioritise": "prioritize", "summarise": "summarize"}
TENS = {w: str(10 * i) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve "
                                           "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
# (script word(s), STT word(s)) pairs heard wrongly on every take of a clean clip: an accent/STT limit, not the voice.
KNOWN_STT = {("cart", "card"), ("cart pdfs", "card pdf"), ("pdfs", "pdf"), ("shorts", "shots"), ("short", "shot"), ("asked", "ask"), ("researches", "researcher"),
             ("publish", "published"), ("claude", "cloud"), ("lock", "log"), ("picks", "pics"), ("pick", "pic"),
             ("too", "to"), ("brain", "drain"), ("by", "a"), ("shot", "shut")}


def load_key() -> str | None:
    if os.environ.get("SARVAM_API_KEY"):
        return os.environ["SARVAM_API_KEY"]
    for d in [Path.cwd().resolve(), *Path.cwd().resolve().parents]:  # the calling project's .env, then above
        env = d / ".env"
        if env.exists():
            for line in env.read_text().splitlines():
                if line.startswith("SARVAM_API_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def spoken(text: str, lexicon: dict[str, str]) -> str:
    """What the voice engine is given: the script line with each `**Pronounce:**` entry swapped in, longest first.
    The script itself stays as written (a name like "Bed_12" stays on screen; without an entry the voice reads "Bed underscore 12"). Pure."""
    if not lexicon:
        return text
    pat = "|".join(re.escape(k) for k in sorted(lexicon, key=len, reverse=True))  # one pass: entries never chain
    return re.sub(pat, lambda m: lexicon[m[0]], text)


def parse_script(path: Path) -> list[dict]:
    """The lines of SCRIPT.md. A header line `**Pronounce:** Bed_12 = Bed twelve` (any number, before the
    first line) sets how a written form is spoken: `say` is what TTS and verify use; `text` stays the script's.
    `**Verbatim:** yes` (quoted sources) makes verify keep contractions as written."""
    lines, cur, lexicon, verbatim = [], None, {}, False
    for raw in path.read_text().splitlines():
        if cur is None and re.match(r"\*\*Verbatim:\*\*\s*yes\b", raw, re.I):
            verbatim = True
            continue
        if cur is None and (p := re.match(r"\*\*Pronounce:\*\*\s*(.+?)\s*=\s*(.+?)\s*$", raw)):
            lexicon[p[1]] = p[2]
            continue
        m = re.match(r"## Line (\d+) — (.+?) \(Frame (\d+)\)", raw)
        if m:
            cur = {"n": int(m[1]), "label": m[2], "frame": int(m[3]), "text": ""}
            lines.append(cur)
        elif cur and (f := re.match(r"\*\*File:\*\* vo/([\w-]+)\.wav", raw)):
            cur["id"] = f[1]
        elif cur and (f := re.match(r"\*\*Pace:\*\* ([\d.]+)", raw)):
            cur["pace"] = float(f[1])
        elif cur and raw.startswith("    ") and raw.strip():
            cur["text"] = (cur["text"] + " " + raw.strip()).strip()
    for ln in lines:
        ln.setdefault("id", f"s{ln['n']:02d}")
        if not ln["text"]:
            sys.exit(f"SCRIPT.md line {ln['n']} has no indented spoken text")
        ln["say"], ln["verbatim"] = spoken(ln["text"], lexicon), verbatim
    return lines


def set_pace(script: Path, vo_id: str, pace: float) -> None:
    """Write (or replace) `**Pace:** x` under the line's `**File:**` in SCRIPT.md."""
    out, lines, i = [], script.read_text().splitlines(), 0
    while i < len(lines):
        out.append(lines[i])
        if re.match(rf"\*\*File:\*\* vo/{re.escape(vo_id)}\.wav", lines[i]):
            if i + 1 < len(lines) and lines[i + 1].startswith("**Pace:**"):
                i += 1
            out.append(f"**Pace:** {pace}")
        i += 1
    script.write_text("\n".join(out) + "\n")


def duration(wav: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)],
                         capture_output=True, text=True, check=True).stdout
    return round(float(out.strip()), 3)


def sarvam(text: str, speaker: str, pace: float, out: Path, key: str) -> None:
    from sarvamai import SarvamAI
    r = SarvamAI(api_subscription_key=key).text_to_speech.convert(
        text=text, language_code="en-IN", speaker=speaker, model=MODEL, pace=pace,
        speech_sample_rate=24000, output_audio_codec="wav")
    out.write_bytes(b"".join(base64.b64decode(a) for a in r.audios))


def kokoro(text: str, out: Path) -> None:
    subprocess.run(hf.cmd("tts", text, "-o", out), check=True, capture_output=True, env=hf.env())


def words(t: str, verbatim: bool = False) -> list[str]:
    """Normalised word tokens: lower case, contractions expanded, UK→US spelling, number words→digits. `verbatim`
    keeps contractions as written: a quoted "didn't" read as "did not" is a real difference."""
    t = t.lower().replace("’", "'").replace("per cent", "percent")
    for k, v in ({} if verbatim else CONTRACTIONS).items():
        t = re.sub(rf"\b{re.escape(k)}\b", v, t)
    t = re.sub(r"(\w)'s\b", r"\1", t)  # possessive: the STT often drops it ("assistant's steps" → "assistant steps")
    out, tens = [], False  # tens: the previous token was a tens word ("eighty"), so a unit word joins it
    for w in re.findall(r"[a-z0-9]+", t):
        w = UK_US.get(w, w)
        if tens and w in NUMBERS and 1 <= int(NUMBERS[w]) <= 9:  # "eighty-five" / "eighty five" → "85"
            out[-1], tens = str(int(out[-1]) + int(NUMBERS[w])), False
            continue
        tens = w in TENS
        out.append(TENS.get(w) or NUMBERS.get(w, w))
    return out


def compare(script: str, heard: str, verbatim: bool = False) -> tuple[list, list, float]:
    """(real differences, known STT differences, ratio). A difference that vanishes without spaces ("p i b")
    is dropped. `verbatim`: contractions must match as written."""
    a, b = words(script, verbatim), words(heard, verbatim)
    sm = difflib.SequenceMatcher(None, a, b)
    real, known = [], []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        x, y = " ".join(a[i1:i2]), " ".join(b[j1:j2])
        if op == "equal" or x.replace(" ", "") == y.replace(" ", ""):
            continue
        (known if (x, y) in KNOWN_STT else real).append((x, y))
    return real, known, round(sm.ratio(), 3)


def transcribe(client, wav: Path) -> str:
    for mode in ("transcribe", "translit"):
        with open(wav, "rb") as f:
            heard = client.speech_to_text.transcribe(file=f, model="saaras:v3", mode=mode, language_code="en-IN").transcript
        if re.search(r"[A-Za-z]", heard):
            return heard
    return heard


def verify_line(client, ln: dict, vo: Path) -> dict:
    heard = transcribe(client, vo / f"{ln['id']}.wav")
    real, known, ratio = compare(ln["say"], heard, ln.get("verbatim", False))
    status = "check" if real else ("stt" if known else "ok")
    return {"id": ln["id"], "status": status, "match": ratio, "heard": heard, "diff": real, "stt": known}


def fmt(r: dict) -> str:
    bits = [f"'{x}' → '{y}'" for x, y in r["diff"]] + [f"'{x}' → '{y}' (stt)" for x, y in r["stt"]]
    return f"{r['id']}  {r['status']:5}  " + ("; ".join(bits) or "")


def verify(lines: list[dict], vo: Path, key: str, only: set) -> list[dict]:
    from sarvamai import SarvamAI
    client = SarvamAI(api_subscription_key=key)
    old = {r["id"]: r for r in json.loads((vo / "verify.json").read_text())} if (vo / "verify.json").exists() else {}
    for ln in lines:
        if only and ln["id"] not in only and ln["id"] in old:
            continue
        old[ln["id"]] = verify_line(client, ln, vo)
    report = [old[ln["id"]] for ln in lines if ln["id"] in old]
    (vo / "verify.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    for r in report:
        if not only or r["id"] in only:
            print(fmt(r))
    return report


def timings(lines: list[dict], vo: Path, engine: str, speaker: str, pace: float) -> None:
    rows = []
    for ln in lines:
        w = vo / f"{ln['id']}.wav"
        if not w.exists():
            continue
        d, n = duration(w), len(ln["text"].split())
        rows.append({"id": ln["id"], "frame": ln["frame"], "label": ln["label"], "text": ln["text"],
                     "words": n, "audio": d, "wpm": round(n / d * 60, 1)})
    (vo / "timings.json").write_text(json.dumps({"engine": engine, "model": {"sarvam": MODEL, "recorded": ""}.get(engine, "kokoro"),
        "speaker": speaker, "pace": pace, "breath": BREATH, "lines": rows}, indent=2))
    for r in rows:
        print(f"{r['id']}  {r['audio']:6.2f}s  {r['wpm']:6.1f} wpm  {r['label']}")
    print(f"total speech {sum(r['audio'] for r in rows):.1f}s over {len(rows)} lines")


def auto(proj: Path, lines: list[dict], key: str, speaker: str, pace: float, only: set, tries: int) -> None:
    from sarvamai import SarvamAI
    client, vo, script = SarvamAI(api_subscription_key=key), proj / "vo", proj / "SCRIPT.md"
    takes = vo / "takes"
    takes.mkdir(exist_ok=True)
    results = {}
    for ln in [l for l in lines if not only or l["id"] in only]:
        best = None
        for attempt in range(1, tries + 1):
            ln_pace = ln.get("pace", pace)
            wav = vo / f"{ln['id']}.wav"
            sarvam(ln["say"], speaker, ln_pace, wav, key)
            wpm = len(ln["say"].split()) / duration(wav) * 60
            if wpm > MAX_WPM:  # too fast: slow this line down, keep the step in SCRIPT.md, and redo
                slower = next((p for p in PACE_STEPS if p < ln_pace), None)
                if slower:
                    set_pace(script, ln["id"], slower)
                    ln["pace"] = slower
                    print(f"{ln['id']}  {wpm:.0f} wpm > {MAX_WPM}: pace {ln_pace} → {slower}")
                    sarvam(ln["say"], speaker, slower, wav, key)
            r = verify_line(client, ln, vo)
            shutil.copy2(wav, takes / f"{ln['id']}-{attempt}.wav")
            score = (len(r["diff"]), len(r["stt"]))
            if best is None or score < best[0]:
                best = (score, attempt, r)
            if r["status"] != "check":
                break
        score, attempt, r = best
        shutil.copy2(takes / f"{ln['id']}-{attempt}.wav", vo / f"{ln['id']}.wav")
        results[ln["id"]] = r
        print(fmt(r) + (f"  (take {attempt} of {tries})" if attempt > 1 or r["status"] == "check" else ""))
    old = {r["id"]: r for r in json.loads((vo / "verify.json").read_text())} if (vo / "verify.json").exists() else {}
    old.update(results)
    (vo / "verify.json").write_text(json.dumps([old[l["id"]] for l in lines if l["id"] in old], indent=2,
                                               ensure_ascii=False))
    left = [r for r in old.values() if r["status"] == "check"]
    print("verify: " + ("all clean" if not left else "listen to " + ", ".join(fmt(r).strip() for r in left)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--speaker", default=None)
    ap.add_argument("--pace", type=float, default=None)
    ap.add_argument("--only", default="")
    ap.add_argument("--kokoro", action="store_true")
    ap.add_argument("--recorded", action="store_true", help="measure the clips already in vo/; generate nothing")
    ap.add_argument("--audition", default="")
    ap.add_argument("--line", type=int, default=1)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--tries", type=int, default=3)
    ap.add_argument("--words", action="store_true", help="time the script's words from local STT (words.py)")
    ap.add_argument("--stt-model", default="small", choices=["tiny", "base", "small", "medium"])
    a = ap.parse_args()

    proj = Path(a.project).resolve()
    if a.words:  # measured word timings → vo/words.json; needs no Sarvam key and writes nothing else
        import words as word_timing  # lazy: this module's own words() is the verify normaliser
        try:
            sys.exit(word_timing.run(proj, set(filter(None, a.only.split(","))), a.stt_model))
        except word_timing.WordsError as e:
            sys.exit(f"words: {e}")
    vo = proj / "vo"
    vo.mkdir(exist_ok=True)
    lines = parse_script(proj / "SCRIPT.md")
    if a.recorded:
        missing = [ln["id"] for ln in lines if not (vo / f"{ln['id']}.wav").exists()]
        if missing:
            sys.exit(f"--recorded: no clip for {', '.join(missing)}\n  fix: save each line as vo/<id>.wav")
        timings(lines, vo, "recorded", "", 1.0)
        return
    key = None if a.kokoro else load_key()
    engine = "sarvam" if key else "kokoro"
    only = set(filter(None, a.only.split(",")))
    print(f"engine: {engine}" + (" (SARVAM_API_KEY present)" if key else " (no Sarvam key or --kokoro)"))

    voice_file = vo / "voice.json"
    voice = json.loads(voice_file.read_text()) if voice_file.exists() else {}
    speaker = a.speaker or voice.get("speaker") or "shubh"
    pace = a.pace if a.pace is not None else voice.get("pace", 1.0)

    if a.verify:
        if not key:
            sys.exit("--verify needs SARVAM_API_KEY")
        verify(lines, vo, key, only)
        return
    if a.audition:
        (vo / "audition").mkdir(exist_ok=True)
        text = next(l for l in lines if l["n"] == a.line)["text"]
        for sp in a.audition.split(","):
            w = vo / "audition" / f"{sp}.wav"
            sarvam(text, sp, pace, w, key) if key else kokoro(text, w)
            print(f"{sp:10} {duration(w):6.2f}s  {len(text.split()) / duration(w) * 60:5.0f} wpm")
        return

    voice_file.write_text(json.dumps({"engine": engine, "model": MODEL if key else "kokoro",
                                      "speaker": speaker, "pace": pace}, indent=2))
    for ln in lines:
        (vo / f"{ln['id']}.txt").write_text(ln["text"] + "\n")
    if a.auto and key:
        auto(proj, lines, key, speaker, pace, only, a.tries)
    else:
        for ln in lines:
            if not only or ln["id"] in only:
                w = vo / f"{ln['id']}.wav"
                sarvam(ln["say"], speaker, ln.get("pace", pace), w, key) if key else kokoro(ln["say"], w)
    timings(parse_script(proj / "SCRIPT.md"), vo, engine, speaker, pace)


if __name__ == "__main__":
    main()
