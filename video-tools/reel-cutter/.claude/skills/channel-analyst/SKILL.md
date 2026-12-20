---
name: channel-analyst
description: Run the channel analysts (packaging, hook, script, tone, audience) on videos of the user's YouTube channel and write the channel-level syntheses (patterns, next-video brief, brand consistency). Use when the user says "run the analysts", "analyse the queue", "analyse this video / the 5 newest videos", "write the channel patterns", "write the next video brief", "what should my next video be", or when `reel.py jobs wait` returns an `analyse` or `channel_rollup` job.
---

# Channel analysts

The server (`python3 reel.py serve`, started by `reel.py ui`) keeps the channel in SQLite and
queues **analyse** jobs when the user clicks *Analyse* or *Analyse new* in the page —
or when you queue them yourself. You do the judgement; the CLI packs the inputs and validates
what you write. Nothing is stored unless `analyse save` accepts it.

```
queue ─▶ jobs next ─▶ analyse pack ─▶ (you judge) ─▶ analyse save ─▶ jobs done ─▶ report
```

## Trigger forms

- **The user asks in chat.** "analyse the 5 newest videos", "run the analysts on <url or id>":
  ```bash
  python3 reel.py analyse queue --top 5                       # or --videos id1,id2 | --new | --analysts hook,audience
  ```
  then continue below. A video without details is fetched first (a server `fetch` job, ~15 s);
  if `jobs next` hands you a video whose pack says "(no transcript …)", run
  `python3 reel.py fetch --video <id> --tier 1` yourself, then pack again.
- **`reel.py ui` / `jobs wait` printed** `{"event": "jobs", "kind": "analyse", ...}` — the page queued them.
- **The user says "write the channel patterns / next video brief / brand consistency"**, or
  `jobs wait` printed `"kind": "channel_rollup"` → see **Roll-ups**.

## Running the queue

```bash
python3 reel.py jobs next --kind analyse --limit 4
```

prints up to four claimed jobs: `{id, video, title, params.analysts, packed}`. For **each video**,
work through its analysts one after another (they share the transcript pack; reading it once is the
point). With more than one video, spawn one general-purpose subagent **per video** (≤ 4 at a time),
each running the loop below for its video, then collect their reports. Never one subagent per analyst.

For each analyst `A` of video `V`:

```bash
python3 reel.py analyse pack --video V --analyst A            # read this; ~5–9k tokens
```

Read `.claude/skills/channel-analyst/analysts/A.md` (the rubric: score anchors, required evidence,
allowed action types). Judge. Write the result to a temp file (`/tmp/A_V.json`, or the scratchpad) in the envelope:

```json
{"scores": {"<aspect>": {"score": 0-10, "note": "one line"}},
 "summary": "≤ 200 words of markdown. Evidence first, verdict second. Say what is fine as well as what is not.",
 "evidence": [{"t": 12.4, "quote": "verbatim words from the pack", "note": "why it matters"},
              {"source": "title|thumbnail|description|comment", "quote": "…", "note": "…"}],
 "actions": [{"type": "<one of the rubric's action_types>", "text": "one concrete thing to do"}],
 "details": {}}
```

```bash
python3 reel.py analyse save --video V --analyst A --file /tmp/A_V.json --model <your model id> --job <job id>
```

`save` rejects, with a reason: aspects that are not the rubric's, scores outside 0–10, evidence quotes
that are not in the transcript within ±25 s of `t`, actions with unknown types, more than 3 actions,
no evidence. Fix and save again — do not loosen the quote, find the real line in the pack.

When every analyst of a video is saved: `python3 reel.py jobs done <job id>`. If a video cannot be
analysed (no transcript and Whisper unavailable), `python3 reel.py jobs fail <job id> --error "<why>"`.

Then `jobs next` again until it prints `[]`.

## Judgement rules

1. **Quote, don't paraphrase.** Every score needs a line from the pack the user can click. A number with no evidence is worthless to them.
2. **Actions are the product.** ≤ 3 per analyst, each doable in YouTube Studio or in the next script. "Improve the hook" is not an action; "cut 0:09–0:19, the aside about almost not making the video" is.
3. **Anchor to the channel, not to YouTube in general.** The pack gives channel medians and the channel brief. A 182-wpm delivery is not "fast" on a channel whose median is 182.
4. **Don't invent retention.** There is no retention curve in the data. The heatmap is rewatch density and absent on small videos. Say "viewers replayed" only when the pack shows a peak.
5. **Packaging reads the thumbnail.** Open `thumb.jpg` with the Read tool; judge it at full size and as a 168 px sidebar tile.
6. **Consistency across a batch.** When you do several videos, keep the same yardstick: re-read your first video's scores before scoring the last.
7. Keys: never print them. The pack never contains them.

## Roll-ups (channel level)

Need ≥ 6 analysed videos to be honest (the CLI allows 3). Three kinds:

| name | what it writes |
|---|---|
| `patterns` | what the top quartile shares vs the bottom quartile, per analyst evidence; 3–6 findings with the video ids behind each; confidence given n |
| `brief` | one **next-video brief**: topic (from rel-perf + viewer requests), 3 title options, a cold open in the speaker's voice, a 5-line outline, target length, upload day — each choice pointing at the fact that justifies it |
| `brand` | is the voice consistent; where it drifts (video ids, quotes); whether the drift tracks performance |

```bash
python3 reel.py analyse rollup --analyst patterns          # the pack: facts, quartiles, every analyst summary
```

Write `{"summary": "<markdown, ≤ 400 words>", "data": {…structured version…}, "actions": [{"type": "channel", "text": "…"}]}` (≤ 5 actions) and

```bash
python3 reel.py analyse save-rollup --analyst patterns --file /tmp/patterns.json --model <model> [--job <id>]
python3 reel.py jobs done <id>                              # when it came from the queue
```

It shows under **Insights** in the page.

## Report

After the queue is empty, tell the user in a few lines: videos analysed, the overall scores, the two or
three actions that matter most (with the video), anything that failed and why. Point them at the page
(`http://127.0.0.1:8765/#/inbox`) for the action inbox. Do not paste whole summaries into chat.

## Useful queries

```bash
python3 reel.py videos list --sort relperf                 # rel-perf = views vs the ±5 neighbouring uploads
python3 reel.py videos show <id>                           # everything the page knows about a video
python3 reel.py analyse show --video <id>                  # stored results
python3 reel.py videos search "<words>" --in transcripts   # FTS across the channel
python3 reel.py channel facts                              # the deterministic "what performs" facts
python3 reel.py db query "select …" --format md            # read-only SQL; `db schema` prints the tables
```
