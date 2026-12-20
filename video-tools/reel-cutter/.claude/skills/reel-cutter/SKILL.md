---
name: reel-cutter
description: Open the channel desk and cut vertical reels / Shorts / TikToks from a YouTube video with a browser review page. Use when the user says "start the reel cutter", "open the channel desk", "open the dashboard", "cut reels from <url>", "make shorts from this video", "cut this into clips", "continue the reel cutter", or gives a YouTube URL and wants clips; also "make a brand kit" / "use my channel's look for captions". Two entry modes — no URL (open the page, they pick a video) or URL in chat (ingest right away, then open the review page).
---

# Reel Cutter (and the channel desk)

You drive `python3 reel.py` from the repo root. One local server (`serve`) holds the channel in
SQLite and runs the mechanical work; the page at http://127.0.0.1:8765/ is the channel desk —
grid of videos, per-video analysis, and the reel review page at `#/reel/<video id>`.

```
ingest ─▶ SELECT (you) ─▶ plan ─▶ REVIEW (user, in the browser) ─▶ render ─▶ report
```

**The hand-off.** The server never exits to ask you something; it queues a *agent-owned job*.
`python3 reel.py ui` starts the server if needed, opens the page, then **blocks** until such a job
exists and prints one JSON line:

| `event`     | `kind`        | meaning                                            | you do next                              |
|-------------|---------------|----------------------------------------------------|------------------------------------------|
| `ingested`  | `reel_select` | video downloaded + analysed                        | select candidates, `plan`, `jobs done`, relaunch `ui` |
| `review`    | `reel_review` | user clicked "Send notes"                | read the notes, revise, `plan`, `jobs done`, relaunch `ui` |
| `done`      | `reel_done`   | user approved, clips rendered, clicked Finish      | `jobs done`, report the outputs          |
| `jobs`      | `analyse` / `channel_rollup` | the page queued analysts              | follow the **channel-analyst** skill     |
| `timeout` / `error` | —     | nobody touched the page for 3 h / server failed    | tell the user, offer to relaunch         |

Every line carries `job` (the id), `video`, and for reel events `workspace`. **Always run `ui`
in the background** (`run_in_background: true`) — the user may take an hour in the page. You are
re-invoked when it exits; read the JSON line then. After you have done a job's work, mark it:
`python3 reel.py jobs done <id>` — the page is waiting on that — and relaunch `ui` to wait for the next.
`reel.py jobs wait` is the same wait without touching the browser.

## Entry mode A — "start the reel cutter" / "open the channel desk" (no URL)

```bash
python3 reel.py doctor                       # once per machine; stop on FAIL
python3 reel.py ui                           # background. Opens the page: channel grid, or the setup form the first time.
```

First run: the user pastes their channel URL; the server lists every video (seconds). They click a
video → **Cut reels** (or **Analyse**). Wait for the JSON line.

## Entry mode B — URL in chat

```bash
python3 reel.py doctor
python3 reel.py probe --url <URL>            # title, duration, captions — say what you see
python3 reel.py fetch --video <URL> --tier 3 --count <n> --context "<who/what/angle>"   # background if > 15 min
```

`fetch --tier 3` registers the video (and a stub of its channel) in the DB, then does the full ingest
into `data/channels/<channel>/videos/<id>/reel/`. Ask for `count` and `context` only if the user gave
neither; default count 5. If `probe` shows no captions, stop and say so —
there is no timing source (or offer `--provider local` for Whisper). It prints `{"event": "ingested",
"workspace": …}`. Continue at **Select**, then open the page on the video: `reel.py ui --video <id>`.

## Select — you write candidates.json

Read, in this order:

1. `references/selection.md` (the rubric)
2. `<workspace>/transcript/packed.md` — phrase-level transcript with chapters, replay-heatmap
   peaks and viewer-timestamped comments at the top. Times land on word boundaries; quote them directly.
3. `<workspace>/state.json` → `inputs.context` and `inputs.count`
4. If the video has been analysed (`python3 reel.py analyse show --video <id>`), the hook and
   audience results tell you which moments viewers cared about — use them.

Do **not** read `transcript/words.json` — it is thousands of entries and `packed.md` carries the
same boundaries at a tenth the size. Only the code reads it.

Write `<workspace>/candidates/candidates.json`:

```json
{"version": 1, "video_id": "<id>", "candidates": [
  {"id": "c01", "rank": 1, "in": 724.10, "out": 771.00, "cuts": [[741.2, 744.9]],
   "first_words": "the reason nobody ships", "last_words": "and that is the trick",
   "title": "Why nobody ships", "hook": "the first spoken line, verbatim",
   "why": "one line: why it works, under the rubric",
   "signals": ["heatmap_peak", "comments:14", "chapter:The launch"],
   "aspect": "9x16", "post_caption": "1–2 lines for the post", "hashtags": ["tag", "tag"]}
]}
```

Rules that are checked by code, so get them right:

- `in`/`out` must be times that appear as line edges in `packed.md`.
- `first_words` = the first 3–5 words you actually see at `in`; `last_words` = the last 3–5 at
  `out`. Copy them; do not paraphrase. A candidate whose quotes are not near its timestamps is
  **dropped** — that is how a timestamp you drifted by a paragraph gets caught before it becomes a bad cut.
- `cuts` are optional internal jump-cuts `[[start, end], ...]` to remove filler. Two per clip at most.
- Propose 1.5–2× `count`, ranked, with `rank` starting at 1. Vary the points made.
- Durations: 20–60 s target, 12 s floor, 90 s ceiling.

Then:

```bash
python3 reel.py plan --workspace <video id>   # snaps, validates quotes, face-tracks (~30 s per clip first time)
```

Read its JSON: if it dropped candidates, look at the reasons. If most were dropped for quote
mismatches, your timestamps are off — re-read that part of `packed.md` and fix them, do not loosen
the quotes.

### Self-check — look at your own proposals before the user does

```bash
python3 reel.py selfcheck pack --workspace <video id>        # exact stills + a contact sheet per clip, and the facts
```

Open every `sheet.jpg` the pack names (they are the frames a phone shows, at 360 px) and read the facts under each
clip. Score the five aspects 1–10 — `hook_frame` (is frame 0 a face and a reason to stay?), `caption_legibility`,
`framing` (face in the crop, no shoulder after a cut), `safe_zones` (nothing in the platform UI bands), `cut_points`
(no stray sentence tail at the start, no dangling "and" at the end, no caption slivers). Each score cites a probe
time (`ot`) from the table and says what you saw. Write at most 3 typed fixes per clip, then:

```bash
python3 reel.py selfcheck save --workspace <video id> --file /tmp/selfcheck.json --apply
python3 reel.py plan --workspace <video id>                  # re-snap after the fixes
```

If `another_round` lists clips, pack those again (`--ids`) and repeat **once**. Two rounds at most, then hand over
whatever state it is in — the user decides. The self-check never renders and never writes `approved.json`.
Then:

```bash
python3 reel.py jobs done <job id>            # the page flips from "waiting for your agent" to the proposals
python3 reel.py ui --video <video id>         # background. Waits for the next hand-off.
```

Tell the user in two or three lines what you proposed (titles + times) and that the page is open at
http://127.0.0.1:8765/#/reel/<video id>. **Then stop and wait.** Do not render. Do not write
`approved.json`. Do not treat enthusiasm as approval.

## Review — the user, in the browser

The page lets them approve/reject/maybe, drag in/out (snapped to words), mark internal cuts,
retitle, change aspect, override framing, add sections, set caption style/placement/font per clip
(with a live preview and an exact libass frame), fix misheard words (saved to
`transcript/word_edits.json` and applied at render), and leave notes. Two buttons:

- **Send notes** → `{"event": "review", "final": false, "file": …, "job": N}`.
  Read the review file. Apply what the notes ask for by editing `candidates/candidates.json` (the
  mechanical edits — trims, statuses, titles, added sections — were already folded in for you;
  framing was re-planned). Notes need judgement: "end after the laugh" means find the laugh in
  `packed.md` and move `out`. Then `plan`, `jobs done N`, relaunch `ui`.
- **Approve & cut** → the server writes `approved.json`, renders in-process, shows the outputs, and
  queues `{"event": "done", "job": N}` when they click Finish.

## Report

On `done`, read `<workspace>/output/index.md` and `results.json` (`jobs done N` first). Report each
clip's file, duration, framing mode and any warning, plus `logs/failures.md` if it exists. Paths are
under `<workspace>/output/`. The video page (`#/video/<id>`) lists the clips too. Offer another round:
the page's "Back to review" button.

## Visuals — kinetic phrases, bio cards, punch-ins (the editor's Overlays and Motion lanes)

The user steers these from the review page: they pin notes to words or to a visual ("this is the turn — make it
land", on V-02). On a `review` hand-off, read each clip's `word_notes` (`at` is `w<word index>` or a visual id) and
answer them by editing the clip's `visuals` in `candidates/candidates.json`, then `plan`:

```json
"visuals": [
  {"id": "V-01", "kind": "kinetic", "t0": 725.78, "t1": 727.4, "set": {"text": "nobody owned it"}},
  {"id": "P-01", "kind": "punch",   "t0": 731.0,  "t1": 732.55, "set": {"zoom": 1.22, "spring": "snappy", "shake": 0.25}},
  {"id": "V-02", "kind": "bio",     "t0": 691.62, "t1": 695.5, "set": {"name": "Sam Example", "role": "Furniture maker"}}]
```

- Times are **source seconds on word edges** from `packed.md`, inside one kept range. A kinetic phrase's `text` must be
  the words actually said between `t0` and `t1` — `plan` drops it otherwise.
- Put in `set` only what this visual needs different; everything else inherits house → brand kit → apply-all
  (`python3 -c "from reel.visuals import HOUSE; print(HOUSE)"` shows the fields).
- Use them sparingly: one kinetic phrase on the line that turns the story, one punch-in on the hit, a bio card on a
  name's first mention. More than three per minute reads as noise.
- Mark a note done by setting its `"status": "done"` in the clip's `word_notes`. A clip with visuals renders through
  the overlay pass (HyperFrames draws the phrases and cards; ffmpeg does the punch-ins) — only after Approve & cut.

## Brand kit — "make a brand kit from my thumbnails"

```bash
python3 reel.py brand pack                     # or --src <image | folder | video> for a reference
```

Open the sheet it names and write `brand.json` + `style_guide.md`. **Take** palette, type and the caption
treatment; **skip** faces, subjects and anyone else's logo. Roles: `text` (caption words), `highlight` (the word being
said), `accent`, `bg` (title card / box style). Pick fonts from the list the pack prints. Then
`python3 reel.py brand save --file brand.json --guide style_guide.md`. It refuses weak contrast; fix the colours, do
not argue with the check. From then on every clip starts from the kit and the user's per-clip settings still win.

## Hard rules

1. Never cut inside a word — everything is snapped by `plan`; never hand-write a timestamp into
   `candidates.json` that is not a line edge in `packed.md`.
2. Never render without `approved.json`. `render` refuses; do not route around it.
3. Never re-ingest an unchanged source; `ingest`/`fetch` are idempotent and cached.
4. All output lives under `data/channels/<channel>/videos/<id>/`. Never the repo root.
5. Keys: report presence only, never values. Never write them to logs or args.
6. If the video is not the user's own, say once that reposting needs the rights holder's permission.
7. A hand-off job you have finished must be marked `jobs done` — otherwise the page waits forever.
