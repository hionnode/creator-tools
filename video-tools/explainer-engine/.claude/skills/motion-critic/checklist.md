# Critic checklist

Mark every line checked, a problem (with severity), or not inspected. A clean render still gets judged: "no bugs" is
not "good".

## Hard rules (any failure is P0)
- No invented names, numbers, quotes, headlines or outcomes; placeholders stay bracketed or grey bars.
- The product never writes the user's words for them on screen; text appears only as the viewer typing.
- No control the screen draws disabled is clicked. UI is never rotated or skewed (loading spinners excepted).
- No real likeness beyond the provided assets. No broken frame, blank frame or one-frame pop (see qc.md).
- Every on-screen fact traces to a source line or a claims-ledger row (the story step's proposal table); a
  quoted voice line is word-for-word the source. A reconstruction of a real page is labelled and carries no real logo.

## Story (skip for pure product walkthroughs)
- The thesis lands by the second beat; each frame serves one spine idea (the delete test).
- Pieces are revealed when the voice reaches them, not all in the first quarter.
- Highlights are swept on, never pre-applied; a keyword is never zoomed to fill the frame; a count's suffix lands after
  the number.

## Owner rules
- The voice speaks to the viewer ("you …"); other people stay named.
- Every step the viewer does is shown (including the unglamorous ones).
- Length follows the voice; no long silent stretches.

## House look (the shared brief in motion-prompts.md; these are the kit's defaults)
- Paper ground, screens at about 118 %, push-ins only to the EMPHASIS area, up to 180 %.
- Colour roles respected: red = decisions, blue = work in progress, green = done, amber = waiting.
- Cursor paths are eased arcs; a click is a short press plus a ring.
- Springs with a small settle, no bounce; staggers of 60–90 ms.
- Highlighter on quoted lines.
- Chapter card 2 s max; end card with the next section.

## Storyboard fidelity
- Frames in the planned order. Each frame reaches its EMPHASIS.
- Each boundary uses its declared `transition_in`.
- The right screen for each line of VO.

## Motion (between and within scenes)
- **Holds:** nothing important sits still longer than the reading needs; qc.md's longest holds are justified.
- **Collisions:** no text over text, including mid-transition; overlays cleared before a screen swap.
- **Handoffs:**
  - an element carried across a cut lands where the next scene has it (no jump);
  - one wipe direction and one title position through a run of similar shots;
  - the outgoing title leaves before a wipe.
- **Speed:** moves land readably, then leave faster; no constant drift. No two big moves competing; at most one
  "look here" moment at a time.
- **Empty frame:** no blank paper waiting for the next element; frame 0 is a finished composition.
- **Real-object moves** (a page turn, a fold, a stamp): extract the frames and plot the value per frame. The
  fast part, the dwell and the landing sit where the reference's do, with no dip-and-recover the reference doesn't have.
  The camera stays still during the move, and contact is dead still (no bounce the real object doesn't have).
- **Act changes:** no near-black frames when the stage is light (sample the minimum luma around each act change).

## Type and legibility
- Every settled text readable at phone size; nothing clipped by the frame or a card.
- Highlights sit on the exact words; captions (2 lines max, bottom centre) never cover the EMPHASIS.
- No font fallback: a serif where the house sans should be means a family isn't bound (headless Chrome turns
  `-apple-system` into Times).
- **Colour:** sample settled backgrounds and key colours in the decoded file against the brand tokens (the encode can
  shift them).
- **On mute:** by the end, a first-time viewer can say what this is and the one next action; the end card or call to
  action stays readable for ≥ 1.5 s at phone size.

## Audio
- VO and picture in sync at every scene start (the line matches the screen showing).
- SFX: one soft whoosh per real screen change, clicks only on real clicks, a stamp only on gates. None louder than
  the voice; none masked into mush.
- Loudness, true peak and loudness range as measured in qc.md; music (if any) sits well under the voice.
- New or replaced sound files have passed `./xv sfx-screen` for their role. With music: no effect peaks more than
  ~6 dB over the music around it, and an effect over a dead stop is still audible.

## Not inspected (say so)
Anything checked only on stills (smoothness, easing), only at sampled times (audio sync), or not at all.
