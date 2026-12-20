# Build brief — scenes from an approved plan (for parallel builders)

You build the scene fragments of your assigned videos from their **approved** plans. **Do not re-plan and do not
change any voice line. Do not render.** Work only inside your own project dirs; never edit the engine, another
project, or the design folder. Hand each builder 2 videos (≈ 15 scenes).

## Read first

1. The video's STORYBOARD.md, SCRIPT.md, timeline.json (each scene's `duration`, `vo_local`, `vo_duration`, `text`),
   notes.md, `.map/*.png|json`, and the series' REVIEW.md + the owner's FEEDBACK.md (they settle open calls).
2. `$ENGINE/assemble.py` docstring (fragment format; in scope: `tl`, `D`, `MAP`, `DUR`, `VO`, `VO_LEN`, `SAY`, `$`)
   and `$ENGINE/kit/desk.js` (every helper, `(tl, t, …)` in screen pixels).
3. Style references: the scenes of a finished video in the series and the engine's `kit/demo/scenes/*.html` (`xv kit-demo` renders them).

## Per scene

`scenes/card-title.html` and `scenes/end-card.html` already exist (`D.chapterCard` / `D.endCard`). Write
`scenes/<id>.html` for every other id in scenes.json, then

```
./xv shots <NN> <scene-id> t1,t2,…
```

It lints the fragment (dead `SAY` phrases, t = 0 sets, rotation, layout tweens) and saves
`snapshots/<id>/sheet.png`. **Read the sheet after every change**: clipped text, the cursor on the right element,
highlights on the right words, nothing important off-frame, hidden things hidden. Iterate until clean.

- Beats land on `SAY("phrase")`, copied exactly from the scene's `text`. Nothing runs past `DUR`;
  `D.ambient(tl, DUR)` once; any outgoing move ends by `DUR`.
- Use the kit before writing your own: `D.exact` (short numbers), `D.add` (overlay elements), `D.reveal`,
  `D.wipe` (uncover without typing), `D.tick` (status dots), `D.type` (only text the viewer types), `D.drag`,
  `D.inset` (modal over a dimmed screen), `D.whip`, `D.spin` (loading icons), `D.glow({color, hold})`,
  `D.swap(…, {clear: true})` / `D.clearOverlays` (overlays sit above every screen: clear them before a swap).

## Rules (the owner holds us to them)

- Animate the real screen markup; overlays only where the storyboard says so.
- Never invent names, numbers, quotes or outcomes; placeholders stay bracketed; never show the product typing
  the user's words.
- Never rotate or skew UI (loading spinners excepted). Never click a control the screen draws disabled.
- Hide cursors drawn into screens (`D.init(tl, el, {opacity: 0})`); never put a contradictory state on camera.
- Any set at t = 0 is `D.init` (a `tl.set(…, 0)` does not render on frame 0). Motion is transforms only.
- Mark deliberate layering with `D.allowOverlap(els)` (`D.swap`, `D.drag`, `D.inset`, `D.whip`, `D.add` do it).

## Per video, when every scene is clean

```
./xv build <NN>
```

It warns if the design screens changed since mapping, lints every fragment, assembles, and runs
`hyperframes check`; it must pass. Append a short build log to notes.md.

## Fix rounds (when you're handed a critic report)

An independent critic reviews the draft render (`review/critic/round-<n>.md`). Fix only the items it lists, P0s first,
then P1s; don't reopen settled scenes. For each fix, `xv shots` the scene and read the sheet, then `xv build NN`.
Voice or script lines the critic flags go back to the orchestrator for the owner. Never rewrite a line yourself.
Report what you changed per item id (e.g. `r1-03: title exits before the card`); the orchestrator writes the ledger row.

## Report back (short)

Per video: scenes built, `check` result, anything built differently from the storyboard and why.
