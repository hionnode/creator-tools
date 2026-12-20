# Reel editor

Turns clips you filmed into one upright reel with captions. Claude proposes the cut, you approve it, and ffmpeg makes it. It
uses your own voice, face and footage, and nothing generated.

Use this one when you filmed several takes for a reel. To pull clips out of one long video, use the
[reel cutter](../reel-cutter/).

## Start

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), and an [ffmpeg](https://ffmpeg.org/download.html) built with
libass and zimg. On a Mac with [Homebrew](https://brew.sh): `brew install ffmpeg-full uv`. The plain `ffmpeg` there can't do
captions any more. Keep the `reel-cutter` folder next to this one, because
they share parts.

Open Claude Code at the top of this repo and say **"I filmed this, cut it into a reel"** with the paths to your clips. Drag them from Finder into the window and the paths type themselves. The
first run downloads a speech model of about half a gigabyte.

## How it works

1. **It reads your takes.** Whisper writes down the words on your computer. PySceneDetect finds the shots in your cutaways.
   Lines you said more than once are put together.
2. **Claude proposes a cut.** Which take, in what order, and where a cutaway helps. Each cutaway needs a reason.
3. **You see it first.** A list to read and a small draft to watch. The finished version can't be made until you approve, and
   any change needs a new yes.
4. **It makes the reel.** 1080x1920, your takes at one loudness, captions as plain phrases.
5. **It listens back.** The finished reel is transcribed again to look for words lost at the cuts.

`./cut export NAME` gives you the same edit as a timeline for DaVinci Resolve or Premiere Pro, with a caption file.

## Keeping it human

- Cuts land in the quiet around words. When two words run together, it tells you before you render.
- Breaths stay. Only pauses over 0.9 seconds are shortened, to 0.45. The list shows each one.
- Music, noise cleanup and light matching are off until you ask. There are no zooms, emoji, sound effects or bouncing captions.
- It warns when cutaways come like a clock, or when the picture changes too fast.

These limits are our judgement, not a published rule. They are at the top of `cut.py`.

## What leaves your computer

Your clips don't. Claude reads the words, and the still frames it opens, so those go to Anthropic. The first run downloads the
speech model and packages from Hugging Face and PyPI. There are no keys and nothing to pay for here.

The words, stills, a copy of the sound and your reels are saved in `data/`, which git ignores. Your files are only read. Keep them where they are
until you've finished.

## What's been tested

Tested on a Mac with made-up clips and a computer voice: a sideways phone file, HDR, uneven frame rates, a silent cutaway, a
photo, mixed sizes, and the sound staying in time. The timeline was read back by two separate programs.

Not tested: real phone footage, a real voice in a real room, Hindi or other languages, Windows or Linux, and opening the
timeline in Resolve or Premiere.

Limits:

- A cut between two words said in one breath can leave a trace of the dropped one.
- Whisper often leaves out "um", so one can be inside a line you keep.
- It doesn't follow your face. Film upright, or set where the frame sits.
- The captions use Helvetica. On other systems, or for other scripts such as Hindi, a different font is used in its place.
- Sound recorded on a separate device isn't synced here. The reel cutter's raw footage prep does that.
- Photos and music aren't put on the exported timeline. Markers say where photos go.

## Tests

    python3 -m unittest discover -s tests -t .

They need ffmpeg and take about ten seconds. Nothing is downloaded.
