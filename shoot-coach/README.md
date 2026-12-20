# Shoot coach

Learn to film and take photos in the places you already use: your desk, your kitchen, your shop. A small command-line
tool and a Claude Code skill.

## Start

You need Python 3.9 or later and [ffmpeg](https://ffmpeg.org/download.html) (on a Mac: `brew install ffmpeg-full`, the one that also works for editing here later).

In Claude Code, opened at the top of this repo, say **"teach me to film at my desk"** or **"look at this clip"** with the
file path. Or by hand:

    ./shoot spot "desk" --light "window on my left" --noise "fan" --behind "white wall" --when "mornings"
    ./shoot drill desk
    ./shoot check ~/Movies/clip1.mov --spot desk
    ./shoot learn backlight

## How it works

1. **One place at a time.** You say where the light comes from, what you can hear and what's behind you.
2. **Five angles.** You film one simple action five ways, ten seconds each: wide, medium, close, hands, side.
3. **A short review.** One thing that worked, one thing to change, the word for it, and a video that teaches it.
4. **Again, with that one change.** If the same fix keeps coming up, you work only on that.

`./shoot learn` covers 36 topics: 24 on filming and photos, 3 on writing and 9 on editing.

## What it can and can't tell

`./shoot check` measures size, shape, frame rate, brightness and loudness, and saves six frames as one picture. Claude
looks at the picture. So:

- It can comment on framing, light, background and where your eyes point.
- It can't judge shake, rhythm, how the sound feels or whether the story works. Watch and listen yourself.
- It doesn't read brightness on HDR video, because the scale is different.

The limits it uses are rules of thumb, and it asks rather than scores. Only the sound peak (1 dB below the maximum) comes
from a [published standard](https://tech.ebu.ch/docs/r/r128v5_0.pdf). It was tested on made-up clips, not yet on a wide range
of phones.

## The videos

`topics.json` holds the lessons. Each link was open on 20 December 2026 and chosen from its transcript, not by watching
it. Some are in Hindi, and the tool shows the language. We have no link to any of the channels. If one is gone or you
know a better one, edit the file.

## Your data

Places, notes and frames stay in `data/` in this folder, and git ignores it. The tool makes no network calls. If you ask
Claude to look at a clip, those still frames go to Anthropic. The clip itself doesn't. Ask people before you film or
share them.

## Tests

    python3 -m unittest discover -s tests -t .
