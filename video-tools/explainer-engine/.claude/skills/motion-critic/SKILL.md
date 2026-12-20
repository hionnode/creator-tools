---
name: motion-critic
description: Independent review rounds for a rendered explainer or motion video, run by a fresh sub-agent that did not build it. Use after `xv render NN --draft` and `xv qc NN`, before the owner sees a preview; also for a storyboard review before building, or when the user asks to "critique", "review the render", "run a critic round" or "verify the fixes". Defines how to spawn the critic, what it may and may not see, the report format (P0/P1/P2, frame evidence, not inspected), verification rounds and the ledger.
---

# Motion critic: an independent review of the render

The builder never grades its own work. After the measured checks (`xv qc`), a **fresh** critic looks at the actual
render, finds problems, and a **new** critic verifies the fixes. The owner still reviews everything afterwards; the
critic only filters what reaches them.

## When

| round | when | artifact |
|---|---|---|
| storyboard | optional, after the plan, before `xv voice` | STORYBOARD.md + BRIEF.md + the screen maps |
| scene | optional, for one hard scene | `snapshots/<scene>/sheet.png` + a short `xv shots` proof |
| full film | **every video**, after `xv render NN --draft` and `xv qc NN` | `preview.mp4` |
| verification | after fixing a full-film round | the new `preview.mp4` + the previous report |

Default budget: one full-film round + one verification round. More only when a verification ends ONE MORE PASS
with a P0, or the owner asks. Stop at SHIP, or when what's left is cosmetic.

## How to spawn the critic (the part that makes it independent)

- Use the Agent tool with `subagent_type: "general-purpose"`. **Never `fork`**: a fork inherits the builder's
  context and reasoning, which defeats the review. A **new** agent for every round; never SendMessage a previous
  critic to verify its own list.
- Give it **paths only**, filled into a prompt from `prompts.md`:
  - the render;
  - `review/qc.md`;
  - BRIEF.md, STORYBOARD.md, SCRIPT.md;
  - `timeline.json`, for scene boundaries;
  - `<design>/motion-prompts.md`, the shared brief (the house rules);
  - this skill's `checklist.md`;
  - for verification, the previous round's report.
- **Never** give it your reasoning, what you intended, or a list of what you think you fixed. It must find things
  itself.
- The critic writes its report to `review/critic/round-<n>.md` and `round-<n>.json` in the project and replies
  with a 3-line summary.

## What the critic does

1. Extracts frames itself:
   - a contact sheet every 0.5 s (`ffmpeg … fps=2,scale=480:-1,tile=6x5`);
   - native frames at each scene boundary from `timeline.json`, ±0.2 s at 30 fps (dense windows around every
     transition);
   - frames at the times `qc.md` flags.
2. Goes through `checklist.md` (house rules, owner rules, hard rules, storyboard fidelity, motion, type, audio,
   captions).
3. Reports every problem with:
   - severity, **P0** (wrong or unsafe: an invented number, a disabled control clicked, a broken frame, text over
     text), **P1** (clearly visible craft problem) or **P2** (polish);
   - timestamp and frame number;
   - screen region;
   - what is wrong;
   - evidence (which frame shows it);
   - a fix in motion or code terms.
4. Lists what it could **not** check as `not inspected` (e.g. "audio sync: listened only at scene starts"; "stills
   cannot prove motion smoothness").
5. **Script and VO:** it may flag a line (quote the exact words and the time: mismatch with the screen, wrong
   pace, a placeholder read aloud), but it **never writes replacement text**. The writer writes (assist, don't write).
6. Ends with a verdict: **SHIP**, **ONE MORE PASS** (at most 3 fixes named), or **REJECT** (a P0 that needs re-planning).

In a verification round it marks each previous item **FIXED / PARTLY / STILL PRESENT** with evidence, and then lists
new problems (fixes often break a neighbour: z-order, a moved element crossing a title).

## After a round (the builder)

- Fix P0s, then the highest-impact P1s. Change nothing the critic didn't raise unless a fix requires it.
- `xv shots` for each touched scene → `xv build NN` → `xv render NN --draft` → `xv qc NN` → the next critic round.
- The **orchestrator** (the session that spawned the critic, not the critic and not a builder) appends one row to
  `review/critic/LEDGER.md` per round (format below) and tells the owner the latest verdict with the preview.

## Ledger format (`review/critic/LEDGER.md`)

```
| round | artifact | verdict | top findings (P0/P1) | changes made | qc after |
|---|---|---|---|---|---|
| 1 full | preview.mp4 @ 18:10 | ONE MORE PASS | P0 s04 12.3 s card text over title; P1 s02 hold 1.8 s on empty paper | s04 title exits before card; s02 push-in added | holds max 1.1 s, pops 0 |
| 2 verify | preview.mp4 @ 18:42 | SHIP | 2 FIXED, 0 new | — | same |
```

## JSON shape (`round-<n>.json`)

```json
{"round": 1, "kind": "full", "artifact": "preview.mp4", "verdict": "ONE MORE PASS",
 "items": [{"id": "r1-01", "severity": "P0", "t": 12.3, "frame": 369, "region": "centre", "category": "type",
            "finding": "card text overlaps the section title", "evidence": "frames 365–372", "fix": "title exits before the card enters"}],
 "verified": [{"id": "r0-02", "status": "FIXED", "evidence": "frame 210"}],
 "not_inspected": ["audio: listened at scene starts only"]}
```
