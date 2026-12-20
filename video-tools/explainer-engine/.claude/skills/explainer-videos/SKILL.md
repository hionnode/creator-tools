---
name: explainer-videos
description: Make product explainer videos (motion design + voice-over) from a design folder of HTML screens and prompts, rendered locally with HyperFrames. Use when the user asks to make, plan, fix or render an explainer video with the explainer engine (./xv), one video or a batch, or pastes a prompt from a design folder's motion-prompts.md.
---

# Explainer videos: motion design + voice-over from design screens

The engine is the folder that holds `xv.py`. A project that uses it declares its series and design folders in `.xv.toml`
and calls it as `./xv` from the project's root (the engine's `example/` is one). This skill makes videos from voice-over
the owner approves: the owner writes the words, the engine never does. "The owner" is the person who asked for the video.
The engine's `README.md` documents each tool behind `./xv`; `$ENGINE` below means the engine folder.

## Inputs

`<design>/` (the `.xv.toml` design folder): `motion-prompts.md` (a shared brief, then one prompt per video: screens, time
range, voice line, motion), `screens/*.html` (1440×900 product UI; they can change under you), `assets/` if the screens
use images. Never write into the design folder.

If the HyperFrames skills are installed, invoke `hyperframes` before the first build in a session.

## The pipeline (one video)

The order is fixed: **plan → sequence → script → voice-over → owner review → build → draft → qc → critic → preview → final.**

| step | command | what you do |
|---|---|---|
| 0 story | — | For anything that explains (an article, a topic, a section): `briefs/story.md`. Audience, thesis, spine, one named structure, and a proposal table whose every row names its source line. |
| 1 plan | — | Read the shared brief and the prompt. A short plan in chat (scenes, screens, how each enters, the voice, open questions). **Wait for approval.** |
| 2 scaffold | `xv new NN` | Creates `videos/<NN-slug>/`: BRIEF, SCRIPT (VO verbatim), STORYBOARD skeleton, scenes.json, card fragments, `.map/`. Look at every `.map/*.png`. |
| 3 sequence | — | Fill each STORYBOARD frame: title, transition, beat table `| t | on screen | camera | sound |` in screen px. |
| 4 script | — | The "you" rule (below); mark each reworded line `**Changed from prompt:** "<original>"`. |
| 5 voice | `xv voice NN` | Generate → pace (>225 wpm gets a slower `**Pace:**`) → verify → retry → timings. Listen to anything left as `check`. |
| 6 review | `xv review NN` (or `--all`) | **Checkpoint.** Put open decisions in `REVIEW.md`; tell the owner what to review and how (below). |
| 7 feedback | `xv feedback pasted.txt` | Splits the owner's pasted text into each video's FEEDBACK.md and lists the CHANGE items. Revise only those; re-voice with `xv voice NN --only sNN`. |
| 8 build | `xv shots NN <scene> t,t,…` per scene, then `xv build NN` | Write `scenes/<id>.html` with the kit; read every sheet. `build` = stale-screen check + fragment lint + assemble + `hyperframes check` (must pass). |
| 9 draft | `xv render NN --draft` | Draft render + loudness + captions → `preview.mp4` + a frame sheet. |
| 9a qc | `xv qc NN` | Measured checks (`qc.py`): longest hold, frozen share, one-frame pops, loudness / true peak / loudness range, a declared `transition_in` on every storyboard frame. Default preset `explainer`. Fix failures before the critic. |
| 9b critic | — | **The `motion-critic` skill:** a fresh `general-purpose` agent (never a fork) gets paths only and writes `review/critic/round-<n>`. Fix P0s and top P1s, re-render the draft, `xv qc`, then a **new** critic verifies. Stop at SHIP (default: one round + one verification). |
| 9c preview | — | Show the owner `preview.mp4` with the critic's last verdict and the ledger (`review/critic/LEDGER.md`). |
| 10 final | `xv render NN` | Delivery quality → `final.mp4`. Renders queue behind each other (a file lock), so start them as videos finish. |
| any time | `xv status` · `xv issues` · `xv sheet NN` | Where every video is; the design-screen issues list; a frame sheet of a render. |

**Telling the owner what to review (every checkpoint):** what (the decisions at the top; per frame: right words,
right screen, right order; "was:" lines show rewording; "Listen for" flags), how (open the page, play the clips,
mark OK / Change with a note, **Copy feedback**, paste it here), and that nothing is built until they approve.

With `runs = "<dir>"` in `.xv.toml`, every `xv` command on a video is logged to that folder (`runlog.py`).

## A batch (the overview first, then sections in parallel)

1. Build the overview (00) alone first: it locks the look and the owner's rules.
2. Plan in parallel: `xv new` each video, then give planners 2–3 videos each with `briefs/plan.md` (this folder).
3. One review for all: batch questions in `videos/REVIEW.md`, `xv review --all`, `xv issues` for the
   design folder, `xv feedback` on the pasted result.
4. Build in parallel: builders get 2 videos each with `briefs/build.md`; `xv build` must pass per video.
5. Draft renders, then `xv qc --all`, then one critic per video (`motion-critic`; critics can run in parallel, each a
   new agent). Builders fix from the critic's report (`briefs/build.md`, "Fix rounds"). Then the owner, then
   `xv render --all` (queued), `xv status` until every final is fresh; spot-check with `xv sheet`.
6. If the voice changes after building (pace, wording), `briefs/refit.md`: `xv build` lists the dead `SAY` phrases.

**Other motion pieces** (a social teaser, bumper, one-shape UI film, typographic statement): brief the builder with
`briefs/prompt-shape.md` (inputs → direction + banned list → states on a grid → build contract → show the plan before
code).

## Defaults (change them when the owner says so)

- **Voice:** Sarvam bulbul:v3, the speaker in `.xv.toml`, pace **1.0**.
- **Speak to the viewer:** their own tasks are "you" ("Then you plan the bed. Every choice is yours."); other people stay
  named.
- **Show every step the viewer does**, including the unglamorous ones.
- **Never click a control the screen draws disabled; never rotate or skew UI** (loading spinners excepted).
- **Length follows the voice**: a section usually runs 0:40 to 1:20, an overview about 2:20.

## Hard rules

- **Placeholders stay placeholders:** `[Reviewer]`, `[n]`, `[values]` stay bracketed or become grey bars. Never
  invent names, figures, headlines or outcomes.
- **No real likenesses** beyond the frames in `assets/`.
- **The writer writes:** you never draft voice-over, and never show the product writing the user's words for them
  (`D.type` is for text the viewer types).
- **Outputs** go under `videos/`. Never edit the engine or the design
  folder; report screen problems (`xv issues` → `videos/screen-issues.md`).
- Only ever report that `SARVAM_API_KEY` is present, never its value.
