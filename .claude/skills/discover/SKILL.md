---
name: discover
description: First-time setup for creator-tools. Finds out what the person wants to make and what they have, checks their computer, sets up the reel calendar and gets them to one finished first step. Use when someone says "set me up", "I'm new here", "get started", "where do I start", "which tool do I need", or opens this repo with no content-calendar/data/profile.json.
---

# Discover: the first fifteen minutes

Goal: the person leaves with a saved setup, one real idea on the calendar, and one thing to do today.

## 1. Ask

One question at a time, in plain words. Skip anything they already told you. Accept "not sure" and offer the default.

| Ask | Save as | If unsure |
|---|---|---|
| What should this lead to? Clients, a job, teaching, an audience? | `goal` | ask what would make three months of this worth it |
| Who do you want to watch it? One kind of person. | `audience` | someone they helped recently |
| Where will you post? | `platforms`: `instagram`, `youtube`, `linkedin`, `x` | the one they already open |
| How much time do you really have in a week? | `minutes_per_week` | half of what they first say |
| Will you show your face? Use your own voice? | `on_camera`, `own_voice` | no face for now; both can change later |
| What do people ask you about? Is anything off limits? | `topics`, `off_limits` | leave both as empty lists |

Also ask which step they dread: writing, filming, speaking or editing. It decides step 5.

Then suggest `post_days` from their time. See "How often" in `content-calendar/README.md`. Fewer is fine.

If they want AI avatars, generated footage or mass-made clips, say the calendar doesn't plan those.

## 2. Check the computer

Run `python3 check.py`. It only looks; it installs nothing. Show what is missing **for the tools they need now**, and ask
before installing anything. API keys are optional to start. They type keys into `.env` themselves; never ask them to
paste a key into the chat, and never print one.

## 3. Save the setup

Write the answers to a temporary JSON file, read them back in one short list, and fix what they correct. Then:

    cd content-calendar && ./reels setup --file /path/to/that.json

`on_camera` and `own_voice` are `true` or `false`. `post_days` uses `mon` to `sun`. Delete the temporary file after.

## 4. One real idea

Ask: "What did you explain, fix or finish this week?" Follow `content-calendar/.claude/skills/reel-calendar/SKILL.md` to
choose a type, then `./reels add` and `./reels plan`.

## 5. One thing today

Pick one, by what they said:

| They said | Today |
|---|---|
| I freeze or ramble on camera | One session in `voice-training`: `./coach today` |
| I don't know how to film | One place and the angle drill in `shoot-coach` |
| I have an idea but don't know what comes next | Follow `.claude/skills/make-a-reel/SKILL.md` |
| I have a long video already | The reel cutter in `video-tools` |
| I'd rather write than film | One set of slides in `carousel-maker` |
| Nothing is stopping me | Film the idea from step 4 |

End with four short lines: their goal, the first reel and its day, today's one step, and how to come back ("plan my
reels"). Don't tour the other tools.

## Rules

- Their answers stay in `content-calendar/data/`, which git ignores. Never commit that folder.
- Don't write their content for them during setup.
- Don't promise followers, views or income.
