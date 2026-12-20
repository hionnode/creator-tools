---
name: podcast-reels
description: Cut vertical reels from a podcast, interview or any two-person conversation on YouTube — clips built as exchanges (question → answer → reaction) with the frame switching to whoever is talking. Use when the video is a podcast / interview / conversation / panel, when the user says "it's a podcast", "cut this interview", "take bits of the conversation", "the frame should follow the speaker", or when packed.md shows 2+ speakers. For a single-narrator video (explainer, vlog, documentary) use reel-cutter instead.
---

# Podcast Reels

Same machine as **reel-cutter** (`.claude/skills/reel-cutter/SKILL.md` — read it for the hand-off, the review page
and the hard rules; all of them apply). What changes for a conversation:

| | reel-cutter (one narrator) | podcast-reels (two or more people) |
|---|---|---|
| transcript | captions / Scribe / Whisper | **diarized**: every word carries `speaker` (`S0`, `S1`, …) |
| unit of a clip | a self-contained stretch of one voice | an **exchange**: at least one turn from each of two speakers |
| framing | the most prominent face | **the current speaker**: hard cut to whoever talks, learned per video |
| rubric | `reel-cutter/references/selection.md` | `references/conversation.md` (this skill) |

## 1 · Ingest with speakers

Speaker labels come from ElevenLabs Scribe. It is a paid API and it uploads the episode's audio, so say that to the
user and get a yes before the second command. It needs `ELEVENLABS_API_KEY` (report presence only).

```bash
python3 reel.py doctor
python3 reel.py probe --url <URL>                       # duration, language, captions
python3 reel.py fetch --video <URL> --tier 3 --provider elevenlabs --count <n> --context "<host, guest, angle>"   # background
```

Without a key, captions and local Whisper still work, but nothing labels the speakers: select exchanges from the
content, and framing falls back to the biggest face. Tell the user.

`packed.md` then shows `**S0**` / `**S1**` on every line. Work out who is who from the content (the one who asks,
thanks the guest and names the show is the host) and use real names in `why`, titles and post text — never `S0`.

## 2 · Select — exchanges, not monologues

Read `references/conversation.md`, then `packed.md` (grep windows with the `**S1**` host lines to find the questions:
they are the table of contents of a podcast). Write `candidates/candidates.json` exactly as in reel-cutter, plus:

- `"speakers": ["S1", "S0"]` — who talks, in order of first appearance inside the clip.
- `cuts` are the main tool here: trim the host's long preamble to its last, sharpest sentence, and drop the middle of
  a long answer between the claim and the punchline. Two cuts per clip at most; every edge is a line edge.

## 3 · Plan — the frame follows the speaker

```bash
python3 reel.py plan --workspace <id>
```

`plan` sees two or more speakers in `words.json` and runs speaker framing (`scripts/plan_framing.py`): it learns once
per video which face is which speaker from mouth movement (cached as `speaker_sides` in `plan/framing_plan.json`, with
the evidence), then frames the current speaker when two faces share the frame and the only face otherwise. Turns under
1.5 s ("yeah", "absolutely") never move the frame; a switch is a hard cut. Read the plan output: a line
`speaker sides not learned` means the layout defeated it (one wide shot, faces too small) — say so, and the clips fall
back to the biggest face. The candidate's framing mode shows `speaker` in the review page.

The user can take over any of it in the review page:
the *Framing* lane under the clip timeline (click a segment → speaker / face / centre, single / two-up / wide, split,
merge, auto), dragging the crop box, keys `1` `2` `W` `T` `G` `\`, and per-clip rules (min turn before a cut, cut lead,
reaction shots). Write `transcript/speakers.json` (`{"S0": "Guest name", "S1": "Host name"}`) once you know who is who —
the page labels the lane and the buttons with it. Their overrides arrive as `framing_overrides` on the candidate;
leave them alone when you revise from notes unless a note asks about framing.

Then run the **self-check** from the reel-cutter skill (`selfcheck pack` → look at the sheets → `selfcheck save --apply` → `plan`; two rounds at most) — in a conversation, `framing` means the speaker is on screen at every probe. Then `jobs done` (if a job started this), `python3 reel.py ui --video <id>` in the background, tell the user what you
proposed as exchanges ("the host asks X → the guest: Y"), and stop. Nothing renders until **Approve & cut**.

## Checks before you hand over

- Every candidate has ≥ 2 speakers inside its kept ranges, and the first spoken line is a hook (see the rubric).
- Look at 2–3 exact frames (`GET http://127.0.0.1:8765/api/reels/<video id>/frame?id=<cid>&t=<source seconds>` — a JPEG through the real crop
  and libass path — or the page's
  *exact frame*) at a question and at an answer: the crop is on the person talking and the caption is on screen.
- Diarization slips — a short line tagged to the wrong person, a word said twice across a turn edge — are fixed in the
  review page (word edits); name the ones you saw in your hand-over message.
