# Re-fit brief — after the voice changed (pace, wording)

The voice was re-generated (faster pace, or reworded lines) and the scenes' durations changed; `timeline.json`
has the new `duration`, `vo_local`, `vo_duration` and `text`. Re-fit only your own scenes:

1. `./xv build <NN>` first: its lint lists every `SAY("…")` phrase that no longer exists in a
   reworded line. Point each at the new wording.
2. Every beat still lands on its words (`SAY` follows the new audio; fixed offsets and chains don't). Nothing runs
   past `DUR`; nothing collides with an outgoing `sidebarOut` (it starts at `DUR - 1.45`).
3. Shorten long fixed moves (camera 0.6–0.9 s, tighter staggers); drop a beat rather than cram it.
4. Keep every change already made after review. Look at every sheet (`xv shots`), then `xv build <NN>` must pass.

Report what changed, briefly.
