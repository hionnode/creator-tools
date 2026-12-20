# Overview of `kit/`

The kit is the part of the engine that runs inside the page: the look and every motion helper a scene calls. Each
project gets its own copy when it is scaffolded, so a kit change never alters a finished video. GSAP is the only
animation runtime; approved libraries come from `../libs/` through a project's `libs.json`.

## Files
- **`desk.js`**: every scene helper (`D.*`, built by `Desk.scene(root, MAP)`) and the pure functions on `window.Desk`
  that the node tests call. The full helper list is generated into [../README.md](../README.md) by `docgen.py`.
- **`desk.css`**: the paper ground, camera rig, screen stage and overlay styles every scene shares; the colour roles
  (`--paper`, `--ink`, `--red`, `--blue`, `--green`, `--amber`, `--hl`) live here.
- **`fonts/`**: the kit's own typefaces (IBM Plex Sans and Mono, Newsreader; OFL-1.1) as woff2 with `fonts.css`, and
  a static `ttf/` cut for burnt-in captions. See [fonts/README.md](fonts/README.md). Other families live in `../fonts/`.
- **`sfx/`**: the synthesised house sounds (pop, stamp, thump, tick, whoosh), made by `../sfx.py`; no licence needed.
- **`demo/`**: the kit demo project, which is both the showcase and the test of every helper:
  - `scenes.json`: the scene list and order; `timeline.json`: each scene's duration;
  - `scenes/<id>.html`: one scene per family of helpers, each asserting what it shows with `D.expect`;
  - `goldens.json`: element states recorded at fixed times (`./xv kit-demo --record`, diffed by `--check`);
  - `libs.json`: the approved libraries the demo loads (d3, rough.js).

## Tips
- A new helper needs a demo scene that asserts what it is for; `tests/test_kit_coverage.py` fails without one.
- Put a `//` comment directly above a new `D.name = ` line: its first sentence becomes the helper's line in the
  generated list (`python3 ../docgen.py write`).
- Times are scene-local seconds and coordinates are screen pixels (1440×900); the camera converts them.
- Never read the page clock or `Math.random` in a helper: use the timeline time and `Desk.rng(seed)`.
