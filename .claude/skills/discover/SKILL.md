---
name: discover
description: First-time start for creator-tools. In about ten minutes the person has one real reel idea, four lines in their own words, a day to post it and one small task. Use when someone says "set me up", "I'm new here", "get started", "where do I start", "what is this", "which tool do I need", or opens this repo with no content-calendar/data/profile.json.
---

# Discover: the first ten minutes

Goal: the person leaves with **one idea, four lines they wrote, a day, and one small task**. Nothing else. They need only
Claude Code and Python for this, so don't check the computer, mention keys, or tour the tools.

If `content-calendar/data/profile.json` exists, they've been here before: follow `.claude/skills/make-a-reel/SKILL.md`.

## 1. Say what this is, then ask about the idea

In your own plain words, in two or three sentences: you'll help them make one reel in their words, in about ten minutes; what
they tell you goes to Anthropic and their files stay on this computer; Claude may ask permission to run something, and they can
say no. Then ask only this:

> What did someone ask you about recently, or what did you fix or finish this week?

Start with the idea, not with goals. If they have nothing, ask what a customer, friend or colleague gets wrong. Never hand
them a list of topics.

## 2. Three short questions, one at a time

Skip anything they've already said. Accept "not sure" and use the default.

| Ask | Save as | If unsure |
|---|---|---|
| Who would find that useful? One kind of person. | `audience` | someone they helped recently |
| Face, hands, or screen: what are you happy to show? And is your own voice all right? | `on_camera`, `own_voice` | no face, own voice |
| Which day could you realistically post it? | the reel's day | a day about a week away |

Never suggest today or tomorrow for a first reel. If they pick one, say it's their choice and that later is fine too.

Save it: write `{"audience": "…", "on_camera": false, "own_voice": true}` to a temporary file, then

    cd content-calendar
    ./reels setup --file /path/to/that.json
    ./reels types --no-camera                 # leave out --no-camera if they're happy to show their face
    ./reels add "<the idea, in their words>" --type ID --who "<audience>"
    ./reels move ID YYYY-MM-DD

Pick the type that fits what they're happy to show **and** whether they want to speak: if they want to use their voice, don't
choose a silent type to save time. Say which you chose in one line.

## 3. Four lines, in their words

Ask these one at a time and write down exactly what they answer:

1. What's the one thing to remember?
2. What did you see or do yourself?
3. What goes wrong, or what do people get wrong?
4. What do you do now?

If a line is vague, ask one question about it. Don't rewrite it, improve it or offer a version. If they say "you write it",
say the reel works because it sounds like them, and ask them to just say it to you. If they still want a draft, give one and
mark it as a draft to change.

Save them: `./reels write ID --lines "…" "…" "…" "…"` (use `--file` if a line has quotes in it).

## 4. One small task, and stop

Usually: say the four lines out loud three times today, no camera. Save it with `./reels todo ID "…"`. If they told you what
scares them, keep today's task well away from it.

End with exactly this much:

> Saved. Your reel: **"…"**. Post day: **…**.
> **Today:** …
> **Next time, open this folder and say:** what's next

Then stop. Weekly hours, platforms, goals, posting rhythm and off-limits topics wait until the second reel. Filming, tools to
install and editing wait until they get there.

## If they came for something else

| They said | Go to |
|---|---|
| I already have clips of me | `.claude/skills/edit-my-reel/SKILL.md` |
| I have a long video | `video-tools/reel-cutter/AGENTS.md` |
| I want to plan a whole week or month | `.claude/skills/plan-reels/SKILL.md` |
| I want slides | `.claude/skills/make-carousel/SKILL.md` |

## Rules

- Their answers stay in `content-calendar/data/`, which git ignores. Never commit that folder.
- No invented facts, numbers or proof.
- If they want AI avatars, generated footage or mass-made clips, say this isn't built for that.
- Don't promise followers, views or income.
