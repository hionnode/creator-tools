# Reel cutter

Reel cutter turns a long YouTube video into vertical clips. It runs on your computer. You drive it from Claude Code, and
you approve every clip in a page in your browser.

It has four parts:

- **Clips.** Claude reads the transcript and proposes moments. You trim, retitle and approve them in the page. ffmpeg
  then cuts them to 9:16, follows the face, and burns in captions.
- **Channel desk.** A grid of one channel's videos. Claude can review a video's title, thumbnail, opening, script,
  delivery and comments, and compare the videos that did well with the ones that did not.
- **Podcast clips.** For two or more speakers, the frame cuts to the person talking.
- **Raw footage.** A folder of camera, phone and recorder files becomes synced timelines for DaVinci Resolve and
  Premiere Pro.

## What you need

- macOS or Linux. It has only been run on macOS.
- Python 3.11 or newer. The core uses only the standard library.
- `ffmpeg` built with libass, and `yt-dlp`.
- [`uv`](https://docs.astral.sh/uv/) for face tracking, local transcription and raw footage.
- [Claude Code](https://claude.com/claude-code) for the parts that need judgement. There are skills links and config for
  Codex and Hermes too, but they have not been tested in this copy.
- At least 3 GB of free disk. The tool refuses to download a video with less.
- Optional: `tesseract`, to keep on-screen documents readable in a vertical frame. Node, for animated titles.

On a Mac with Homebrew: `brew install ffmpeg-full yt-dlp uv`. The plain `ffmpeg` there can't do captions any more. The tool finds
the full one by itself.

## Quick start

Try it first on made-up data. This downloads nothing:

```bash
python3 reel.py doctor
python3 evals/run.py demo
```

Open the two links it prints. You get an invented channel and a test-pattern video with two proposed clips. Press Ctrl-C
to stop; the demo data is then deleted.

Then use it for real. Open this folder in Claude Code and say one of these:

- "Open the channel desk."
- "Cut 3 reels from <YouTube link>."
- "Run the analysts on my 5 newest videos."
- "Prep the footage in <folder> for Resolve."

The page is at http://127.0.0.1:8765/. Nothing is rendered until you press **Approve & cut**.

You can run the mechanical steps without Claude. `python3 reel.py --help` lists them.

## How the Claude Code part works

`CLAUDE.md` and the four skills in `.claude/skills/` tell Claude what to do. The loop is small:

1. Claude starts `python3 reel.py ui` in the background. This starts the local server and waits.
2. You click something in the page. The server does the mechanical work itself: downloading, cutting, rendering.
3. When a step needs judgement, the server puts a job in a queue. `reel.py ui` prints that job and exits, which wakes
   Claude.
4. Claude does the job, saves the result through a command that checks it, and waits again.

The checks are in code, not in the prompt. A proposed clip is dropped if its quoted words are not near its timestamps. A
review is refused if its quotes are not in the transcript.

The server keeps running after Claude stops. `python3 reel.py stop` ends it.

## What leaves your computer

There is no account and no telemetry. These things do use the network:

| When | Where | What is sent |
|---|---|---|
| You add a channel or a video | YouTube, through `yt-dlp` | Requests for public pages, captions, comments and video |
| The server is running and you have a channel | YouTube | It lists the channel again once a day |
| The page is open | YouTube's image host | Your browser loads thumbnails and the channel picture |
| Claude does a job | Anthropic | Transcripts, comments, channel facts and still frames that Claude reads |
| You set `YOUTUBE_API_KEY` | Google's YouTube API | Video and channel ids, and the key |
| You ask for `--provider elevenlabs` | ElevenLabs | Audio. See below |
| First use of some features | PyPI, Hugging Face, Google Storage, npm, jsDelivr | Downloads of packages and models (about 0.5 GB for Whisper) |

**ElevenLabs costs money.** It is used only for a video you fetch with `--provider elevenlabs`, and it needs your key. It
then transcribes that video, and each clip you approve from it. A key on its own does nothing. Otherwise you get YouTube's
captions, or Whisper on your own computer.

The server listens on 127.0.0.1 only. It refuses requests that come from another website or another host name. It has no
password, so any program running on your computer can reach it.

## Where your data is

| Path | What |
|---|---|
| `data/app.db` | The SQLite database: channel, videos, statistics, reviews, jobs |
| `data/channels/<channel>/videos/<id>/` | Transcript, comments, thumbnail |
| `data/channels/<channel>/videos/<id>/reel/` | The downloaded video, your clip choices, and the results in `output/` |
| `data/shoots/` or `data/channels/<channel>/shoots/` | Raw footage projects. Your originals are read and never changed |
| `.env` | Your optional keys. Copy `.env.example` |

Git ignores all of these. Set `REEL_DATA` to keep the data in another folder. To delete everything, stop the server and
delete `data/`.

## Known limits

- Use it on videos you own or have permission to cut. The tool does not check this.
- `yt-dlp` breaks when YouTube changes. Update it first if downloads fail.
- Speaker labels need ElevenLabs. Without them, podcast framing falls back to the largest face.
- YouTube's automatic captions have no punctuation and mishear names. You can correct words in the page.
- Face tracking can pick the wrong person in a crowded shot. You can move the frame by hand.
- The default caption font is Helvetica. On Linux another font is used in its place.
- Raw footage timelines are read back by two independent parsers, but have not been opened in Resolve or Premiere for this
  copy. `python3 reel.py shoot testkit --out <folder>` builds a small project to try in yours.
- Not re-tested in this copy: face tracking on a real face, ElevenLabs, `YOUTUBE_API_KEY`, and exporting a finished clip with
  animated titles to an editor.
- There are no retention graphs. YouTube only gives those to the channel owner.

## Tests

```bash
python3 evals/run.py guardrails --quick
```

This needs Python and ffmpeg. It uses invented data and no model. It checks the clip rules, the validators, the job
queue, the server's refusal of other websites, and one full run from plan to a finished vertical clip. Some checks
compare the page's framing code with the renderer's and are skipped without Node.

Without `--quick` it also tests raw footage prep. The first run downloads Python packages and a Whisper model.

`python3 evals/run.py agent` grades a real agent on the same data. It uses your Claude plan or credits.

## Changing it

- [docs/how-it-works.md](docs/how-it-works.md): the files, the data flow, and where to change things.
- [docs/raw-footage.md](docs/raw-footage.md): how each kind of camera file is treated.
- [THIRD_PARTY.md](THIRD_PARTY.md): licences of the bundled font and script files.
