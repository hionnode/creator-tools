# explainer-engine

A command-line tool (`xv`) that makes short product explainer videos on your own computer.

You give it HTML files that look like your product's screens and a prompt for each video. You write small scene scripts
that move a camera over those screens, type into them, drag cards, highlight text and so on. The engine lays the scenes
out to the length of the voice-over, checks them, renders them with [HyperFrames](https://github.com/heygen-com/hyperframes),
sets the loudness, burns the captions and measures the result.

It is built to be used with Claude Code, which writes the scenes and runs the steps while you approve each stage. You can
also use it by hand.

## Requirements

| need | for |
|---|---|
| Python 3.11 or newer, with Playwright | everything |
| [uv](https://docs.astral.sh/uv/) | the example's `xv` wrapper, the voice step and `xv words` |
| Google Chrome, installed normally | loading the scenes (Playwright drives your Chrome) |
| Node.js 22 or newer | HyperFrames 0.8.102, started through `npx` |
| ffmpeg and ffprobe, with libass | captions, loudness, contact sheets, checks. On a Mac: `brew install ffmpeg-full`, then run `export PATH="$(brew --prefix ffmpeg-full)/bin:$PATH"` |
| a Sarvam API key (optional) | generated voice-over, a paid service |

It was developed on macOS and has only been tested there, with Python 3.12, 3.14 and 3.15.

## Quick start

The `example/` folder is a small project: a made-up garden planner and one 18-second video with sound effects and no
voice-over. It needs no API key.

```
cd example
./xv status              # one row per video
./xv build 01            # maps the screens, checks and assembles the scenes
./xv render 01 --draft   # writes videos/01-plan-a-bed/preview.mp4
./xv qc 01               # measures the draft: holds, loudness, cuts
./xv render 01           # writes final.mp4 (only after qc has passed)
```

The first run creates a uv environment and may download HyperFrames, so it needs a network connection. To use a Python
that already has Playwright instead of uv, set `XV_PYTHON=/path/to/python3`.

To start your own project, copy `example/`, empty its `videos/` folder, and replace `design/` with your own screens and
prompts. If the copy lives somewhere else, set `XV_ENGINE` to this folder. Then run `./xv new 01`.

## A video with a voice

`./xv new 02` in the example writes the script, the storyboard skeleton and the scene list for the second prompt. After that
there are three ways to get a voice:

- **Your own recordings.** Save one WAV per script line in `vo/`, named as the script says (`vo/s01.wav`), and run
  `./xv voice 02 --recorded`. It measures the clips and calls no service.
- **Sarvam text to speech.** Set `SARVAM_API_KEY` (or put it in a `.env` file in the project or above it) and run
  `./xv voice 02`. Each line is also sent back through speech to text to find misread words. This costs money.
- **A local voice.** Without a key, `./xv voice 02` uses the Kokoro voice in HyperFrames, which downloads a model once.

The quick start, `--recorded` and `words` were run when this public copy was prepared. Sarvam and Kokoro were not.

`./xv words 02` then measures when each word is spoken, so a scene can act on a phrase with `SAY("phrase")`. It runs
faster-whisper locally.

## Main commands

Run them from a project folder as `./xv <command> NN`. `./xv <command> --help` lists the options.

| command | does |
|---|---|
| `new` | scaffold a video from a prompt in `design/motion-prompts.md` |
| `map` | save a picture of each screen and the position of every element, for aiming the camera |
| `voice`, `words` | voice clips and timings; measured word times |
| `review`, `feedback` | a local page for reviewing the script and voice, or a render (`review NN --render`); import the notes |
| `shots NN scene 0.5,2` | build one scene and save pictures at those times |
| `build` | lint, assemble, set sound levels, run `hyperframes check` |
| `render` | render, then loudness and captions; `--draft`, `--scene s03` and `--range 4-9` are faster |
| `qc` | measured checks on the render, written to `review/qc.md` |
| `audit`, `curves`, `probe` | timeline problems before rendering; motion curves; element states as JSON |
| `golden record`, `golden check` | record element states at fixed times and compare after a change |
| `variants` | one beat with other easings, side by side |
| `mix` | solve sound-effect levels against the voice |
| `invariants`, `migrate`, `assets`, `issues`, `sheet`, `sfx-screen` | smaller checks and reports |
| `kit-demo` | build and photograph the demo of every motion helper; `--check` compares with the recorded states |
| `bisect` | find the kit version where `kit-demo --check` starts to fail |

[docs/architecture.md](docs/architecture.md) explains the steps, the file formats and the design choices.

## Claude Code skills

There are two skills in `.claude/skills/`:

- `explainer-videos`: the whole procedure, from plan to final render, with stops where you approve.
- `motion-critic`: reviews a rendered draft in three passes: the picture alone, then the script and sound, then frame by
  frame.

Claude Code finds them when you start it in this folder. To use them in a project elsewhere, copy or link both folders
into that project's `.claude/skills/`.

## What leaves your computer

- **GSAP**, the animation library, is loaded from cdn.jsdelivr.net each time scenes are built, checked or rendered.
- **`npx`** asks the npm registry about HyperFrames and downloads it once. The HyperFrames CLI has its own network
  behaviour, which this project does not control; see its documentation.
- **uv** downloads the Python packages once. `xv words` also downloads a faster-whisper model once.
- **Review pages** (`review`, `variants`) link to Google Fonts, so opening one contacts Google.
- **`xv voice` with Sarvam** sends your script lines to Sarvam, and sends the generated audio back for checking.
- **`fonts.py fetch`**, which you only run to add a typeface, downloads from the google/fonts repository on GitHub.

Your screens, scenes and rendered videos are not uploaded by any code in this folder.

## Known limits

- Building and rendering need a network connection, because of GSAP. A dropped connection is retried twice per scene.
- The output is 1920×1080 at 30 frames per second, and screens are expected to be 1440×900.
- The kit has one look (pale ground, dark ink, and red, blue, green and amber accents). You can change the colours in `kit/desk.css`, but the demo's
  recorded states must then be recorded again.
- The speech-to-text check knows common mishearings for one Indian English voice. With another voice you may get more
  false alarms.
- `kit/demo/goldens.json` was recorded on one Mac with one Chrome version. Another system may show small differences.
- Draft checks are measurements. They do not tell you whether the video is good.

## Tests

```
uv run python -m unittest discover -s tests
```

The tests need no API key, no browser and no network, and make no paid calls. Some run `node` on the kit's code. One more test
starts Chrome and is off by default (see `tests/test_steps.py`). `./xv kit-demo --check` tests the motion helpers in a real
browser; it takes several minutes. Tests that need the optional `fonts` packages are skipped without them
(`uv run --extra fonts python -m unittest discover -s tests` runs those too).

## Kit helpers

Inside a scene, `D` holds the motion helpers. Most take the timeline and a time in seconds, and positions in screen pixels.

<!-- generated:kit-helpers -->
_Generated by `python3 docgen.py write` from `kit/desk.js` (kit version 6) and `kit/demo/scenes`; edit the comment above a helper, not this table._

74 helpers, 71 shown in a demo scene, 0 without a comment above them.

| helper | what it does (its comment in desk.js) | demo scenes that call it |
|---|---|---|
| `D.add` | An overlay element: `layer: "stage"` (screen px, moves with the camera; default) or "root" (frame px). | `ambient`, `board-drag`, `callout-ring`, `callouts`, `colours` +20 more |
| `D.allowOverlap` | Mark deliberate layering (a card dragged over others, a modal inset, a flying copy) for `hyperframes check`: the attribute is not inherited, so it goes on the… | none |
| `D.alongPath` | Motion along a path: `target` (an element or an HTML string) travels `path` (SVG d in screen pixels, or a list of [x, y] points, smoothed) from `from` to `to`… | `callouts`, `curves`, `paths` |
| `D.ambient` | Slow ambient breathing on the drift layer for the whole scene (never on the camera itself). | `ambient`, `board-drag`, `callout-ring`, `callouts`, `camera` +28 more |
| `D.block` | Climb from an element to the nearest card-like ancestor (inline border or background), or `levels` up. | `board-drag` |
| `D.box` | Box {x, y, w, h} in screen px from the map; `text` may also be a literal box. | `camera`, `cursor-click`, `fly`, `sidebar-zoom` |
| `D.burst` | Burst accent: rays (lines or dots) fly out from a point or a box's centre and fade (Desk.burstRays). | `shapes` |
| `D.callout` | Callout (idea seen in HyperFrames motion-graphics @7880d41; our own code): a hand-drawn ring around a target (a map phrase or {x, y, w, h}), a short connector… | `callout-ring` |
| `D.cam` | Move the camera from where it is to (x, y, k) over d s. | `camera`, `tick-whip`, `type-wipe` |
| `D.camOn` | Move the camera onto a box's centre at zoom k (D.cam's options). | `camera` |
| `D.camSet` | Cut the camera to (x, y) at zoom k at time t, with no move. | `camera` |
| `D.center` | A box's centre {x, y}. | `cursor-click`, `fly`, `sidebar-zoom` |
| `D.chapterCard` | Chapter card: red band wipes in, mono kicker + title rise, band wipes off to the right. | `card` |
| `D.clearOverlays` | Fade every overlay drawn so far (marks, glows, outlines) at t; the cursor stays. | `stamp-hit` |
| `D.click` | 120 ms press to 0.92 plus a ring at the tip; `target` (an element) presses with it. | `ambient`, `cursor-click` |
| `D.colorTo` | Colour change blended in OKLab (no muddy middle: amber → green stays bright, red → blue passes violet, not grey-brown). | `colours` |
| `D.count` | Number counter / odometer: text follows the timeline (onUpdate reads progress, so it is seek-safe). | `count-up`, `marks-gapless` |
| `D.cursorAt` | Put the cursor at (x, y) at time t, shown or hidden, with no move. | `ambient`, `board-drag`, `camera`, `cursor-click` |
| `D.cursorHide` | Fade the cursor out over d s. | `ambient`, `cursor-click` |
| `D.cursorShow` | Fade the cursor in over d s. | `ambient`, `cursor-click` |
| `D.drag` | Drag an element with the cursor from box `from` to box/point `to`: press, lift (scale + shadow, never a tilt), an eased arc in lockstep with the cursor, drop w… | `board-drag` |
| `D.drift` | hold-drift: a held element keeps a slow sub-pixel drift so the frame never freezes. | `springs` |
| `D.endCard` | End card: the scene's screen (if any) fades into paper; optional closing lines one per `lineTimes` entry; then the wordmark, a red hairline, the kicker and "Ne… | `end` |
| `D.exact` | The element whose whole text is exactly `text` (so "5" does not hit "5,200" or "15 sources"). | `camera`, `cursor-click` |
| `D.expect` | Record a check the headless build runs: target's props at scene-local time t. | `ambient`, `board-drag`, `callout-ring`, `callouts`, `camera` +30 more |
| `D.find` | The first element (document order) in a screen whose own text starts with `text`. | `fly`, `tick-whip`, `type-wipe` |
| `D.flood` | shape-flood: a shape grows past the frame (cover) and, with `back`, contracts again after that many seconds. | `zooms` |
| `D.fly` | A copy of `source` (element or HTML) lifts from box `from` and arcs into box `to`, shrinking; then fades. | `fly` |
| `D.focusPull` | focus-pull: attention moves from one layer to another without a cut: `from` blurs and dims, `to` sharpens. | `lens` |
| `D.glow` | Glow ring around a mapped box, in a colour role, fading after d s unless held. | `board-drag`, `fly` |
| `D.grid` | grid: a backdrop grid that stays readable through a zoom (Desk.gridLevel): its cell doubles whenever it would fall under `min` px on screen, and the half-size… | `grid-zoom` |
| `D.hideAtStart` | Hide elements from t = 0 until a later arrival (use before D.stagger when the arrival is not at 0). | `count-up`, `stamp-hit`, `text-marks` |
| `D.hl` | Highlighter sweep (#FFCF70 at 85 %), left to right, behind the words via multiply. | `marks-gapless`, `rough-marks`, `swap`, `tick-whip`, `type-wipe` |
| `D.init` | Set a start state at t = 0 (applied now and on the timeline, so any seek starts from it). | `colours`, `d3-chart`, `keys-fold`, `repeat-palette`, `springs` +1 more |
| `D.inset` | Show part of another screen layer (a modal, a popover) as an inset over the dimmed current screen. | `board-drag` |
| `D.kenBurns` | ken-burns-move: `target` (a still, transform-origin 0 0, inside a vw × vh window) pans and zooms so the box `from` fills the window at t0 and `to` fills it at… | `lens` |
| `D.keys` | Desk.keys (a measured curve: monotone cubic through [t, v] keys), for scene code. | none |
| `D.keysEase` | Desk.keysEase: the measured curve as a GSAP ease, for scene code. | `keys-fold` |
| `D.lift` | Lift an element a few px with a soft shadow; `back` s later it settles again. | `emphasis` |
| `D.lines` | Line boxes covering the phrase `sub` inside the element whose text starts with `text` (one box per line). | none |
| `D.logZoom` | log-zoom: scale from → to at constant perceived speed (Desk.logZoom), linear in time. | `grid-zoom`, `zooms` |
| `D.loop` | A seekable loop of numeric props between fromVars and toVars (Desk.positionAt). | `loops` |
| `D.morph` | Shape morph (morph-point-count-matching, morph-constant-speed-distribution; ideas seen in Graphite): `target` (an SVG <path>, or a selector in this scene) chan… | `morph` |
| `D.move` | An eased arc: x and y run on different eases, so the path bows instead of teleporting in a straight line. | `ambient`, `board-drag`, `cursor-click` |
| `D.onTwos` | on-twos: `build(sub)` fills a nested paused timeline (its times run from 0 = t0); the scene plays it in held steps of every / fps seconds from t0 to t1 (stop-m… | `on-twos` |
| `D.onlyFirstScreen` | Every screen after the first starts hidden. | `board-drag`, `fly`, `swap`, `tick-whip` |
| `D.outline` | Red (or blue / green) outline that draws on by scaling in; optional pulses. | `swap`, `text-marks`, `type-wipe` |
| `D.pad` | A box grown by px (and py) on each side. | `camera` |
| `D.parallax` | parallax-layers: layers slide at different speeds; layers = [[el, factor], ...], factor 1 moves dx in full. | `lens` |
| `D.pulse` | Pulse an element's scale `times` times, `each` s apart. | `camera`, `emphasis` |
| `D.redact` | redaction-bar: a solid bar covers `where` from the first frame, then wipes away from `from` at t. | `marks-gapless`, `text-marks` |
| `D.repeat` | repeat: n copies laid out by Desk.repeatLayout (radial · grid · points), each built by make(i, slot) with its own index (an element or HTML), centred on its sl… | `repeat-palette`, `scatter` |
| `D.reveal` | Fade + slide in (hidden from t = 0 until then). | `board-drag`, `repeat-palette`, `scatter`, `springs`, `text-marks` |
| `D.rough` | Hand-drawn mark from rough.js (the project's libs.json must list "roughjs"): the strokes are computed once from a required whole-number seed (rough.js is other… | `callouts`, `rough-marks`, `text-marks` |
| `D.screen` | The screen layer named `name` in this scene; throws with the names it has (did you mean). | `board-drag`, `swap`, `tick-whip` |
| `D.sfx` | SFX cues (scene-local seconds). | `keys-fold`, `shapes` |
| `D.shape` | Shape mark: draw a circle / rect / polygon / line / cross / equal / zigzag / curve / check / arrow over an area, stroke first to last (d seconds). | `callouts`, `shapes`, `text-marks` |
| `D.sidebarIn` | Incoming half: start pushed onto the same item (now highlighted on this screen), pull back to the full screen. | `sidebar-zoom` |
| `D.sidebarOut` | Outgoing half: cursor arcs to the sidebar item, clicks, the camera pushes onto it. | `sidebar-zoom` |
| `D.spin` | A loading spinner turning from t0 to t1 (the one rotation allowed: an icon, never UI). | `emphasis` |
| `D.spotlight` | feather-spotlight: the frame dims except a soft ellipse; stops = [[t, where], ...] (where = null fades it out). | `lens` |
| `D.springIn` | spring-in: an entrance on a closed-form spring (Desk.springEase), lasting exactly its settle time. | `springs` |
| `D.stagger` | Staggered arrival: each element rises `y` px and fades in; cap the whole group at ~0.5 s. | `count-up` |
| `D.stamp` | A banner or chip that lands like a stamp: 1.25 → 1 fast, with a red ring rippling out once. | `stamp-hit` |
| `D.strike` | strike-and-replace: a line strikes through old text (D.shape "line" at mid-height), the old text dims, then `replace` (an element) rises in. | `text-marks` |
| `D.swap` | Crossfade from one screen layer to another; `clear` also fades the overlays. | `swap` |
| `D.swirl` | shape-swirl: seeded ambient particles (Desk.swirlAt) inside a box, drifting from t0 to t1. | `ambient` |
| `D.textIn` | Text the VIEWER types (a search box, a title field): characters appear at `cps`. | `text-in` |
| `D.tick` | A status dot / checkbox turning to a colour with a small pop and a tick. | `tick-whip` |
| `D.toast` | A toast message pops in at (x, y), holds, then fades. | `cursor-click` |
| `D.type` | Type text into an element at cps characters per second. | `type-wipe` |
| `D.union` | The smallest box holding all the boxes given. | `camera` |
| `D.whip` | A fast horizontal whip from one screen layer to another (slide + blur streak + whoosh). | `tick-whip` |
| `D.wipe` | Uncover an element with a clip mask from one side; `steps` for a stepped uncover. | `type-wipe` |

Pure functions (`window.Desk`, testable in node): `burstRays`, `calloutLayout`, `checkProps`, `checkRange`, `curveThrough`, `formatCount`, `gridLevel`, `keys`, `keysEase`, `logZoom`, `meetBoxes`, `mixOklab`, `morphChain`, `morphPath`, `nearest`, `oklabStops`, `paletteSpread`, `parseColor`, `pathFromPoints`, `place`, `positionAt`, `quantizeTime`, `readProps`, `ready`, `readyVerdict`, `repeatLayout`, `rng`, `scatter`, `shapePath`, `springAt`, `springEase`, `springSettle`, `springTrack`, `swirlAt`, `tangentAt`, `textOn`, `textOrder`, `trace`.
<!-- /generated:kit-helpers -->

## Licence

MIT, see the licence file at the top of this repository. Bundled fonts and libraries have their own licences: see
[THIRD_PARTY.md](THIRD_PARTY.md).
