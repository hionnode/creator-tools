"""Finish an explainer render: loudness to −14 LUFS, then captions burned in LAST.

    python3 $ENGINE/finish.py <project> --in renders/raw.mp4 --out preview.mp4 [--final]

1. Captions (`captions.ass`, kept for inspection) from timeline.json: each voice line is split at clause
   punctuation into chunks of at most ~70 characters (two lines max at 46 px), timed from the clip's measured
   speech (silencedetect) by character position, so a chunk appears when its first word is spoken. A scene with
   `"captions": false` in scenes.json is skipped (e.g. the end card, whose lines are already on screen).
2. Loudness: two-pass ffmpeg loudnorm to I −14 LUFS, TP −2 dBTP, LRA 11, on the render's own mix (voice + SFX), then a
   4× oversampled limiter at −2 dBTP. The AAC encode adds peak (measured: −1.00 dBTP before, −0.89 after), so the
   master sits 1 dB under the −1 dBTP delivery ceiling that `xv qc` checks on the encoded file.
3. Burn: libass with IBM Plex Sans SemiBold from kit/fonts/ttf, paper-coloured text on an ink box, bottom centre,
   inside the 80 px safe margins. --final encodes at CRF 16 / slow, otherwise CRF 22 / veryfast (draft).
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assemble import phrase_times, speech_segments  # noqa: E402

MAX_CHARS = 70
# "SmBld" is the name IBM gives the SemiBold cut inside the font file; libass looks fonts up by that name
ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,IBM Plex Sans SmBld,46,&H00EBF1F3,&H00EBF1F3,&H26171A1B,&H26171A1B,0,0,0,0,100,100,0,0,3,14,0,2,300,300,64,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ts(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def chunks(text: str) -> list[tuple[int, str]]:
    """(char offset, chunk) pieces. Each sentence is one caption if it fits MAX_CHARS; a longer one splits into
    near-equal parts, cutting at the clause mark (, : ;) nearest each ideal point, else at the nearest space."""
    out: list[tuple[int, str]] = []
    for m in re.finditer(r"[^.?!]+[.?!]*", text):
        sent, off = m.group(), m.start()
        lead = len(sent) - len(sent.lstrip())
        sent, off = sent.strip(), off + lead
        if not sent:
            continue
        n = -(-len(sent) // MAX_CHARS)
        cuts, start = [], 0
        for k in range(1, n):
            ideal = round(len(sent) * k / n)
            ok = lambda i: start < i < len(sent) - 8
            strong = [i + 1 for i, ch in enumerate(sent) if ch in ":;" and ok(i + 1)]
            # a clause comma is followed by a space; "87,000" is one number (a caption once split "87," / "000")
            commas = [i + 1 for i, ch in enumerate(sent) if ch == "," and sent[i + 1:i + 2] == " " and ok(i + 1)]
            spaces = [i for i, ch in enumerate(sent) if ch == " " and ok(i)]
            near = ([c for c in strong if abs(c - ideal) <= 24] or [c for c in commas if abs(c - ideal) <= 18]
                    or spaces)
            cut = min(near, key=lambda c: abs(c - ideal))
            cuts.append(cut)
            start = cut
        prev = 0
        for c in cuts + [len(sent)]:
            piece = sent[prev:c]
            out.append((off + prev + len(piece) - len(piece.lstrip()), piece.strip()))
            prev = c
    return out


def build_captions(proj: Path) -> Path:
    tl = json.loads((proj / "timeline.json").read_text())
    skip = {s["id"] for s in json.loads((proj / "scenes.json").read_text()) if s.get("captions") is False}
    lines, events = [ASS_HEAD], []
    words_doc = None
    if (proj / "vo" / "words.json").exists():
        import words as W
        words_doc = W.load_words(proj)  # fails loudly on a stale take: re-run ./xv words NN
    for sc in tl["scenes"]:
        if not sc.get("vo") or sc["id"] in skip:
            continue
        if words_doc is not None:  # measured word starts (words.py); the script's words, timed by STT
            import words as W
            ws = W.line_words(words_doc, Path(sc["vo"]).stem, sc["text"])["words"]
            at, voice_end = {w["at"]: w["start"] for w in ws}, ws[-1]["end"]
        else:
            segs = speech_segments(proj / sc["vo"])
            at, voice_end = phrase_times(sc["text"], segs), segs[-1][1]
        keys = sorted(at)
        def when(i: int) -> float:
            k = max([x for x in keys if x <= i] or [keys[0]])
            return sc["vo_start"] + at[k]
        cs = chunks(sc["text"])
        end_of_voice = sc["vo_start"] + voice_end + 0.25
        for j, (off, c) in enumerate(cs):
            start = when(off)
            end = when(cs[j + 1][0]) - 0.04 if j + 1 < len(cs) else end_of_voice
            events.append((start, end, c))
    fade = caption_fade_ms(proj)
    tag = f"{{\\fad({fade},{fade})}}" if fade else ""  # in and out: a box that vanishes is a pop too
    lines += [f"Dialogue: 0,{ts(a)},{ts(b)},Cap,,0,0,0,,{tag}{c}\n" for a, b, c in caption_times(events)]
    out = proj / "captions.ass"
    out.write_text("".join(lines))
    return out


def caption_fade_ms(proj: Path) -> int:
    """A per-project caption fade (in and out) from `finish.json` ({"schema_version": 1, "caption_fade_ms": 80}); 0
    without it. A caption box that ends and another that starts 0.05 s later change the frame at once, which `xv qc`
    reads as a one-frame pop; a short libass fade on both ends spreads it over
    a few frames. A fade-in alone did not remove it (measured). Fails loudly on a bad value."""
    f = proj / "finish.json"
    if not f.exists():
        return 0
    v = json.loads(f.read_text()).get("caption_fade_ms", 0)
    if not isinstance(v, int) or not 0 <= v <= 500:
        sys.exit(f"{f}: caption_fade_ms must be a whole number of ms in 0–500 (got {v!r}); e.g. 80")
    return v


def caption_times(events: list[tuple[float, float, str]], min_dur: float = 0.8,
                  gap: float = 0.05) -> list[tuple[float, float, str]]:
    """Final caption times, in start order: each lasts at least `min_dur` when there is room, and always ends `gap`
    before the next one starts. (The 0.8 s minimum used to run over the next caption by 0.02–0.19 s, and
    libass stacked the two boxes.) Pure."""
    ev = sorted(events, key=lambda e: e[0])
    out = []
    for i, (a, b, c) in enumerate(ev):
        end = max(b, a + min_dur)
        if i + 1 < len(ev):
            end = min(end, ev[i + 1][0] - gap)
        out.append((a, max(end, a + 0.01), c))
    return out


TP_MASTER = -2.0  # dBTP before the AAC encode; delivery ceiling (xv qc) is −1
LIMITER = f"aresample=192000,alimiter=limit={10 ** (TP_MASTER / 20):.4f}:attack=5:release=50:level=disabled,aresample=48000"


def loudnorm_params(src: Path) -> dict:
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(src), "-af", f"loudnorm=I=-14:TP={TP_MASTER:g}:LRA=11:print_format=json",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    return json.loads(err[err.rindex("{"):err.rindex("}") + 1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args()
    proj = Path(a.project).resolve()
    src, out = (proj / a.src).resolve(), (proj / a.out).resolve()
    ass = build_captions(proj)
    m = loudnorm_params(src)
    af = (f"loudnorm=I=-14:TP={TP_MASTER:g}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,{LIMITER}")
    fonts = proj / "kit" / "fonts" / "ttf"
    vf = f"subtitles={ass.name}:fontsdir={fonts}"
    crf, preset = ("16", "slow") if a.final else ("22", "veryfast")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vf", vf, "-af", af,
                    "-c:v", "libx264", "-crf", crf, "-preset", preset, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-ar", "48000", "-movflags", "+faststart", str(out)], check=True, cwd=proj)
    check = loudnorm_params(out)
    print(f"{out.name}: {check['input_i']} LUFS integrated, {check['input_tp']} dBTP; captions {ass.name}")


if __name__ == "__main__":
    main()
