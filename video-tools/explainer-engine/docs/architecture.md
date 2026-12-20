# How the explainer engine works

A project uses the engine through its `.xv.toml` and `./xv` wrapper (see `../example/`). This file describes how a video
goes from a prompt in the project's design folder to a rendered, captioned, loudness-normalised `final.mp4`. The steps
for Claude Code are in `.claude/skills/explainer-videos/SKILL.md`; the command list is in `README.md`. "The owner" means
the person who approves the video.

## Contents

1. [The system at a glance](#1-the-system-at-a-glance)
2. [The pipeline, stage by stage](#2-the-pipeline-stage-by-stage)
3. [Files: what each stage reads and writes](#3-files-what-each-stage-reads-and-writes)
4. [The voice-over loop](#4-the-voice-over-loop)
5. [Timing model](#5-timing-model)
6. [A scene: fragment → composition](#6-a-scene-fragment--composition)
7. [The runtime composition (layers and camera)](#7-the-runtime-composition-layers-and-camera)
8. [The kit](#8-the-kit)
9. [Checks: lint, headless run, hyperframes check](#9-checks-lint-headless-run-hyperframes-check)
10. [Render and finish](#10-render-and-finish)
11. [People and agents: checkpoints and parallel work](#11-people-and-agents-checkpoints-and-parallel-work)
12. [Rules that shape the tools](#12-rules-that-shape-the-tools)
13. [Known limits](#13-known-limits)

## 1. The system at a glance

```mermaid
flowchart LR
  subgraph design["example/design (read-only)"]
    MP[motion-prompts.md]
    SC[screens/*.html]
  end
  subgraph studio["explainer-engine"]
    XV[xv.py]
    TOOLS[*.py]
    KIT[kit/]
    SK[.claude/skills/explainer-videos/]
  end
  subgraph ext["external"]
    SV[Sarvam TTS + STT]
    HF[HyperFrames CLI + Chrome]
    FF[ffmpeg / ffprobe]
  end
  OUT["example/videos/NN-slug/"]
  CC[Claude Code + sub-agents] -->|runs| XV
  SK -->|procedure, briefs| CC
  XV --> TOOLS
  design --> TOOLS
  TOOLS --> SV
  TOOLS --> HF
  TOOLS --> FF
  KIT --> OUT
  TOOLS --> OUT
  OWNER((owner)) -->|review page: OK / Change| CC
```

| part | where | role |
|---|---|---|
| design folder | `<project>/design/` | the product's screens (1440×900 HTML), the prompts (a shared brief, then one prompt per video with its voice lines); the engine never edits it |
| CLI | `xv.py` | one command per stage; stdlib; calls the tools below |
| tools | `*.py` | screen maps, voice, timings, review page, assembly, SFX, finishing, batch render |
| kit | `kit/` | the shared look and animation helpers (`desk.js`, `desk.css`), fonts, SFX, a demo project |
| skill | `.claude/skills/explainer-videos/` | the procedure, the owner's rules, and the briefs for parallel planners / builders |
| projects | `<project>/videos/<NN-slug>/` | one HyperFrames project per video; everything generated lives here |
| external | Sarvam, HyperFrames, ffmpeg, Chrome | TTS/STT; composition runtime and renderer; audio/video processing; headless browser |

## 2. The pipeline, stage by stage

```mermaid
flowchart TB
  A["1 plan (chat)"] --> B["2 xv new NN<br/>scaffold"]
  B --> C["3 sequence<br/>beat tables"]
  C --> D["4 script<br/>the 'you' rule"]
  D --> E["5 xv voice NN<br/>generate · pace · verify"]
  E --> F{"6 owner review<br/>xv review"}
  F -->|"Change (xv feedback)"| C
  F -->|approved| G["7 scenes<br/>xv shots per scene"]
  G --> H["8 xv build NN<br/>lint · assemble · check"]
  H -->|fails| G
  H --> I["9 xv render NN --draft<br/>preview.mp4"]
  I --> J{"owner watches"}
  J -->|timestamps| G
  J -->|approved| K["10 xv render NN<br/>final.mp4"]
  classDef gate fill:#B5305C,color:#FFFFFF,stroke:#B5305C
  class F,J gate
```

The two red diamonds are the owner's checkpoints: nothing is built before the plan and voice are approved, and
nothing ships before the preview is. Everything else is either a command or a job for Claude Code.

| stage | command | reads | writes |
|---|---|---|---|
| scaffold | `xv new NN` | the prompt (both prompt formats), `screens/` | `BRIEF.md`, `SCRIPT.md` (VO verbatim), `STORYBOARD.md` skeleton, `scenes.json`, `scenes/card-title.html`, `scenes/end-card.html`, `.map/`, `notes.md`, the HyperFrames scaffold |
| sequence, script | — (Claude Code) | `.map/*.png`, prompt, storyboard | beat tables, the "you" rewrite marked `**Changed from prompt:**` |
| voice | `xv voice NN` | `SCRIPT.md` | `vo/*.wav`, `vo/verify.json`, `vo/timings.json`, `timeline.json`, durations back into `STORYBOARD.md` |
| review | `xv review NN` / `--all` | storyboard, voice, maps, `REVIEW.md` | `review.html` / `review-all.html` |
| feedback | `xv feedback file` | the owner's pasted text | `FEEDBACK.md` per video (and one for the batch) |
| scenes | `xv shots NN id t,t` | fragment, maps, timeline | `compositions/<id>.html`, `snapshots/<id>/sheet.png` |
| build | `xv build NN` | all fragments | `compositions/`, `index.html`, `kit/`, `assets/`, `cues.json`, `.check.json` |
| render | `xv render NN [--draft]` | the built project | `renders/*-raw.mp4`, `preview.mp4` / `final.mp4`, `captions.ass`, `.render.json`, `snapshots/final/sheet.png` |
| status | `xv status` · `xv issues` · `xv sheet` | every project | a table; `screen-issues.md`; frame sheets |

## 3. Files: what each stage reads and writes

```
<project>/videos/
├── REVIEW.md            batch decisions for the combined review page
├── FEEDBACK.md          the owner's batch-level answers (xv feedback)
├── review-all.html      one review page for many videos
├── screen-issues.md     design-screen problems, collected by xv issues
├── renders.log          one line per render (render_batch.py)
└── 07-watering-plan/
    ├── BRIEF.md         intent, rules, voice (HyperFrames brief format)
    ├── STORYBOARD.md    the sequence: one "## Frame N" per scene with a beat table
    ├── SCRIPT.md        the voice-over, one "## Line N" per voiced scene (+ **Pace:**, **Changed from prompt:**)
    ├── scenes.json      scene order and timing knobs (lead / hold / tail / fixed / captions)
    ├── notes.md         the log: decisions, verify leftovers, "## Screen issues", build notes
    ├── FEEDBACK.md      the owner's review of this video
    ├── .map/            <Screen>.png + <Screen>.json (element and word boxes) + _sources.json (fingerprints)
    ├── vo/              s01.wav …, s01.txt …, voice.json, timings.json, verify.json, takes/
    ├── timeline.json    per scene: start, duration, vo_start, vo_local, vo_duration, text (+ timeline.js)
    ├── scenes/          the authored fragments: one <id>.html per scene (the only hand-written code)
    ├── compositions/    generated sub-compositions (screen markup + fragment + kit wiring)
    ├── index.html       generated master: host slots, voice clips, SFX cues
    ├── kit/ assets/     copied by assemble.py (the kit; the design images the screens use)
    ├── .check.json      last hyperframes check result (xv build)
    ├── snapshots/       per-scene sheets (xv shots), final/ sheet (xv render)
    ├── renders/         raw renders
    ├── preview.mp4      draft, loudness-normalised, captioned
    ├── final.mp4        delivery quality, loudness-normalised, captioned
    ├── .render.json     fingerprint of what the render was made from
    └── review/          qc.json + qc.md (xv qc); critic/round-<n>.md|json + LEDGER.md (motion-critic skill)
```

Only `STORYBOARD.md`, `SCRIPT.md`, `scenes.json`, `notes.md` and `scenes/*.html` are written by hand (by Claude Code).
Everything else is generated, so a project can be rebuilt from those five plus the design folder.

## 4. The voice-over loop

```mermaid
flowchart TB
  S[SCRIPT.md line] --> G[Sarvam bulbul:v3<br/>speaker shubh, pace]
  G --> W{wpm > 225?}
  W -->|yes| P["write **Pace:** 0.85 → 0.8<br/>into SCRIPT.md"] --> G
  W -->|no| V["STT round trip<br/>saaras:v3 transcribe → translit"]
  V --> N[normalise both sides<br/>contractions · UK/US · numbers ·<br/>possessives · acronyms]
  N --> C{real differences?}
  C -->|none| OK[ok]
  C -->|only KNOWN_STT pairs| STT["stt (accent/STT limit)"]
  C -->|yes, tries left| G
  C -->|yes, no tries left| CHK["check: keep the best take,<br/>a person listens"]
```

- Sarvam TTS is not deterministic: a retry often fixes a slurred or dropped word, so the loop keeps every take in
  `vo/takes/` and keeps the one with the fewest differences.
- `KNOWN_STT` lists pairs the STT mishears on every take of a clean clip ("cart" → "card"). They are reported as `stt`, not as failures.
- The `transcribe` mode answers in Latin script where `verbatim` sometimes answered in Devanagari; `translit` is the
  fallback.

## 5. Timing model

Durations follow the audio; the storyboard's times are only guides.

```mermaid
flowchart LR
  L["lead<br/>0.4 s"] --> A["voice clip<br/>(measured)"] --> H["hold<br/>(gates 0.8 s)"] --> T["tail<br/>0.9 s: breath + transition"]
```

- `scenes.json` gives per scene `lead` / `hold` / `tail`, or `fixed` for a card (chapter 1.8 s, end 3 s). `timeline.py`
  sums them into `timeline.json` and writes the durations back into `STORYBOARD.md`.
- Inside a scene, beats land on words: `SAY("phrase")` returns the scene-local time the phrase is spoken. It maps
  the phrase's character position onto the clip's speech-only time (silences found with ffmpeg `silencedetect`),
  so a beat follows the pauses of the real delivery. When a line is reworded, every `SAY` in its scene must still
  quote it exactly: the lint catches the ones that don't.
- An overlay scene (`<!-- overlay: 0.5 -->`, used for chapter cards between scenes) starts 0.5 s early and ends
  0.5 s late on track 2, over its neighbours.

## 6. A scene: fragment → composition

```mermaid
sequenceDiagram
  participant F as scenes/s03-pin.html (fragment)
  participant X as xv shots / build
  participant A as assemble.py
  participant B as headless Chrome (harness)
  participant C as compositions/s03-pin.html
  participant I as index.html
  X->>X: lint fragment (SAY phrases, t=0 sets, rotation, layout tweens)
  X->>A: --only s03-pin --shots 0.5,3,6 (or the whole project)
  A->>A: inline the real screen markup, MAP boxes, timing constants, SPOKEN map
  A->>C: write the templated sub-composition
  A->>B: load it unwrapped with GSAP + kit
  B-->>A: script errors (fail here) · SFX cues the helpers recorded · timeline length
  A->>A: optional: seek + screenshot → snapshots/s03-pin/sheet.png
  A->>I: (whole project) host slots, voice <audio>, SFX <audio> in free lanes
```

A fragment is small: a `<!-- screens: A, B -->` header, optional `<style>`, optional `<!-- stage -->` (screen px)
and `<!-- root -->` (frame px) markup, and one `<script>` that fills a paused GSAP timeline `tl` using the kit `D`.
Scope inside the script: `tl`, `D`, `MAP`, `DUR`, `VO`, `VO_LEN`, `SAY`, `$`, `OV`.

## 7. The runtime composition (layers and camera)

```mermaid
flowchart TB
  R["#scene-id (sub-composition root)"] --> DR[".dk-root  paper ground"]
  DR --> P[".dk-paper  grain + vignette"]
  DR --> CAM[".dk-cam  the camera: x, y, scale (origin 0 0)"]
  CAM --> DRI[".dk-drift  slow ambient scale"]
  DRI --> SP[".dk-stagepos  1700×1062 at (110, 9), shadow"]
  SP --> ST[".dk-stage  1440×900 at scale 1.18"]
  ST --> S1[".dk-screen A  (real screen markup)"]
  ST --> S2[".dk-screen B  (hidden until swapped)"]
  ST --> OV[".dk-over  overlays in screen px: highlights, outlines, glows, D.add, cursor"]
  DR --> RL["root-layer markup (frame px): cards, lines"]
```

- **Screen pixels everywhere.** Fragments address the 1440×900 design file; the stage places it at 118 %, and the
  camera converts a focus point and zoom `k` into a clamped translate + scale, so a push onto an edge (the sidebar)
  lands the same way in every scene. The cursor lives in the overlay layer and counter-scales with the camera.
- **Overlays sit above every screen layer**: when screens swap, marks must be cleared (`D.swap(…, {clear: true})`).
- **The house transition** (`sidebarOut` → cut → `sidebarIn`): push onto the next screen's sidebar item at ×1.8,
  cut, pull back. It only works between screens with different sidebar items; inside one page, scenes join on match
  cuts (`D.cam` push → `D.camSet` at the same framing), crossfades or in-page clicks.

## 8. The kit

`kit/desk.js` exposes `Desk.scene(root, MAP)` → `D`. Every helper takes the timeline and a scene-local
time and adds seek-safe tweens (explicit from/to, no clocks, no randomness). The full list is in
`README.md`; by area:

| area | helpers | why it exists |
|---|---|---|
| find | `find`, `exact`, `block`, `box`, `lines`, `screen` | animate the real markup by its text; boxes come from the map, never measured at render time |
| camera / cursor | `cam`, `camSet`, `ambient`, `cursorAt`, `move`, `click`, `drag` | the viewer's eye and hand; eased arcs, never teleports |
| marks | `hl`, `outline`, `glow`, `pulse`, `lift`, `tick`, `stamp` | the house devices: highlighter for quotes and sources, red for decisions, blue for work in progress |
| change | `stagger`, `reveal`, `wipe`, `type`, `count`, `spin`, `toast`, `fly`, `add` | arrivals and state changes without redrawing the UI |
| screens | `swap`, `whip`, `inset`, `sidebarOut`/`In`, `clearOverlays` | moving between screens and states |
| cards | `chapterCard`, `endCard` | one look for every video in the series |
| shapes / paths | `shape`, `burst`, `alongPath` | annotation marks (cross out, tick, equals), an accent on a real event, and routes that move |
| text | `textIn` | titles, quotes and hooks arriving by letter, word or line, without changing a word |
| timing | `keys`, `keysEase` | real-object moves (page turns, folds, stamps) that copy measured timing instead of a stock ease |
| plumbing | `init`, `allowOverlap`, `sfx` | frame-0 correctness, deliberate layering for `check`, SFX cues |

`xv kit-demo` rebuilds `demo-render/` from `kit/demo/` (fragments that use every helper) and saves a
sheet per scene: the regression check after any kit change.

## 9. Checks: lint, headless run, hyperframes check

```mermaid
flowchart LR
  S0["screens fingerprint<br/>(_sources.json)"] -->|changed| W0[warn: remap, re-check]
  F[fragment] --> L[xv lint]
  L -->|error| X[stop]
  L --> A[assemble: headless run]
  A -->|script error| X
  A --> HC[hyperframes check<br/>lint · runtime · layout · contrast]
  HC -->|fail| X
  HC --> OK[.check.json passed]
```

| check | catches | where |
|---|---|---|
| stale screens | the design folder regenerated after mapping | `screen_map.py --stale`, `xv build` |
| fragment lint | `SAY` phrases missing from a reworded line; `tl.set(…, 0)`; `Math.random`/clocks; `repeat: -1`; layout-property tweens; rotation of UI; DOM measuring | `xv.py` `lint_scene` |
| headless run | script errors, missing elements (`D.find` throws), timeline longer than the scene | `assemble.py` `run_scenes` |
| hyperframes check | lint, runtime, layout overlaps / overflow / clipping, WCAG AA contrast | `npx hyperframes check` |

Deliberate layering (a dragged card, a modal inset, a crossfade) is marked with `data-layout-allow-overlap` /
`-occlusion` by the kit, so real problems stay visible.

## 10. Render and finish

```mermaid
flowchart LR
  B[built project] --> Q{render lock<br/>.render.lock}
  Q --> R["npx hyperframes render<br/>-q draft | delivery"]
  R --> RAW[renders/*-raw.mp4<br/>voice + SFX mixed]
  RAW --> LN[finish.py: two-pass loudnorm<br/>−14 LUFS, −2 dBTP master + limiter]
  LN --> CAP[captions: VO text chunked at clauses,<br/>timed by measured speech, burned last]
  CAP --> OUT[preview.mp4 / final.mp4]
  OUT --> FP[.render.json fingerprint]
  OUT --> SH[frame sheet]
```

- Renders run one at a time (each already uses every core); `render_batch.py` takes a file lock, so a batch started
  while another runs waits its turn.
- `.render.json` records a fingerprint of `index.html`, every composition and every voice clip; `xv status` calls a
  final stale only when that content changed.
- Captions: IBM Plex Sans SemiBold 46 px, paper text on an ink box, bottom centre, two lines at most (≤ 70
  characters per chunk, split at the clause mark nearest the middle). The end card has no captions when its lines
  are already on screen (`"captions": false`).

### After the draft: measured checks, then an independent critic

```mermaid
flowchart LR
  D[preview.mp4] --> QC[xv qc: holds · pops ·<br/>loudness · transitions]
  QC -->|fail| FIX[fix scenes, re-render draft]
  QC --> CR[critic round: fresh agent,<br/>paths only, P0/P1/P2]
  CR -->|ONE MORE PASS| FIX
  FIX --> QC
  CR -->|SHIP| OWN[owner reviews preview]
```

| check | catches | threshold (preset `explainer`) |
|---|---|---|
| longest hold | a stretch where no pixel changes by ≥ 8 (on a 320-px grey copy); encoder noise is 2–3, a slow drift or a cursor 6–30 | ≤ 6 s (documentary 8 s, shorts 1.5 s, promo 0.6 s) |
| frozen share | the sum of holds ≥ 0.5 s over the film | ≤ 10 % (documentary 20 %, shorts 5 %, promo 2 %) |
| one-frame pops | a frame that differs from both neighbours while they match each other (a glitch, not a cut) | none |
| loudness | integrated, true peak, loudness range | −15…−13 LUFS, ≤ −1 dBTP, ≥ 3 LU |
| declared transitions | a storyboard frame without `transition_in` | every frame declares one |
| determinism (`--determinism`, untested) | frames that differ when snapshotted in a different seek order | identical |

`xv render NN` (final) refuses without a passing `xv qc` on the draft; `--force` overrides.

loudnorm lands on −1.00 dBTP and the AAC encode adds peak on top, so `finish.py` masters at −2 dBTP with a 4× oversampled
limiter.

The critic is the `motion-critic` skill: a new `general-purpose` agent per round (never a fork of the builder), given
paths only, reporting P0/P1/P2 with frame evidence and what it did not inspect, flagging script lines without
rewriting them, then a new agent verifying the fixes item by item.

## 11. People and agents: checkpoints and parallel work

```mermaid
sequenceDiagram
  actor O as owner
  participant L as lead (Claude Code)
  participant P as planners (2–3 videos each)
  participant B as builders (2 videos each)
  participant Q as render queue
  L->>L: overview (00) end to end: locks the look and the rules
  O->>L: approves 00
  L->>P: xv new NN + briefs/plan.md
  P-->>L: sequences, scripts, verified voice
  L->>O: xv review --all (one page) + REVIEW.md decisions
  O-->>L: Copy feedback → xv feedback
  L->>B: briefs/build.md
  B-->>L: xv build passed per video
  L->>Q: xv render (as each video passes)
  Q-->>O: finals + frame sheets · xv status
```

- The owner reviews twice per batch: the plans and voices on one page, then the finished videos.
- Sub-agents never edit the tools, the kit or another video; they report what they built differently and why. The
  lead turns repeated local helpers into kit helpers.

## 12. Rules that shape the tools

| rule | enforced by |
|---|---|
| Never invent names, numbers, quotes or outcomes; placeholders stay bracketed | briefs; review page; owner review |
| Never show the product writing the user's words | `D.type` is for viewer typing only; `D.wipe` uncovers without typing |
| Speak to the viewer ("you plan the bed") | the "you" rule in the script step; "was:" lines on the review page |
| Never rotate UI; never click a disabled control | lint (rotation); briefs |
| Frame 0 must be right | `D.init`; lint rejects `tl.set(…, 0)` |
| Every fact in a video is as the screens show it | real screen markup, not redrawn UI; screen problems go to `screen-issues.md` |
| Voice: Sarvam shubh at pace 1.0 | `vo.py` defaults via `vo/voice.json`; per-line `**Pace:**` |

## 13. Known limits

- The screens are static HTML: states between two screens are built by the scene (hidden, revealed, overlaid),
  and some screens contradict each other (`xv issues` lists them).
- Without `xv words`, `SAY` times are estimated from character position over speech segments; a long pause inside a
  phrase can put a beat a little early. `xv words` measures them.
- `KNOWN_STT` is a hand-kept list; a new accent pair shows up as `check` until added.
- The kit loads GSAP from a CDN; building and rendering need a network connection.
- The review page keeps marks in the browser only; `xv feedback` is the durable record.
