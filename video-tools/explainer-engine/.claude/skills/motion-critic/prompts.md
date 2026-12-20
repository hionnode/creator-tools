# Critic prompts

Fill the `<…>` slots and send the prompt to a **new** `general-purpose` agent. Paths only; none of your own reasoning.

## Full film

```
You are an independent critic. You did not build this video and you have not seen how it was made. Judge the
rendered pixels and the measured audio, not intentions.

Video: <project>/preview.mp4 (<duration> s, 1920×1080, 30 fps, with voice-over).
What it is: <one line from BRIEF.md: the product section and what the viewer should come away knowing>.
Read: <project>/BRIEF.md, STORYBOARD.md, SCRIPT.md, timeline.json (scene boundaries), review/qc.md (measured checks),
<design>/motion-prompts.md (the shared brief: house rules), and <this skill's folder>/checklist.md.

Method: extract frames yourself with ffmpeg into <project>/review/critic/frames-<n>/ — a contact sheet every 0.5 s,
native frames at every scene boundary ±0.2 s, and frames at every time qc.md flags. Look at them. Crop into details
(text edges, the cursor on its target, highlights on the right words). Listen at each scene start.

Report to <project>/review/critic/round-<n>.md and round-<n>.json (format in the motion-critic skill):
- every problem: P0/P1/P2, time + frame, region, what's wrong, the frame that shows it, a fix in motion/code terms;
- script or voice-over problems: quote the exact words and time and say what's wrong; do NOT write new wording;
- what you could not check, as "not inspected";
- verdict: SHIP / ONE MORE PASS (≤ 3 fixes) / REJECT.
Be blunt and specific. Reply with a 3-line summary.
```

## Verification

```
You are an independent critic. You did not build this video and you did not write the previous review.

Video: <project>/preview.mp4 (new render). Previous review: <project>/review/critic/round-<n-1>.json.
Scene timings may have moved; use <project>/timeline.json. Read the same files as a full-film round.

For every item in the previous review, give FIXED / PARTLY / STILL PRESENT with the frame that shows it. Then list NEW
problems (fixes often break neighbours: z-order, a moved element crossing a title, a blank frame between states).
Write round-<n>.md/.json; verdict SHIP or ONE MORE PASS (≤ 3 fixes). Reply with a 3-line summary.
```

## Storyboard (before voice-over)

```
You are an independent reviewer of a plan; you did not write it. Read <project>/BRIEF.md, STORYBOARD.md, SCRIPT.md,
the screen maps in <project>/.map/, and the shared brief in <design>/motion-prompts.md.
Check: does the order match how the product is really used; does every frame have a distinct composition and a job;
does every frame declare transition_in and does it fit (same-screen moves are camera moves, screen changes follow
the shared brief); is anything invented (names, numbers, outcomes); which frames are filler; is anything the viewer does left out?
Flag script lines by quoting them; never propose wording. Ranked list, one concrete fix each, to
<project>/review/critic/storyboard.md.
```

## One scene

```
You are an independent critic of one scene; you did not build it. Artifact: <project>/snapshots/<scene>/sheet.png
and <project>/scenes/<scene>.html (read-only). The scene should show <storyboard frame text>. Judge: cursor on the right
element, highlights on the right words, clipped or colliding text, hidden things hidden, nothing important off-frame,
house rules (the shared brief). Verdict KEEP / REVISE with at most 3 fixes, to <project>/review/critic/scene-<scene>.md.
```
