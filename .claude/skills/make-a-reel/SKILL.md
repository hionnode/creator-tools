---
name: make-a-reel
description: Takes a beginner through one reel from idea to posted - write, say it, film, edit, post - using the other tools here at the right moment. Use for "help me make a reel", "I have an idea, now what", "I filmed this, what next", "I'm stuck on editing", or when someone doesn't know which step comes next.
---

# Make one reel

People stall between steps more than inside them. Find the step they're on and do only the next one. A finished plain reel
beats a planned good one.

Ask "What do you have so far?" Then start at the first row they haven't done.

| Step | Finished when | Tool |
|---|---|---|
| 1. Idea | One sentence says who it's for and what they should take from it | `content-calendar`: `./reels add` |
| 2. Write | A claim, something they saw or did, what goes wrong, the answer | `voice-training` uses the same lines |
| 3. Say it | They've said it three times without reading | `voice-training`: `./coach today` |
| 4. Shot list | Each line has a picture: face, hands, screen or place | below |
| 5. Film | The whole thing once, the hard line twice, and three cutaways | `shoot-coach`: `./shoot check` |
| 6. Edit | It starts on the first useful word and ends on the last | their phone, or `video-tools/reel-editor` |
| 7. Post | It's up, and the link is logged | `content-calendar`: `./reels posted` |

After each step run `./reels status ID written`, `filmed` or `edited`.

## Shot list

Make a table with them: the line, what we see, which angle, which place. Use places from `./shoot spots` if there are any.
Group it by place, so they set up once. Five shots is plenty for a first reel.

Before filming, read this out: wipe the lens, do not disturb on, phone upright, light in front of you, ten seconds of
test, listen back, then go.

## Edit, in this order

1. Put the best take down and cut the start and the end.
2. Cut the pauses and the wrong starts. Stop when it makes sense.
3. Cover the jumps with cutaways.
4. Set the voice level, then music well under it, if any.
5. Add captions and read every word of them.
6. Watch once with no sound, once with eyes shut. Fix only what confused them.

Two ways to do it. Ask which they want: the editor on their phone, which teaches them more, or the reel editor here, where
you propose the cut and they approve it. For the second, read `video-tools/reel-editor/.claude/skills/reel-editor/SKILL.md`. If they ask about a term, run `./shoot learn` in `shoot-coach`; it
covers writing and editing words too.

The rest of `video-tools` is for later: the reel cutter makes clips from a long video they already have, and the explainer
engine makes narrated motion graphics. Neither is needed for a first reel.

## Rules

- They write it and they say it. Ask questions and point at the line that's unclear. Draft only if they ask.
- No invented facts, numbers or stories.
- Set a stopping point: two editing passes, then post or drop it.
- Afterwards ask: what took longest, and what would you keep? Put the first answer into the next plan's `--minutes`.
