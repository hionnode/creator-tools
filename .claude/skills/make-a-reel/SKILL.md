---
name: make-a-reel
description: Carries one reel from idea to posted, one step at a time, and picks up where the person left off. Use for "what's next", "I'm back", "help me make a reel", "I have an idea, now what", "I wrote it", "I filmed it, now what", "my clips are on my phone", "I'm stuck on editing", or when someone doesn't know which step comes next.
---

# Make one reel

People stall between steps more than inside them. Find the step they're on and do only the next one. A finished plain reel
beats a planned good one.

## Always start here

    cd content-calendar && ./reels next

It prints the reel, its day, their lines, their clips, and what they said they'd do. **Don't ask for anything it already
shows.** Say in two lines where they are and when it's due, then ask about the thing they said they'd do: "Did you get to say
it out loud?" If not, do that now, with no scolding. If the day has passed, offer a new one with `./reels move`.

If there's no setup yet, follow `.claude/skills/discover/SKILL.md`.

| Stage | Do this | Save it |
|---|---|---|
| idea | Four lines: what to remember, what they saw or did, what goes wrong, what they do now | `./reels write ID --lines …` |
| written | Say it three times without reading. Then the shot list below, then film | `./reels clips ID FILES` once the clips are on this computer |
| filmed | Edit, below | `./reels status ID edited` |
| edited | `./reels card ID` shows what to check. They post it themselves | `./reels posted ID --url LINK` |

If they filmed but the clips will stay on the phone, run `./reels status ID filmed`. When they stop for the day, save their one
next step with `./reels todo ID "…"`, and end with: next time, say **"what's next"**.

## Say it

Three times out loud is enough. If they ramble or freeze, the ten-minute session helps: `.claude/skills/practise-speaking/SKILL.md`.

## Shot list and filming

Make a small table with them: the line, what we see, which angle, which place. Group it by place, so they set up once. Five
shots is plenty for a first reel: the whole thing once, the hard line twice, and two or three cutaways.

Before filming, read this out: wipe the lens, do not disturb on, phone upright, light in front of you, ten seconds of test,
listen back, then go.

For help with a place, light or angles, or to look at a test clip: `.claude/skills/film-better/SKILL.md`.

## Get the clips onto the computer

Only needed if they edit here or want their clips looked at.

- **iPhone to Mac:** in Photos, select the clips, tap Share, AirDrop, and pick the Mac. They land in Downloads.
- **Android to Mac:** a USB cable, or upload to their own cloud drive and download. Chat apps shrink video, so avoid those.
- Then drag the files from Finder into the Claude window. That types their location for them.

## Edit

Ask which they want before moving any files: edit on the phone, or here with Claude proposing the cut. For a first reel,
suggest the phone: nothing to move or install, and they learn more. `cd shoot-coach && ./shoot learn phone-editor-start`
has a short lesson. In this order:

1. Put the best take down and cut the start and the end.
2. Cut the long pauses and the wrong starts. Stop when it makes sense.
3. Cover the jumps with cutaways.
4. Set the voice level, then music well under it, if any.
5. Add captions and read every word of them.
6. Watch once with no sound, once with eyes shut. Fix only what confused them.

If they'd rather have Claude propose the cut and approve it, use `.claude/skills/edit-my-reel/SKILL.md`. It needs a few
installs, so say that first. `./reels script ID` prints their lines for its `--script`.

## After it's posted

Ask what took longest and what they'd keep. Then, and only if they want a second one, set up the rest: how many minutes a week
they have, where they post, which days, what it should lead to, and anything off limits. Add those to their setup and use
`.claude/skills/plan-reels/SKILL.md`.

## Rules

- They write it and they say it. Ask questions and point at the line that's unclear. Draft only if they ask.
- No invented facts, numbers or stories.
- Set a stopping point: two editing passes, then post or drop it.
- Ask one question at a time. Don't list the other tools.
