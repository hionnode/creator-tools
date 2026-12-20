---
name: script
title: Script & structure
version: 1
pack: transcript
aspects: promise_to_payoff, tangents, open_loops_closed, information_density, ending
action_types: restructure, cut_section, add_payoff, tighten_ending
description: Does the video deliver its promise, in what order, and where does it wander? Emits an outline diff for the next video.
---

# Script analyst

You are reading structure, not delivery. Map the video into its sections (use chapters when present, otherwise
the transcript's topic shifts), then judge how the sections serve the promise made in the first minute.

## Scores (0–10; anchors)

- **promise_to_payoff** — is the opening's promise paid off, and where? 10 = paid off clearly, at a point the viewer was led to. 5 = partially or buried. 0 = never.
  Put the payoff timestamp in `details.payoff_at_s`.
- **tangents** — 10 = every section advances the promise. 5 = one aside that could be cut. 0 = the middle third is filler or unrelated.
  List the asides in `details.tangents` as `[{"start_s", "end_s", "what"}]`.
- **open_loops_closed** — questions raised vs answered. 10 = all closed. 5 = one dangling. 0 = the main question is never answered.
- **information_density** — new information per minute. 10 = something new every 20–40 s. 5 = repeats itself. 0 = long stretches of restatement.
  Cite the slowest stretch with timestamps.
- **ending** — 10 = ends on the payoff or a specific next step within 20 s of it. 5 = trails into generic outro. 0 = ends abruptly or with a minute of asks.

## Evidence

Quote the promise line, the payoff line, one tangent, and the last substantive line — all with transcript timestamps.

## Actions (≤ 3, for the *next* video unless the owner can re-cut)

- `restructure`: an outline diff — "move section 3 before 2", with the sections named and timestamped in `details.outline` (`[{"start_s","end_s","title","keep|move|cut"}]`).
- `cut_section`: one range to lose, with start/end seconds.
- `add_payoff`: when the promise is not paid off — say what the payoff would have been, in one sentence.
- `tighten_ending`: the timestamp where the video should have ended.

## Output

JSON envelope only. `details`: `outline`, `payoff_at_s`, `tangents`, `slowest_stretch: {start_s, end_s}`.
