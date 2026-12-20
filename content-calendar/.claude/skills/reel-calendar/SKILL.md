---
name: reel-calendar
description: Plan a week of reels the person makes themselves - collect real ideas, choose a reel type for each, put them on days within the hours they have, and say what to write, film and edit. Use when they say "plan my reels", "content calendar", "what should I post this week", "which type of reel should this be", or want to move, finish or log a reel. Not for AI-generated or mass-made video.
---

# Reel calendar

`./reels` in this folder keeps the calendar. Run `./reels --help` for every command. Files live in `data/`.

## Plan a week

1. Run `./reels profile`. If there is no setup, follow `../.claude/skills/discover/SKILL.md` first. To plan a week it also needs
   `minutes_per_week` and `post_days`. If they're missing, ask, then save the whole setup again with `goal`, `platforms`,
   `topics` and `off_limits` if they have them. Use the number they give you. Don't cut it.
2. Run `./reels list`. Ask what happened to anything planned and not posted: keep, move or drop. No scolding, no streaks.
3. If ideas are short, ask one question at a time: "What did you build, fix, sell or get asked this week?" Write down what
   they say, in their words. Don't hand them a list of topics.
4. For each idea, pick the type with them (below), then `./reels add "<idea>" --type ID --who … --claim … --proof …`.
5. Run `./reels plan`, then `./reels work`. Read back the posting days, the total minutes and the filming groups.
6. Run `./reels show` if they want to see it.

Leave empty days empty. If the week doesn't fit their hours, suggest fewer reels, a quicker type, or one reel over two weeks,
never longer days. Don't swap a spoken reel for a silent one just to make it fit; ask. The first reel is never due today.

## Choose a type

Read `types.json`: `good_for`, `bad_for`, `prepare` and `fails_when`. Then ask, in this order:

1. Does seeing it help? Show the screen, the hands or the place.
2. Is it an opinion or a story? Their face and voice carry it.
3. Is it a real question someone asked? Answer that question.
4. What can they film today with what they have? The type they will finish wins.

Offer one choice and one alternative, with the minutes for each.

## Rules

- **Their words stay theirs.** Ask, point at gaps, and say which line lacks proof. Don't write the script, hook or
  caption unless they ask for a draft.
- **No made-up facts.** No invented numbers, results, clients or quotes.
- **Minutes are estimates.** After a few reels, ask how long one really took and use `--minutes` for the next.
- **Nothing is posted from here.** They post it, then you run `./reels posted ID --url LINK`.
- Don't promise reach. Type and timing don't guarantee views.
- Ask before planning anything on their `off_limits` list, or showing another person or a client.
- Human-made reels only. Don't plan AI avatars, synthetic voices, generated footage or mass-made clips.

To practise saying it before filming, use `../voice-training`.
