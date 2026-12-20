"""xv — the explainer-video pipeline in one command. Run it from a project folder, not from the engine.

A project declares itself with an `.xv.toml` at its root (series folder, design folder), see
example/.xv.toml, and calls the engine through its `./xv` wrapper (example/xv).
xv finds the nearest `.xv.toml` above the current directory; --series / --design override it.

    ./xv new 07                  # scaffold a project from Prompt 07 (script, sequence skeleton, scenes.json, maps)
    ./xv map 07                  # (re)map the project's screens; `map 07 --stale` lists changed ones
    ./xv voice 07 [--recorded]   # voice-over: generate → pace → verify → retry → timings → word times (vo.py, timeline.py, words.py)
    ./xv words 07 [--only s01]   # measured word times for the voice lines (local STT; vo/words.json)
    ./xv review 07 [08 …]        # review page (one project) or one combined page (several / --all)
    ./xv review 07 --render      # the rendered video: notes at timestamps (M), loop (Space), frame step, beat strip
    ./xv variants 07 s03 --eases "power3.out,expo.out" [--window 1-4]   # one beat with other eases, side by side
    ./xv feedback pasted.txt     # split the owner's pasted "Copy feedback" text into per-video FEEDBACK.md
    ./xv shots 07 s03-pin 0.5,3,6    # build one scene and save a contact sheet of it
    ./xv build 07 [08 …]         # lint fragments → assemble → hyperframes check (records .check.json)
    ./xv render 07 [08 …] [--draft]  # render + finish, queued behind any render already running
    ./xv render 07 --scene s03 | --range 24-35   # just those scenes, draft, no finish (partial.py)
    ./xv sheet 07                # contact sheet of final.mp4 (or preview.mp4) for a quick look
    ./xv mix solve|apply|audibility 07   # sound-effect levels in each sound's band; audibility grade (mix.py)
    ./xv audit 07                # timeline hygiene before rendering: conflicts, overruns, mid-cut, dead beats
    ./xv golden record|check 07  # element states at fixed times, diffed after a change (goldens.py)
    ./xv curves 07 s03           # per-frame property curves + speed spikes → review/curves-s03.*
    ./xv probe 07 s03 --times 0,1.5   # element states and tweens as JSON (the primitive under audit/golden/curves)
    ./xv qc 07 [--genre explainer] [--determinism]   # measured checks on the render (qc.py)
    ./xv status [--all]          # one table: what stage every video is at
    ./xv issues                  # collect the design-screen issues from every notes.md
    ./xv kit-demo [--check|--record]   # build + shoot the kit's demo; --check diffs element states against kit/demo/goldens.json
    ./xv sfx-screen [files…] [--role ui|transition|impact]   # screen sound effects by role (sfxscreen.py)
    ./xv invariants 07 [--structure]   # the project's structure as plain-language violations (invariants.py)
    ./xv migrate check|apply 07  # versioned upgrades of the project's JSON and renamed names (migrate.py)
    ./xv assets 07               # media files' real type from their bytes vs their extension (assets.py)
    ./xv bisect SNAP SNAP …      # first kit snapshot (commit, folder, tarball) where kit-demo --check fails

A video is named by its number ("07"), its folder name ("07-watering-plan") or a path. Series and design come from
`.xv.toml` (paths relative to it). Stdlib only; the steps it calls need what their own tools need (see README.md).

Profiles: `[profiles.<name>]` in `.xv.toml` overrides any top-level key (series, design, runs, speaker …);
`./xv --profile tests build 01`. `runs = "<dir>"` turns on the run log: every command on a video appends one line to
`<runs>/<series>-<video>/log.jsonl`, keeps its full output in `steps/<seq>-<cmd>/output.txt` and copies the tool
outputs that changed (JSON, notes, sheets) next to it, so a run can be compared with the next one (runlog.py).
The HyperFrames CLI is pinned and kept quiet (no telemetry, update check, auto-install or skills sync) in hf.py.
"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

import tomllib

import runlog

HERE = Path(__file__).resolve().parent  # the engine folder
DEMO_DESIGN = HERE / "example" / "design"  # the screens the kit demo is built on
sys.path.insert(0, str(HERE))
import hf  # noqa: E402

hf.apply_to_process()  # no telemetry, update check, auto-install or skills sync in anything xv starts


def find_root(start: Path) -> tuple[Path, dict]:
    """The project using the engine: the nearest folder at or above `start` with an .xv.toml."""
    for d in [start, *start.parents]:
        f = d / ".xv.toml"
        if f.exists():
            return d, tomllib.loads(f.read_text())
    return start, {}


REPO, CFG = find_root(Path.cwd().resolve())  # REPO = the calling project's root (paths print relative to it)


# ---------------------------------------------------------------- paths
def series_dir(a) -> Path:
    s = a.series or CFG.get("series")
    if not s:
        sys.exit("no series: run xv inside a project with an .xv.toml (series = \"videos\"), or pass --series")
    return (REPO / s).resolve()


def design_dir(a) -> Path:
    d = a.design or CFG.get("design")
    if not d:
        sys.exit("no design folder: set design = \"…\" in .xv.toml, or pass --design")
    return (REPO / d).resolve()


def project(a, name: str) -> Path:
    s = series_dir(a)
    if (Path(name) / "STORYBOARD.md").exists() or (Path(name) / "index.html").exists():
        return Path(name).resolve()
    if not s.is_dir():
        sys.exit(f"no series folder {s}\n  fix: create it, or set series = \"…\" in .xv.toml (or pass --series)")
    names = sorted(p.name for p in s.iterdir() if p.is_dir())
    hits = [n for n in names if n == name or n.startswith(f"{name}-")]
    if not hits:  # a typo gets a suggestion and the way to list what exists
        import difflib
        near = difflib.get_close_matches(name, names, n=3, cutoff=0.5)
        sys.exit(f"no project '{name}' in {s}\n  " + (f"did you mean {', '.join(near)}?" if near else
                 f"projects: {', '.join(names[:12]) or 'none yet'}") + "\n  fix: name it by number (07), folder name or path")
    return s / hits[0]


def projects(a, names: list[str]) -> list[Path]:
    if not names or names == ["--all"] or getattr(a, "all", False):
        s = series_dir(a)
        return sorted(p for p in s.iterdir() if p.is_dir() and re.match(r"\d\d-", p.name)) if s.exists() else []
    return [project(a, n) for n in names]


def run(cmd: list, cwd: Path = REPO, check: bool = True, quiet: bool = False) -> subprocess.CompletedProcess:
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=quiet, text=True)
    if check and r.returncode:
        sys.exit(f"failed: {' '.join(map(str, cmd))}\n{(r.stdout or '')[-800:]}{(r.stderr or '')[-800:]}")
    return r


# ---------------------------------------------------------------- new: scaffold from the prompt
def parse_prompt(md: str, num: str) -> dict:
    """One video's prompt from motion-prompts.md: title, VIDEO id, key message, rules, scenes (screens, VO,
    motion), the end card's "Next", and the next prompt's title."""
    heads = list(re.finditer(r"^#{2,3} Prompt (\d\d) · (.+)$", md, re.M))
    i = next((k for k, h in enumerate(heads) if h[1] == num), None)
    if i is None:
        sys.exit(f"Prompt {num} not found")
    end = heads[i + 1].start() if i + 1 < len(heads) else len(md)
    block, title = md[heads[i].end():end], re.sub(r"\s*\(≈[^)]*\)\s*$", "", heads[i][2]).strip()
    nxt = re.sub(r"\s*\(≈[^)]*\)\s*$", "", heads[i + 1][2]).strip() if i + 1 < len(heads) else ""
    video = re.search(r"VIDEO:\s*([\w-]+)", block)
    msg = re.search(r"KEY MESSAGE:\s*(.+)", block) or re.search(r"STORY THREAD:\s*(.+)", block)
    rules = re.findall(r"HARD RULE:\s*(.+)", block)
    length = re.search(r"\(≈([^)]*)\)", heads[i][2])
    scenes = []
    # item heads: "1. **`s07-1.html` · 0:00–0:25**" or "**Scene 03 · 0:40–1:00 · `Radar.html`**"
    for m in re.finditer(r"^(?:\d+\.\s+)?\*\*(.*?`[\w.-]+\.html`.*?)\*\*\s*$", block, re.M):
        head = m[1]
        body_end = block.find("\n**", m.end())
        nxt_item = re.search(r"^(?:\d+\.\s+\*\*|\*\*)", block[m.end():], re.M)
        body = block[m.end(): m.end() + nxt_item.start()] if nxt_item else block[m.end():]
        vo = re.search(r'VO:\s*"(.+?)"\s*$', body, re.M)
        motion = re.search(r"Motion:\s*(.+)", body)
        scenes.append({"screens": [s[:-5] for s in re.findall(r"`([\w.-]+\.html)`", head)],
                       "time": (re.search(r"\d+:\d\d–\d+:\d\d", head) or [""])[0],
                       "label": (re.search(r"·\s*([A-Za-z][^·`]*?)\s*·", head) or [None, ""])[1].strip(),
                       "vo": vo[1] if vo else "", "motion": motion[1].strip() if motion else ""})
    nx = re.search(r'Next:\s*([^"”…<]+)["”]', block)
    nxt_text = nx[1].strip() if nx else (nxt or "back to the overview")
    return {"num": num, "title": title, "id": video[1] if video else f"{num}-{slug(title)}",
            "message": msg[1].strip() if msg else "", "rules": rules, "length": length[1] if length else "",
            "scenes": scenes, "next": nxt_text, "next_title": nxt}


STOP = set("a an the and or but so of to in on at by for with from as is are was be it its this that these those "
           "your you we our their his her every each when then there here what which who how why not no one".split())


def scene_slug(sc: dict) -> str:
    """A readable scene id from the voice line's first two content words ("packaging-picked")."""
    ws = [w for w in re.findall(r"[a-z]+", sc["vo"].lower()) if w not in STOP and len(w) > 2][:2]
    return "-".join(ws) or slug(sc["screens"][0])


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:32]


def cmd_new(a) -> None:
    p = parse_prompt((design_dir(a) / "motion-prompts.md").read_text(), a.num.zfill(2))
    if not p["scenes"]:
        sys.exit("no scenes parsed from the prompt")
    proj = series_dir(a) / p["id"]
    if proj.exists() and (proj / "SCRIPT.md").exists() and not a.force:
        sys.exit(f"{proj} already has a SCRIPT.md (use --force to overwrite the scaffold)")
    series_dir(a).mkdir(parents=True, exist_ok=True)
    if not (proj / "hyperframes.json").exists():
        run([*hf.cmd("init"), proj, "--non-interactive", "--example=blank",
             "--skill=general-video"], quiet=True)
    ids = [f"s{k + 1:02d}-{scene_slug(sc)}" for k, sc in enumerate(p["scenes"])]
    kicker = f"SECTION {p['num']}" if p["num"] != "00" else "OVERVIEW"
    today = time.strftime("%Y-%m-%d")
    # per-project settings from .xv.toml (neutral defaults; the engine is generic)
    audience, angle = CFG.get("audience", "the viewer"), CFG.get("angle", "explainer")
    speaker, mark, sub = CFG.get("speaker", "shubh"), CFG.get("end_mark", ""), CFG.get("end_sub", "")
    endargs = f'next: "{p["next"]}"' + (f', mark: "{mark}"' if mark else "") + (f', sub: "{sub}"' if sub else "")
    (proj / "BRIEF.md").write_text(f"""---
workflow: general-video
flow: companion
storyboard: yes
message: "{p['message']}"
destination: internal-team
aspect: 1920x1080
language: en
audience: "{audience}"
length: follows the voice-over (prompt ≈{p['length']})
angle: {angle}
---

## Intent

{p['title']}: section video from Prompt {p['num']} of `motion-prompts.md`, built from the product's own screens.

## Customizations

- VO: Sarvam bulbul:v3, speaker {speaker}, pace 1.0 (a line over 225 wpm gets its own `**Pace:**`).
- Speak to the viewer: their own tasks are "you"; other people stay named.

## Notes

- Placeholders stay bracketed; never invent names, figures or outcomes; never show the product writing the user's words.
{''.join(f'- Prompt rule: {r}{chr(10)}' for r in p['rules'])}""")
    script = [f"# SCRIPT — {p['id']}", "", f"**Voice:** Sarvam bulbul:v3 · en-IN · {speaker} (vo/voice.json)",
              "**Voice settings:** pace 1.0 · 24 kHz WAV",
              "**Voice direction:** Calm, warm, unhurried. Speak to the viewer: their tasks are \"you\".",
              "", f"Source: `motion-prompts.md` Prompt {p['num']}. Mark every line reworded from the prompt with "
              "`**Changed from prompt:** \"<original>\"`.", "", "---", ""]
    for k, (sc, sid) in enumerate(zip(p["scenes"], ids)):
        label = sc["label"] or sc["screens"][0]
        script += [f"## Line {k + 1} — {label} (Frame {k + 2})", "", f"**File:** vo/s{k + 1:02d}.wav",
                   "**Delivery:** —", "", f"    {sc['vo']}", ""]
    (proj / "SCRIPT.md").write_text("\n".join(script))
    scenes = [{"id": "card-title", "fixed": 1.8}] + [{"id": sid, "vo": f"s{k + 1:02d}"} for k, sid in enumerate(ids)] \
        + [{"id": "end-card", "fixed": 3.0}]
    (proj / "scenes.json").write_text(json.dumps(scenes, indent=2) + "\n")
    sb = ["---", "format: 1920x1080", f"duration: ≈{p['length']}", f'message: "{p["message"]}"',
          "arc: Chapter card → the prompt's scenes → end card", f"audience: {audience}", "mode: collaborative", "---",
          "", f"# Sequence — {p['id']}", "",
          "Screen pixels are the 1440×900 design file (see `.map/*.json`). Beats land on `SAY(\"phrase\")`; the times in",
          "the tables are guides. Transitions: the sidebar zoom only where screens have different sidebar items.", "",
          "## Frame 1 — Chapter card", "", "- src: compositions/card-title.html", "- duration: 1.8s",
          "- transition_in: cut", "- voiceover: —", "",
          f'`D.chapterCard(tl, DUR, {{kicker: "{kicker}", title: "{p["title"]}"}})`.', ""]
    for k, (sc, sid) in enumerate(zip(p["scenes"], ids)):
        sb += [f"## Frame {k + 2} — {sc['label'] or sc['screens'][0]}", "", f"- src: compositions/{sid}.html",
               f"- screens: {', '.join(sc['screens'])}", "- duration: (set by timeline.py)", "- transition_in: —",
               f'- voiceover: "{sc["vo"]}"', "", f"Prompt motion ({sc['time']}): {sc['motion']}", "",
               "| t | on screen | camera | sound |", "|---|---|---|---|", "| 0.0 | | ×1.0 | — |", ""]
    sb += [f"## Frame {len(ids) + 2} — End card", "", "- src: compositions/end-card.html", "- duration: 3.0s",
           "- transition_in: the last screen fades into paper", "- voiceover: —", "",
           f'`D.endCard(tl, DUR, {{{endargs}}})`.', ""]
    (proj / "STORYBOARD.md").write_text("\n".join(sb))
    (proj / "scenes").mkdir(exist_ok=True)
    (proj / "scenes" / "card-title.html").write_text(
        f'<!-- screens: none -->\n<script>\n  D.chapterCard(tl, DUR, {{ kicker: "{kicker}", title: "{p["title"]}" }});\n</script>\n')
    last = p["scenes"][-1]["screens"][-1]
    (proj / "scenes" / "end-card.html").write_text(
        f'<!-- screens: {last} -->\n<script>\n  // The last screen fades into paper, then the wordmark and "Next".\n'
        f'  D.endCard(tl, DUR, {{ {endargs} }});\n</script>\n')
    notes = proj / "notes.md"
    if not notes.exists():
        notes.write_text(f"# {p['id']} — log\n\n## {today} · scaffold\n\n- `xv new {p['num']}` from Prompt {p['num']}: "
                         f"{len(ids)} voiced scenes, end card \"Next: {p['next']}\".\n")
    screens = sorted({s for sc in p["scenes"] for s in sc["screens"]})
    run([sys.executable, HERE / "screen_map.py", design_dir(a) / "screens", proj / ".map", *screens], quiet=True)
    print(f"{proj.relative_to(REPO)}: {len(ids)} scenes, screens {', '.join(screens)}")
    print("next: look at .map/*.png, write the beat tables in STORYBOARD.md, apply the \"you\" rule in SCRIPT.md, "
          f"then `xv voice {p['num']}`")


# ---------------------------------------------------------------- map / voice / review / feedback
def screens_of(proj: Path) -> list[str]:
    names = set()
    for m in re.finditer(r"^- screens: (.+)$", (proj / "STORYBOARD.md").read_text(), re.M):
        names |= {s.strip() for s in m[1].split(",") if s.strip() and s.strip() != "none"}
    return sorted(names)


def cmd_map(a) -> None:
    for proj in projects(a, a.names):
        if a.stale:
            r = run([sys.executable, HERE / "screen_map.py", "--stale", design_dir(a) / "screens", proj / ".map"], quiet=True)
            print(f"{proj.name}: {r.stdout.strip()}")
        else:
            run([sys.executable, HERE / "screen_map.py", design_dir(a) / "screens", proj / ".map", *screens_of(proj)])


def cmd_voice(a) -> None:
    for proj in projects(a, a.names):
        extra = (["--only", a.only] if a.only else []) + (["--speaker", a.speaker] if a.speaker else [])
        if a.recorded:  # clips you recorded yourself, already in vo/: measure them, call no voice service
            run([sys.executable, HERE / "vo.py", proj, "--recorded"])
        else:
            run(["uv", "run", "--project", HERE, "--extra", "voice", "python", HERE / "vo.py", proj, "--auto", *extra])
        run([sys.executable, HERE / "timeline.py", proj])
        run([sys.executable, HERE / "words.py", proj, *(["--only", a.only] if a.only else [])])  # measured word times


def cmd_words(a) -> None:
    """Word-level timings of the owner's voice lines (local faster-whisper; words.py): vo/words.json."""
    for proj in projects(a, a.names):
        r = run([sys.executable, HERE / "words.py", proj, *(["--only", a.only] if a.only else []), "--model", a.model], check=False)
        if r.returncode:
            sys.exit(r.returncode)


def cmd_review(a) -> None:
    ps = projects(a, a.names)
    if a.render:  # the rendered video with timestamped notes, loop range, frame step, beat strip
        for p in ps:
            run([sys.executable, HERE / "review_render.py", p, "--open"])
        return
    if len(ps) == 1 and not a.all:
        run([sys.executable, HERE / "review.py", ps[0], "--open"])
    else:
        run([sys.executable, HERE / "review.py", series_dir(a), "--all", *[p.name for p in ps], "--open"])


def _pass(cmd: list) -> None:
    r = run(cmd, check=False)
    if r.returncode:
        sys.exit(r.returncode)


def cmd_audit(a) -> None:
    """Timeline hygiene before any render (audit.py): conflicts, overruns, mid-cut, dead beats, flashes."""
    for p in projects(a, a.names):
        _pass([sys.executable, HERE / "audit.py", p, "--genre", a.genre, *(["--dead-beat", a.dead_beat] if a.dead_beat else []),
               *sum((["--scene", x] for x in a.scene), []), *(["--geometry"] if a.geometry else []), "--settle", a.settle])


def cmd_golden(a) -> None:
    """Record or check element states at fixed times (goldens.py)."""
    _pass([sys.executable, HERE / "goldens.py", a.action, project(a, a.name), *sum((["--scene", x] for x in a.scene), []),
           *(["--histogram"] if a.histogram else [])])


def cmd_curves(a) -> None:
    """Per-frame property curves of one scene, with speed spikes (curves.py)."""
    _pass([sys.executable, HERE / "curves.py", project(a, a.name), a.scene, "--prop", a.prop,
           *sum((["--target", x] for x in a.target), [])])


def parse_times(text: str) -> list[float]:
    """--times "0,1.5,3" → [0.0, 1.5, 3.0]; anything else stops with the fix (no half-parsed lists)."""
    out = []
    for part in text.split(","):
        try:
            t = float(part)
        except ValueError:
            sys.exit(f"--times {text!r}: {part.strip()!r} is not a number of seconds\n  fix: e.g. --times 0,1.5,3")
        if t != t or t < 0 or t == float("inf"):
            sys.exit(f"--times {text!r}: {part.strip()} must be a finite time ≥ 0\n  fix: e.g. --times 0,1.5,3")
        out.append(t)
    return out


def cmd_probe(a) -> None:
    """Element states of one scene at given times, plus its tweens, as JSON (probe.py)."""
    parse_times(a.times)
    _pass([sys.executable, HERE / "probe.py", project(a, a.name), a.scene, "--times", a.times,
           *sum((["--target", x] for x in a.target), []), *(["--out", a.out] if a.out else []),
           *(["--geometry"] if a.geometry else []), "--settle", a.settle])


def cmd_mix(a) -> None:
    """Sound-effect levels (mix.py): solve per-cue gains in each sound's band, apply them to index.html,
    or grade audibility (pre-render, or --render final.mp4). Manual until the owner settles the target level."""
    extra = {"solve": (["--target", a.target] if a.target else []) + (["--floors", a.floors] if a.floors else []),
             "apply": ["--dry-run"] if a.dry_run else [],
             "audibility": ["--render", a.render] if a.render else []}[a.action]
    _pass([sys.executable, HERE / "mix.py", a.action, project(a, a.name), *extra])


def cmd_variants(a) -> None:
    """One beat of a scene with 2–3 eases side by side for the owner to pick (variants.py)."""
    extra = (["--window", a.window] if a.window else []) + (["--include-linear"] if a.include_linear else []) + \
            (["--no-authored"] if a.no_authored else []) + ["--fps", a.fps]
    r = run([sys.executable, HERE / "variants.py", project(a, a.name), a.scene, "--eases", a.eases, *extra], check=False)
    sys.exit(r.returncode)


def cmd_feedback(a) -> None:
    """Split pasted review text ("- <video> Frame N (title): OK|CHANGE — note") into <video>/FEEDBACK.md;
    batch decisions go to <series>/FEEDBACK.md. Prints the items to act on: every CHANGE, and every OK or note that
    carries text."""
    text = Path(a.file).read_text() if a.file != "-" else sys.stdin.read()
    per: dict[str, list[str]] = {}
    for line in text.splitlines():
        m = re.match(r"-\s+(?:(\d\d-[\w-]+)\s+)?(.+?):\s+(OK|CHANGE|note)\b\s*(?:—\s*(.*))?$", line.strip())
        if not m:
            continue
        key = m[1] or (a.project or "_series")
        per.setdefault(key, []).append(f"- {m[2]}: {m[3]}" + (f" — {m[4]}" if m[4] else ""))
    stamp = time.strftime("%Y-%m-%d %H:%M")
    import fingerprint as fpm  # notes stamped with a render fingerprint are checked against the current render
    stamped = fpm.stamps(text)
    for key in (k for k in per if k != "_series" and stamped):
        for w in fpm.check_feedback(text, fpm.fingerprint(project(a, key))):
            print(f"{key}: {w}")
    header = f"## Owner review {stamp}" + (f" · render {stamped[0]}" if stamped else "")
    changes = 0
    for key, items in per.items():
        dest = series_dir(a) / ("FEEDBACK.md" if key == "_series" else f"{project(a, key).name}/FEEDBACK.md")
        with dest.open("a") as f:
            f.write(f"\n{header}\n\n" + "\n".join(items) + "\n")
        # an OK that carries a note is work too ("OK — sources feed the second brain" changed a whole scene)
        todo = [i for i in items if ": CHANGE" in i or ": note" in i or " — " in i]
        changes += len(todo)
        print(f"{key}: {len(items)} items, {len(todo)} to act on" + "".join(f"\n    {t}" for t in todo))
    print(f"\n{changes} items to act on" + (" — all approved" if not changes else ""))


# ---------------------------------------------------------------- shots / lint / build / check
LINT = [
    (r"\btl\.set\([^;]*?,\s*0\s*\)", "error", "a tl.set at t = 0 does not render on frame 0: use D.init(tl, el, vars)"),
    (r"\bMath\.random\b|\bDate\.now\b|performance\.now", "error", "non-deterministic: no Math.random / clocks"),
    (r"repeat:\s*-1", "error", "repeat: -1 never ends: use a finite repeat"),
    (r"\b(margin(?:Top|Bottom|Left|Right)?|top|left|width|height)\s*:\s*[-\d\"'`]",
     "warn", "layout properties snap to whole pixels in a tween: animate x / y / scale instead (fine in CSS / D.add css)"),
    (r"\brotation[XYZ]?\s*:|rotate\(|skew", "warn", "never rotate or skew UI (a flip on a status chip is the only exception)"),
    (r"getBoundingClientRect|offsetWidth|offsetHeight", "warn", "DOM measuring at build time: use the .map boxes"),
    (r"\b(setTimeout|setInterval|requestAnimationFrame)\s*\(", "error",
     "runs on the page clock, not the timeline: the render seeks, so this never plays (put it on tl)"),
    (r"\.transition\s*\(|\bd3\.(timer|interval|timeout)\s*\(", "error",
     "d3 transitions and timers run on the page clock; the render seeks, so they never play: compute with d3, animate on tl"),
    (r"\brough\.(svg|canvas|generator)\s*\(", "warn",
     "raw rough.js is unseeded (Math.random): use D.rough(…, { seed }) so every render draws the same strokes"),
    (r"\bstrokeDashoffset\s*:\s*-?(?:0?\.\d+|[12](?:\.\d+)?)\b", "warn",
     "GSAP rounds a px strokeDashoffset to whole numbers: a pathLength-1 line jumps instead of drawing on. "
     "Add autoRound: false to the from and to vars (or use D.shape)"),
]
# Patterns anywhere in the scene file (its CSS too): motion the render cannot seek, and blurry text.
LINT_FILE = [
    (r"(?<![\w-])transition\s*:", "error", "a CSS transition fires on a state change and is never seeked: animate it on tl"),
    (r"@keyframes|(?<![\w-])animation(-name)?\s*:", "error",
     "CSS keyframe animation runs on its own clock inside a scene slot: animate it on tl (one runtime)"),
    (r"will-change", "warn", "will-change rasterises the layer: text blurs when the camera scales it"),
]


def lint_scene(proj: Path, sid: str, text: str) -> list[tuple[str, str]]:
    src = (proj / "scenes" / f"{sid}.html").read_text()
    script = (re.search(r"<script>(.*?)</script>", src, re.S) or [None, ""])[1]
    out = []
    for phrase in re.findall(r'SAY\("([^"]+)"\)', script):
        if phrase.lower() not in text.lower():
            out.append(("error", f'SAY("{phrase}") is not in the voice line (was the line reworded?)'))
    # a D.add wrapper's transform origin is its centre and D.count rewrites its target's text, so scaling
    # or counting the wrapper (not its .firstElementChild) grows from the middle or drops the styled child
    for name in set(re.findall(r"(?:const|let|var)\s+(\w+)\s*=\s*D\.add\(", script)):
        n = re.escape(name)
        for m in re.finditer(rf"D\.count\(\s*tl\s*,[^,]+,\s*{n}\s*,|tl\.(?:to|from|fromTo|set)\(\s*{n}\s*,[^;]*\bscale[XY]?\s*:", script):
            line = script[:m.start()].count("\n") + 1
            out.append(("warn", f"line {line}: {name} is a D.add wrapper (origin at its centre; D.count drops its child): "
                                f"scale or count {name}.firstElementChild"))
    for pat, level, msg in LINT_FILE:
        for m in re.finditer(pat, src):
            line = src[:m.start()].count("\n") + 1
            if (level, f"file line {line}: {msg}") not in out:
                out.append((level, f"file line {line}: {msg}"))
    for pat, level, msg in LINT:
        for m in re.finditer(pat, script):
            line = script[:m.start()].count("\n") + 1
            src_line = script.splitlines()[line - 1]
            if level == "warn" and pat.startswith(r"\b(margin") and not re.search(r"fromTo|\.to\(", src_line):
                continue
            if "rotat" in pat and (re.search(r"spin", src_line, re.I) or not re.search(r"rotation[XYZ]?\s*:\s*-?[1-9]", src_line)):
                continue  # spinners may turn (D.spin); `rotation: 0` resets nothing
            if "strokeDashoffset" in pat and "autoRound" in src_line:
                continue
            if (level, f"line {line}: {msg}") not in out:
                out.append((level, f"line {line}: {msg}"))
    return out


def lint(proj: Path) -> int:
    tl = {s["id"]: s for s in json.loads((proj / "timeline.json").read_text())["scenes"]}
    errors = 0
    if (proj / "vo" / "words.json").exists():  # SAY phrases checked against measured word times
        import beatlint
        import words as wordsmod
        try:
            for f in beatlint.lint_project(proj):
                print(f"  {f['scene']}: {f['level']}: {f['message']}")
                errors += f["level"] == "error"
        except wordsmod.WordsError as e:
            print(f"  words: error: {e}")
            errors += 1
    elif not silent(proj):
        print(f"  (no vo/words.json: SAY times are estimated from characters; run ./xv words {proj.name})")
    for sid, sc in tl.items():
        f = proj / "scenes" / f"{sid}.html"
        if not f.exists():
            print(f"  {sid}: missing scenes/{sid}.html")
            errors += 1
            continue
        for level, msg in lint_scene(proj, sid, sc.get("text", "")):
            print(f"  {sid}: {level}: {msg}")
            errors += level == "error"
    return errors


def cmd_shots(a) -> None:
    proj = project(a, a.name)
    for level, msg in lint_scene(proj, a.scene, next((s.get("text", "") for s in json.loads(
            (proj / "timeline.json").read_text())["scenes"] if s["id"] == a.scene), "")):
        print(f"{level}: {msg}")
    run([sys.executable, HERE / "assemble.py", proj, "--design", design_dir(a), "--only", a.scene, "--shots", a.times])


CAPTION_ZONE = "x0=0;y0=.82;x1=1;y1=1;severity=warning"  # the band finish.py burns captions into


def check(proj: Path) -> dict:
    """`hyperframes check` as JSON, with the caption band checked: on-screen text there is hidden by the captions."""
    r = run(hf.cmd("check", "--json", "--caption-zone", CAPTION_ZONE), cwd=proj, check=False, quiet=True)
    try:
        d = json.loads(r.stdout)
    except json.JSONDecodeError:
        sys.exit(f"{proj.name}: hyperframes check gave no JSON (exit {r.returncode}):\n{(r.stdout + r.stderr)[-800:]}")
    sections = {k: v for k, v in d.items() if isinstance(v, dict) and "findings" in v}
    caption = [f"{f.get('time', 0):.2f}s {f.get('selector', '')[-60:]}" for v in sections.values() for f in v["findings"]
               if "caption" in f.get("code", "")]
    res = {"schema_version": 2, "passed": bool(d.get("ok")), "hyperframes": d.get("_meta", {}).get("version"),
           "errors": sum(v.get("errorCount", 0) for v in sections.values()),
           "warnings": sum(v.get("warningCount", 0) for v in sections.values()), "caption_zone": caption,
           "when": time.time(),  # a record for `xv status` (fragments newer than this make the check stale)
           "summary": [f"{k}: {v.get('errorCount', 0)} errors, {v.get('warningCount', 0)} warnings"
                       for k, v in sections.items()]}
    (proj / ".check.json").write_text(json.dumps(res, indent=1))
    return res


def silent(proj: Path) -> bool:
    """A video whose scenes all have a fixed length: no voice-over, so nothing waits for `xv voice`."""
    try:
        scenes = json.loads((proj / "scenes.json").read_text())
        return bool(scenes) and all("fixed" in s for s in scenes)
    except (OSError, ValueError, TypeError):
        return False  # invariants.py reports what is wrong with the file


def cmd_build(a) -> None:
    bad = []
    for proj in projects(a, a.names):
        print(f"{proj.name}")
        if silent(proj):  # `xv voice` writes the timeline of a voiced video
            run([sys.executable, HERE / "timeline.py", proj], quiet=True)
        elif not (proj / "timeline.json").exists():
            bad.append(proj.name)
            print(f"  no timeline.json: run `xv voice {proj.name}` first (it records or measures the voice lines)")
            continue
        unmapped = [s for s in (screens_of(proj) if (proj / "STORYBOARD.md").exists() else [])
                    if not (proj / ".map" / f"{s}.json").exists()]
        if unmapped:  # a fresh copy of a project has no .map/ (it is generated)
            run([sys.executable, HERE / "screen_map.py", design_dir(a) / "screens", proj / ".map", *unmapped], quiet=True)
            print(f"  mapped {', '.join(unmapped)}")
        stale = run([sys.executable, HERE / "screen_map.py", "--stale", design_dir(a) / "screens", proj / ".map"],
                    quiet=True).stdout.strip()
        if stale and stale != "no stale screens":
            print(f"  warn: screens changed since mapped: {stale.replace(chr(10), ', ')} — run `xv map {proj.name}` "
                  "and re-check the affected scenes")
        if not invariants_ok(proj, derived=False):  # scenes.json, timeline.json and fragments agree
            bad.append(proj.name)
            print("  invariant violations: fix them before assembling")
            continue
        if lint(proj):
            bad.append(proj.name)
            print("  lint errors: fix them before assembling")
            continue
        run([sys.executable, HERE / "assemble.py", proj, "--design", design_dir(a)], quiet=True)
        if not a.no_mix and not silent(proj) and (proj / "cues.json").exists():  # the level target is set, so the mix is part of build
            solve = run([sys.executable, HERE / "mix.py", "solve", proj], check=False, quiet=True)
            if solve.returncode:
                print(f"  mix: solve failed, sound levels left as written — `xv mix solve {proj.name}`")
            else:
                run([sys.executable, HERE / "mix.py", "apply", proj], quiet=True)
                print("  mix: solved and applied (review/mix.md)")
        res = check(proj)
        print("  check: " + ("passed" if res["passed"] else f"FAILED ({res['errors']} errors) — run "
                              f"`npx {hf.HF_CLI} check` in {proj.relative_to(REPO)}"))
        for c in res["caption_zone"][:5]:
            print(f"  warn: text in the caption band at {c} (captions burn over it; move it up or set captions: false)")
        drift = duration_drift(proj)
        if drift:
            print(f"  warn: {drift}")
        if not invariants_ok(proj, derived=True):  # the built index.html and timeline.js against a recompute
            bad.append(proj.name)
        elif not res["passed"]:
            bad.append(proj.name)
    if bad:
        sys.exit(f"not ready: {', '.join(bad)}")


def invariants_ok(proj: Path, derived: bool) -> bool:
    """Print the project's invariant violations (invariants.py); True when there are none. Notes (a legacy
    timeline off the frame grid) are printed once, before the build, and never fail it."""
    import invariants
    r = invariants.check(proj, derived=derived)
    for v in r["violations"]:
        print(f"  invariant: {v}")
    if not derived:
        for n in r["notes"]:
            print(f"  note: {n}")
    return not r["violations"]


def cmd_invariants(a) -> None:
    """The project's structural invariants as plain-language violations (invariants.py)."""
    bad = []
    for p in projects(a, a.names):
        r = run([sys.executable, HERE / "invariants.py", p, *(["--structure"] if a.structure else []),
                 *(["--json"] if a.json else [])], check=False)
        if r.returncode:
            bad.append(p.name)
    if bad:
        sys.exit(f"invariant violations: {', '.join(bad)}")


def cmd_migrate(a) -> None:
    """Versioned upgrades of a project's JSON files, and renamed names in its scenes (migrate.py)."""
    _pass([sys.executable, HERE / "migrate.py", a.action, project(a, a.name), *(["--json"] if a.json else [])])


def cmd_assets(a) -> None:
    """Every media file of a project (assets/, vo/, sfx/, kit/sfx) checked by its bytes (assets.py)."""
    for p in projects(a, a.names):
        dirs = [p / d for d in ("assets", "vo", "sfx", "kit/sfx", "kit/fonts") if (p / d).is_dir()]
        if not dirs:
            print(f"{p.name}: no media folders")
            continue
        print(p.name)
        _pass([sys.executable, HERE / "assets.py", *dirs])


def cmd_bisect(a) -> None:
    """The first kit snapshot where `kit-demo --check` fails (kitbisect.py). Headless: run it behind the lock.
    Each step rebuilds demo-render/ with that snapshot's kit; run ./xv kit-demo afterwards to rebuild it with today's."""
    import tempfile
    import kitbisect
    git_root = Path(run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], quiet=True).stdout.strip())

    def test(snap: str) -> bool:
        with tempfile.TemporaryDirectory(prefix="xv-bisect-") as tmp:
            try:
                kit = kitbisect.materialise(snap, Path(tmp), git_root)
            except kitbisect.BisectError as e:
                sys.exit(f"bisect: {e}")
            r = run([sys.executable, HERE / "xv.py", *(["--design", a.design] if a.design else []), "kit-demo", "--check",
                     "--kit", kit], check=False, quiet=True)
            return r.returncode == 0

    try:
        rep = kitbisect.run(a.snapshots, test, trust_ends=a.trust_ends)
    except kitbisect.BisectError as e:
        sys.exit(f"bisect: {e}")
    print(json.dumps(rep, indent=1) if a.json else kitbisect.summary(rep))
    print("note: demo-render/ now holds the last snapshot tested; ./xv kit-demo rebuilds it with the current kit")
    sys.exit(0 if rep["verdict"] == "found" else 1)


def target_seconds(brief: str) -> float | None:
    """The length a BRIEF.md asks for: "≈2:15", "~0:46", "≈2 min" (first match), or None."""
    m = re.search(r"^length:.*?[≈~]\s*(\d+):(\d\d)", brief, re.M)
    if m:
        return int(m[1]) * 60 + int(m[2])
    m = re.search(r"^length:.*?[≈~]\s*(\d+(?:\.\d+)?)\s*min", brief, re.M)
    return float(m[1]) * 60 if m else None


def duration_drift(proj: Path, tolerance: float = 0.10) -> str:
    """An advisory when the built length is more than 10 % off the brief's target (idea seen in HyperFrames
    faceless-explainer @7880d41). Never blocks."""
    if not (proj / "BRIEF.md").exists() or not (proj / "timeline.json").exists():
        return ""
    want = target_seconds((proj / "BRIEF.md").read_text())
    got = json.loads((proj / "timeline.json").read_text()).get("total")
    if not want or not got or abs(got - want) <= tolerance * want:
        return ""
    return (f"length {got:.0f} s is {abs(got - want) / want:.0%} {'over' if got > want else 'under'} the brief's "
            f"≈{want:.0f} s (advisory: trim or extend, or update the brief)")


# ---------------------------------------------------------------- render / sheet
def sheet(video: Path, out: Path, n: int = 9) -> Path:
    d = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                  quiet=True).stdout)
    out.mkdir(parents=True, exist_ok=True)
    for i in range(1, n + 1):
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{d * i / (n + 1):.2f}", "-i", video,
             "-frames:v", "1", "-vf", "scale=640:-1", out / f"f{i}.png"], quiet=True)
    cols = 3
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", out / "f%d.png", "-filter_complex",
         f"tile={cols}x{-(-n // cols)}", "-frames:v", "1", out / "sheet.png"], quiet=True)
    return out / "sheet.png"


def cmd_render(a) -> None:
    ps = projects(a, a.names)
    if a.scene or a.range:  # one project, some scenes, draft, no finish (partial.py)
        if len(ps) != 1:
            sys.exit("--scene / --range render one project at a time: ./xv render 07 --scene s03")
        r = run([sys.executable, HERE / "partial.py", ps[0], *(["--scene", a.scene] if a.scene else ["--range", a.range])], check=False)
        sys.exit(r.returncode)
    for p in ps:
        c = json.loads((p / ".check.json").read_text()) if (p / ".check.json").exists() else {}
        if not c.get("passed") and not a.force:
            sys.exit(f"{p.name}: no passing `xv build` yet (or pass --force)")
        q = json.loads((p / "review" / "qc.json").read_text()) if (p / "review" / "qc.json").exists() else {}
        if not a.draft and not q.get("ok") and not a.force:  # the final follows a draft that passed xv qc
            sys.exit(f"{p.name}: no passing `xv qc` on the draft yet (render --draft, then xv qc; or pass --force)")
    run([sys.executable, HERE / "render_batch.py", series_dir(a), *[p.name for p in ps]] + (["--draft"] if a.draft else []))
    for p in ps:
        v = p / ("preview.mp4" if a.draft else "final.mp4")
        if v.exists():
            print(f"{p.name}: {sheet(v, p / 'snapshots' / ('preview' if a.draft else 'final')).relative_to(REPO)}")


def cmd_sheet(a) -> None:
    for p in projects(a, a.names):
        v = p / "final.mp4" if (p / "final.mp4").exists() else p / "preview.mp4"
        print(sheet(v, p / "snapshots" / v.stem))


def cmd_qc(a) -> None:
    """Measured checks before the critic and the owner (qc.py): holds, pops, loudness, declared transitions."""
    failed = []
    for p in projects(a, a.names):
        r = run([sys.executable, HERE / "qc.py", p, "--genre", a.genre, "--seams", a.seams] +
                (["--determinism"] if a.determinism else []), check=False)
        if r.returncode:
            failed.append(p.name)
        if a.audibility:  # each sound effect graded on the render itself (voice subtracted); ~45 s per video
            import qc as qcmod
            v = qcmod.newest_render(p)  # the render qc just judged, not a stale final
            if run([sys.executable, HERE / "mix.py", "audibility", p, "--render", v], check=False).returncode:
                failed.append(f"{p.name} (audibility)")
    if failed:
        sys.exit(f"qc failed: {', '.join(failed)} (see <project>/review/qc.md)")


# ---------------------------------------------------------------- status / issues
def stage(p: Path) -> dict:
    def newer(x: Path, *ys: Path) -> bool:
        return x.exists() and all(not y.exists() or x.stat().st_mtime >= y.stat().st_mtime for y in ys)
    r = {"video": p.name}
    lines = __import__("vo").parse_script(p / "SCRIPT.md") if (p / "SCRIPT.md").exists() else []
    r["plan"] = "yes" if (p / "STORYBOARD.md").exists() and (lines or silent(p)) else "—"
    tm = json.loads((p / "vo" / "timings.json").read_text())["lines"] if (p / "vo" / "timings.json").exists() else []
    r["voice"] = f"{len(tm)}/{len(lines)}" if lines else "—"
    ver = json.loads((p / "vo" / "verify.json").read_text()) if (p / "vo" / "verify.json").exists() else []
    left = [v["id"] for v in ver if v.get("status", "check" if v.get("diff") else "ok") == "check"]
    r["verify"] = "—" if not ver else ("ok" if not left else "listen: " + ",".join(left))
    tl = json.loads((p / "timeline.json").read_text()) if (p / "timeline.json").exists() else None
    r["length"] = f"{int(tl['total'] // 60)}:{tl['total'] % 60:04.1f}" if tl else "—"
    if tl:
        ids = [s["id"] for s in tl["scenes"]]
        r["scenes"] = f"{sum((p / 'scenes' / f'{i}.html').exists() for i in ids)}/{len(ids)}"
    else:
        r["scenes"] = "—"
    c = json.loads((p / ".check.json").read_text()) if (p / ".check.json").exists() else None
    frags = list((p / "scenes").glob("*.html")) if (p / "scenes").exists() else []
    fresh = c and all(f.stat().st_mtime <= c["when"] for f in frags)
    r["check"] = "—" if not c else (("passed" if c["passed"] else "FAILED") + ("" if fresh else " (stale)"))
    fin, rec = p / "final.mp4", p / ".render.json"
    if not fin.exists():
        r["final"] = "—"
    elif rec.exists():
        from render_batch import fingerprint
        r["final"] = "yes" if json.loads(rec.read_text())["fingerprint"] == fingerprint(p) else "yes (stale)"
    else:
        r["final"] = "yes" if newer(fin, *frags) else "yes (stale)"
    return r


def cmd_status(a) -> None:
    rows = [stage(p) for p in projects(a, a.names)]
    if not rows:
        print(f"no videos yet in {series_dir(a)} (start one with ./xv new NN)")
        return
    cols = ["video", "plan", "voice", "verify", "length", "scenes", "check", "final"]
    w = {c: max([len(c)] + [len(str(r.get(c, ""))) for r in rows]) for c in cols}
    print("  ".join(c.ljust(w[c]) for c in cols))
    for r in rows:
        print("  ".join(str(r.get(c, "")).ljust(w[c]) for c in cols))


def cmd_issues(a) -> None:
    out = [f"# Design-screen issues (collected {time.strftime('%Y-%m-%d')} from each video's notes.md)\n",
           "None were edited; the videos work around them. Fix them in the design folder, then `xv map` + rebuild.\n"]
    for p in projects(a, a.names):
        s = (p / "notes.md").read_text() if (p / "notes.md").exists() else ""
        m = re.search(r"(?ims)^#+\s*[^\n]*(?:screen issues|design[- ]screen)[^\n]*\n(.*?)(?=^#|\Z)", s)
        if m and m[1].strip():
            out.append(f"\n## {p.name}\n\n{m[1].strip()}\n")
    dest = series_dir(a) / "screen-issues.md"
    dest.write_text("".join(out))
    print(f"{dest.relative_to(REPO)}: {len(out) - 2} videos with issues")


# ---------------------------------------------------------------- kit demo
def cmd_sfx_screen(a) -> None:
    """Screen sound effects before listening (sfxscreen.py): rumble, hiss, length, rise, judged by role."""
    r = run([sys.executable, HERE / "sfxscreen.py", *a.files] + (["--role", a.role] if a.role else []), cwd=Path.cwd(), check=False)
    sys.exit(r.returncode)


def cmd_kit_demo(a) -> None:
    """Rebuild demo-render/ (in the engine) from kit/demo (fragments that use every helper) and shoot each scene.
    Its screens come from the engine's own example design, not from the calling project (--design overrides).
    --kit DIR (xv bisect) builds with another kit copy, and with its own demo/ when it has one."""
    design = design_dir(a) if a.design else DEMO_DESIGN
    kit = Path(a.kit).resolve() if a.kit else HERE / "kit"
    if not (kit / "desk.js").is_file():
        sys.exit(f"--kit {a.kit}: no desk.js there\n  fix: point at a kit folder (one that holds desk.js)")
    src, proj = (kit / "demo" if (kit / "demo" / "timeline.json").exists() else HERE / "kit" / "demo"), HERE / "demo-render"
    proj.mkdir(parents=True, exist_ok=True)
    for f in ("timeline.json", "scenes.json", "goldens.json", "libs.json"):
        if (src / f).exists():
            shutil.copy2(src / f, proj / f)
    shutil.copytree(src / "scenes", proj / "scenes", dirs_exist_ok=True)
    # assemble --only keeps an existing kit/, so refresh it here: this command exists to test the current kit
    shutil.rmtree(proj / "kit", ignore_errors=True)
    shutil.copytree(kit, proj / "kit")
    screens = sorted({s for f in (src / "scenes").glob("*.html")
                      for m in re.finditer(r"<!-- screens: (.*?) -->", f.read_text()) for s in m[1].split(", ") if s and s != "none"})
    run([sys.executable, HERE / "screen_map.py", design / "screens", proj / ".map", *screens], quiet=True)
    for sc in json.loads((src / "timeline.json").read_text())["scenes"]:
        d = sc["duration"]
        run([sys.executable, HERE / "assemble.py", proj, "--design", design, "--only", sc["id"], "--shots",
             ",".join(f"{d * i / 6:.2f}" for i in range(1, 6))])
    if a.check or a.record:  # the kit's recorded element states (kit/demo/goldens.json)
        action = "record" if a.record else "check"
        r = run([sys.executable, HERE / "assemble.py", proj, "--design", design], check=False, quiet=True)  # full index for goldens
        if a.kit:  # a full assemble copies the engine's own kit in; the probe must load the snapshot's
            shutil.rmtree(proj / "kit", ignore_errors=True)
            shutil.copytree(kit, proj / "kit")
        only = [x for x in a.scenes.split(",") if x.strip()]
        # --scenes limits a record/check to those scenes (recording merges them into the rest); --timings keeps
        # per-scene build times in kit/demo/timings.json and flags a slowdown; --histogram sums differences per property
        _pass([sys.executable, HERE / "goldens.py", action, proj, *sum((["--scene", x] for x in only), []),
               *(["--histogram"] if a.histogram and a.check else []),
               *(["--timings", src / "timings.json"] if a.timings else [])])
        if a.record:
            if a.kit:
                sys.exit("--record writes the current kit's goldens: drop --kit")
            shutil.copy2(proj / "goldens.json", src / "goldens.json")
            print(f"recorded → {src / 'goldens.json'}")
    if a.loops:  # the kit demo as short webp loops
        if not (a.check or a.record):
            run([sys.executable, HERE / "assemble.py", proj, "--design", design], quiet=True)
        tl = json.loads((proj / "timeline.json").read_text())["scenes"]
        if a.scenes:
            want = a.scenes.split(",")
            tl = [sc for sc in tl if sc["id"] in want]
        render_loops(proj, tl, HERE / "demo-render" / "loops", a.batch)


def render_loops(proj: Path, tl: list[dict], out: Path, batch: int = 5) -> None:
    """Render a built project's scenes in batches (partial.py) and cut a 15 fps, 800 px webp loop per scene into
    `out`. Batches: a render's start-up cost dominates a short
    scene, but one long render ran out of memory on an 8 GB machine (Node's max string size)."""
    out.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(tl), batch):
        chunk = tl[i:i + batch]
        ids = [sc["id"] for sc in chunk]
        run([sys.executable, HERE / "partial.py", proj, "--scene", ",".join(ids)])
        mp4 = proj / "renders" / f"partial-{ids[0] if len(ids) == 1 else ids[0] + '--' + ids[-1]}.mp4"
        for sc in chunk:
            sid, t0 = sc["id"], sc["start"] - chunk[0]["start"]
            run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t0:.4f}", "-t", f"{sc['duration']:.4f}", "-i", mp4,
                 "-vf", "fps=15,scale=800:-1:flags=lanczos", "-loop", "0", "-quality", "70", "-compression_level", "6",
                 out / f"{sid}.webp"])
            print(f"loop: {out / (sid + '.webp')}")


def main() -> None:
    ap = argparse.ArgumentParser(description="explainer-video pipeline")
    ap.add_argument("--series", default=None, help="series folder (default: .xv.toml series)")
    ap.add_argument("--design", default=None, help="design folder (default: .xv.toml design)")
    ap.add_argument("--profile", default=None, choices=sorted(CFG.get("profiles", {})) or None,
                    help="a [profiles.<name>] block of .xv.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("new"); s.add_argument("num"); s.add_argument("--force", action="store_true"); s.set_defaults(f=cmd_new)
    s = sub.add_parser("map"); s.add_argument("names", nargs="*"); s.add_argument("--stale", action="store_true"); s.set_defaults(f=cmd_map, all=False)
    s = sub.add_parser("words"); s.add_argument("names", nargs="+"); s.add_argument("--only", default="")
    s.add_argument("--model", default="small", choices=["tiny", "base", "small", "medium"]); s.set_defaults(f=cmd_words, all=False)
    s = sub.add_parser("voice"); s.add_argument("names", nargs="+"); s.add_argument("--only", default=""); s.add_argument("--speaker", default="")
    s.add_argument("--recorded", action="store_true", help="use the clips already in vo/ (your own recordings); calls no service")
    s.set_defaults(f=cmd_voice, all=False)
    s = sub.add_parser("review"); s.add_argument("names", nargs="*"); s.add_argument("--all", action="store_true")
    s.add_argument("--render", action="store_true", help="review the rendered video: notes at timestamps, loop, frame step, beat strip")
    s.set_defaults(f=cmd_review)
    s = sub.add_parser("audit"); s.add_argument("names", nargs="*"); s.add_argument("--all", action="store_true")
    s.add_argument("--genre", default="explainer", choices=["documentary", "explainer", "shorts", "promo"])
    s.add_argument("--dead-beat", default=""); s.add_argument("--scene", action="append", default=[])
    s.add_argument("--geometry", action="store_true", help="also text size/squash, singular transforms, near-equal gaps")
    s.add_argument("--settle", default="sync", choices=["sync", "frame"], help="how the probe confirms each seek")
    s.set_defaults(f=cmd_audit)
    s = sub.add_parser("golden"); s.add_argument("action", choices=["record", "check"]); s.add_argument("name")
    s.add_argument("--scene", action="append", default=[])
    s.add_argument("--histogram", action="store_true", help="check: per property, how many values are off and by how much")
    s.set_defaults(f=cmd_golden)
    s = sub.add_parser("curves"); s.add_argument("name"); s.add_argument("scene")
    s.add_argument("--prop", default="all", choices=["x", "y", "scale", "opacity", "rotation", "all"])
    s.add_argument("--target", action="append", default=[]); s.set_defaults(f=cmd_curves)
    s = sub.add_parser("probe"); s.add_argument("name"); s.add_argument("scene"); s.add_argument("--times", required=True)
    s.add_argument("--target", action="append", default=[]); s.add_argument("--out", default="")
    s.add_argument("--geometry", action="store_true", help="also each element's screen matrix and singular values")
    s.add_argument("--settle", default="sync", choices=["sync", "frame"]); s.set_defaults(f=cmd_probe)
    s = sub.add_parser("mix"); s.add_argument("action", choices=["solve", "apply", "audibility"]); s.add_argument("name")
    s.add_argument("--target", default=""); s.add_argument("--floors", default="", choices=["", "voice", "absolute"])
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--render", default=""); s.set_defaults(f=cmd_mix)
    s = sub.add_parser("variants"); s.add_argument("name"); s.add_argument("scene"); s.add_argument("--eases", required=True)
    s.add_argument("--window", default=""); s.add_argument("--include-linear", action="store_true")
    s.add_argument("--no-authored", action="store_true"); s.add_argument("--fps", default="30", choices=["30", "15"])
    s.set_defaults(f=cmd_variants)
    s = sub.add_parser("feedback"); s.add_argument("file"); s.add_argument("--project", default=""); s.set_defaults(f=cmd_feedback)
    s = sub.add_parser("shots"); s.add_argument("name"); s.add_argument("scene"); s.add_argument("times"); s.set_defaults(f=cmd_shots)
    s = sub.add_parser("build"); s.add_argument("names", nargs="*"); s.add_argument("--all", action="store_true")
    s.add_argument("--no-mix", action="store_true", help="keep the sound levels as written (skip mix solve + apply)")
    s.set_defaults(f=cmd_build)
    s = sub.add_parser("render"); s.add_argument("names", nargs="*"); s.add_argument("--all", action="store_true")
    s.add_argument("--draft", action="store_true"); s.add_argument("--force", action="store_true")
    s.add_argument("--scene", default="", help="render only these scene ids (comma-separated), draft, no finish")
    s.add_argument("--range", default="", help="render only the scenes a START-END (seconds) range touches")
    s.set_defaults(f=cmd_render)
    s = sub.add_parser("sheet"); s.add_argument("names", nargs="*"); s.set_defaults(f=cmd_sheet, all=False)
    s = sub.add_parser("qc"); s.add_argument("names", nargs="*"); s.add_argument("--all", action="store_true")
    s.add_argument("--genre", default="explainer", choices=["documentary", "explainer", "shorts", "promo"])
    s.add_argument("--determinism", action="store_true")
    s.add_argument("--seams", default="warn", choices=["warn", "error", "off"], help="scene-boundary check (seams.py)")
    s.add_argument("--audibility", action="store_true", help="grade every sound effect on the render (mix.py)")
    s.set_defaults(f=cmd_qc)
    s = sub.add_parser("status"); s.add_argument("names", nargs="*"); s.add_argument("--all", action="store_true"); s.set_defaults(f=cmd_status)
    s = sub.add_parser("issues"); s.add_argument("names", nargs="*"); s.set_defaults(f=cmd_issues, all=False)
    s = sub.add_parser("kit-demo"); s.add_argument("--check", action="store_true", help="diff element states against kit/demo/goldens.json")
    s.add_argument("--record", action="store_true", help="re-record kit/demo/goldens.json after an intended kit change")
    s.add_argument("--loops", action="store_true", help="render each scene to demo-render/loops/<id>.webp")
    s.add_argument("--scenes", default="", help="with --loops, --check or --record: only these scene ids, comma-separated")
    s.add_argument("--histogram", action="store_true", help="with --check: per property, how far values are off")
    s.add_argument("--timings", action="store_true", help="with --record/--check: per-scene build times in kit/demo/timings.json")
    s.add_argument("--batch", type=int, default=5, help="scenes per render with --loops (memory)")
    s.add_argument("--kit", default="", help="build with this kit folder instead of the engine's (xv bisect)")
    s.set_defaults(f=cmd_kit_demo)
    s = sub.add_parser("invariants", help="structure as plain-language violations"); s.add_argument("names", nargs="*")
    s.add_argument("--all", action="store_true"); s.add_argument("--structure", action="store_true", help="skip derived files")
    s.add_argument("--json", action="store_true"); s.set_defaults(f=cmd_invariants)
    s = sub.add_parser("migrate", help="versioned upgrades of a project's JSON")
    s.add_argument("action", choices=["check", "apply"]); s.add_argument("name"); s.add_argument("--json", action="store_true")
    s.set_defaults(f=cmd_migrate)
    s = sub.add_parser("assets", help="media type from bytes vs extension"); s.add_argument("names", nargs="*")
    s.add_argument("--all", action="store_true"); s.set_defaults(f=cmd_assets)
    s = sub.add_parser("bisect", help="first kit snapshot where kit-demo --check fails")
    s.add_argument("snapshots", nargs="+", help="oldest first: commits, kit folders or tarballs")
    s.add_argument("--trust-ends", action="store_true", help="assume the first passes and the last fails")
    s.add_argument("--json", action="store_true"); s.set_defaults(f=cmd_bisect)
    s = sub.add_parser("sfx-screen"); s.add_argument("files", nargs="*"); s.add_argument("--role", default=None, choices=["ui", "transition", "impact"])
    s.set_defaults(f=cmd_sfx_screen)
    a = ap.parse_args()
    if a.profile:
        CFG.update(CFG["profiles"][a.profile])
    if CFG.get("runs") and a.cmd not in runlog.UNLOGGED and not runlog.is_child():
        sys.exit(runlog.run_logged(a, sys.argv, REPO, series_dir(a), (REPO / CFG["runs"]).resolve(),
                                   lambda n: _project_or_none(a, n)))
    a.f(a)


def _project_or_none(a, name: str) -> Path | None:
    try:
        return project(a, name)
    except SystemExit:
        return None


if __name__ == "__main__":
    main()
