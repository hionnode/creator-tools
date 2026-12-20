# How it works

## The flow of one video

```
fetch ─▶ select (agent) ─▶ plan ─▶ review (you) ─▶ render ─▶ output/
```

1. `reel/ingest.py` downloads the video, captions and comments with `yt-dlp`. It makes a small proxy, a waveform and a
   list of shots. `reel/transcript.py` writes `words.json` (every word with its time) and `packed.md` (the readable
   version the agent gets).
2. The agent reads `packed.md` and writes `candidates/candidates.json`.
3. `reel/candidates.py` checks each candidate. It snaps the edges to words, drops quotes that do not match, and keeps
   clips between 12 and 90 seconds. `scripts/plan_framing.py` tracks faces.
4. The page shows the result. Your edits come back through `POST /api/reels/<id>/submit`. Only that route writes
   `approved.json`.
5. `reel/render.py` cuts with ffmpeg and burns captions with libass. It refuses to run without `approved.json`. Animated
   titles and cards go through `reel/hyperframes.py`.

Each video's files are the truth. The database mirrors them so the page can list and search.

## The job queue

`reel/jobs.py` holds one table with two owners. The `server` runs mechanical jobs. The `agent` runs judgement jobs:
`reel_select`, `reel_review`, `reel_done`, `analyse`, `channel_rollup`, `explainer_gate`.

An agent needs three commands: `jobs wait` (blocks until there is work), `jobs next` (claims it), `jobs done <id>`.
`reel.py ui` is `jobs wait` plus opening the page.

## Files

| Path | What |
|---|---|
| `reel.py`, `reel/cli.py` | Every command |
| `reel/server.py` | The local server: pages, JSON routes, the two worker threads |
| `reel/db.py` | The SQLite schema and its migrations |
| `reel/channel.py`, `reel/metrics.py` | Listing a channel, fetching details, comparing videos |
| `reel/analyse.py` | Packs the inputs for an analyst and checks the result |
| `reel/framing.py` | Who is in the frame, and when it moves. `ui/app.js` has the same rules |
| `reel/edl.py`, `reel/timeline.py`, `reel/reel_export.py` | Timelines and the export for editors |
| `reel/shoot.py`, `reel/prep.py` | Raw footage |
| `reel/gates.py` | Approval gates: an agent asks for a yes or no on each step of a longer run |
| `reel/tools.py` | The command list as JSON, and an MCP server over stdio |
| `scripts/` | Helpers with their own dependencies, run by `uv` |
| `ui/` | The page. Plain JavaScript, no build step |
| `evals/` | The tests, the invented data, and the graders |

## Common changes

- **What makes a good clip.** Edit `.claude/skills/reel-cutter/references/selection.md`. Length limits are `MIN_DUR` and
  `MAX_DUR` in `reel/candidates.py`.
- **What an analyst looks for.** Edit its file in `.claude/skills/channel-analyst/analysts/`. The header lists the scores
  and the allowed actions, and the code enforces them. A new file there is a new analyst.
- **Caption styles.** `reel/render.py`. The channel's own colours and fonts live in its brand kit: `reel.py brand pack`.
- **Framing rules.** Change `reel/framing.py` and the matching code in `ui/app.js` together. The tests compare them.
- **A new command.** Add it in `reel/cli.py`, and give it a class in `reel/tools.py` so agents know if it writes.

Run `python3 evals/run.py guardrails --quick` after any change.
