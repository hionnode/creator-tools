# Content calendar

Plan reels you make yourself, in the hours you have. A small command-line tool and a Claude Code skill.

It's for reels a person writes, films and speaks. It leaves out AI avatars, synthetic voices, generated footage and
mass-made clips.

## Start

You need Python 3.9 or later. Nothing to install.

In Claude Code, opened at the top of this repo, say **"set me up"**, then **"plan my reels"**. Or by hand:

    ./reels types --no-camera
    cp profile.example.json my-profile.json      # change it, then:
    ./reels setup --file my-profile.json
    ./reels add "Why my orders came out empty" --type screen-demo --proof "It missed 2 of 40 last week"
    ./reels plan
    ./reels work
    ./reels show

When this week's posting days have gone, `plan` fills next week. `./reels next` shows the one thing to do now, with the lines and
clips you've saved. `./reels --help` lists the rest. `./reels export` writes a file your calendar app can import.

## What it does

- **Fits the week to your hours.** It stops adding reels when your time runs out, and says which ones didn't fit.
- **Groups the filming,** so you set up once.
- **Leaves empty days empty.** It never makes up an idea.
- **Learns your pace.** Log `--took` when you post. After three reels of a type, your own times replace the estimate.
- **Gives long reels room.** If one needs more than a week's time, the work is spread over two or more.
- **Doesn't rush the first one.** It's never due on the day you plan it.
- **Never posts.** You post, then paste the link.

## Ten ways to make a reel

`types.json` holds them: talking head, voice-over on footage, screen recording, hands-on how-to, process or day, text on
footage, interview or duo, reaction or green screen, skit, and before and after. You can edit the file.

Seven of the ten work without showing your face.

How you make a reel and what it says are separate. A list, an answer or a story can be any of the ten (`--angle`).

## How often

Start with two a week, one of them quick, if you have five or six hours. With less than three hours, plan one. Think about
a third after four weeks of finishing two. This is a judgement about time, not a growth formula.

Accounts that post more tend to grow more
([Buffer](https://buffer.com/resources/how-often-to-post-on-instagram/)), but that doesn't show that posting more caused
it. We found no data on new accounts with under 1,000 followers.

## What the numbers are

- **The minutes are a judgement.** We found no study that timed beginners. The tool adds 15 minutes for posting, and half as
  much again until you've posted eight reels.
- **Three minutes is the ceiling** because Instagram says
  [longer reels aren't recommended to new audiences](https://help.instagram.com/225190788256708), and YouTube counts
  [upright videos up to three minutes](https://support.google.com/youtube/answer/15424877?hl=en) as Shorts. Read on 20
  December 2026; check again if it matters to you.
- **Captions come first for access.** People who can't hear need them
  ([W3C](https://www.w3.org/WAI/media/av/captions/)).

## Your data

Everything is in `data/` in this folder, and git ignores it. The tool itself makes no network calls. If you use the
skill, what you tell Claude goes to Anthropic.

## Tests

    python3 -m unittest discover -s tests -t .
