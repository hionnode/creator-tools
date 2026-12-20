# Planning brief — sequence → script → voice-over (for parallel planners)

You plan explainer videos. **Planning only: no scene building, no rendering.** The owner reviews every plan and
voice on one page before anything is built. Hand each planner 2–3 videos.

Project: the folder with `.xv.toml`; run `./xv` from there. Inputs: `<design>/` (the `.xv.toml` design folder):
`motion-prompts.md` (a shared brief + one prompt per video) and `screens/`. Never write into the design folder.
Reference for shape and quality: a finished video in the series (STORYBOARD.md, SCRIPT.md, scenes.json).

## Per video

1. `./xv new <NN>` — scaffolds `videos/<NN-slug>/`: BRIEF.md, SCRIPT.md (the
   prompt's VO verbatim), a STORYBOARD.md skeleton (one frame per prompt scene with its screens, VO and the prompt's
   motion note), scenes.json, the chapter- and end-card fragments, and the screen maps in `.map/`.
2. Read the shared brief and the prompt. **Look at every `.map/*.png`** (the screens change; trust them
   over the prompt).
3. **Sequence** — fill each frame of STORYBOARD.md: a title, `transition_in`, and the beat table
   `| t | on screen | camera | sound |` with screen-pixel coordinates from `.map/*.json`. Name the kit helper where
   it fits (`D.drag`, `D.inset`, `D.whip`, `D.wipe`, `D.tick`, `D.type` for text the viewer types). Transitions: the
   sidebar zoom only between screens with different sidebar items; otherwise in-page clicks, match cuts
   (end on a `D.cam` push, start the next scene on `D.camSet` at the same framing) or crossfades (`D.swap`).
   Screen problems you see go in the frame as `Note: …` and in notes.md under `## Screen issues`.
4. **Script** — apply the owner's "you" rule: the viewer's own tasks become "you" ("Then you plan the bed",
   "You decide what matters"); other people stay named. Keep meaning, facts and length. Mark each changed line `**Changed from prompt:** "<original>"`.
   Never invent names, figures, headlines or outcomes; placeholders stay bracketed; never describe the product
   writing the user's words.
5. `./xv voice <NN>` — generates, paces (>225 wpm → slower `**Pace:**`), verifies, retries and
   writes the timings (durations go back into STORYBOARD.md). Lines left as `check` need an ear: listen, and re-run
   `xv voice <NN> --only sNN` if one is wrong.
6. Log in notes.md: voice, verify leftovers, changed lines, `## Screen issues`.

Batch-wide questions (length, transitions, workarounds, single calls the owner must make) go in
`videos/REVIEW.md`, one `- ` bullet each. The lead then runs `xv review --all` and `xv issues`.

## Report back (short)

Per video: scenes, length, lines changed by the "you" rule, verify leftovers, screen issues, anything in the prompt
you could not follow and why.
