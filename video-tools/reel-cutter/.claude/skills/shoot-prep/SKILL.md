---
name: shoot-prep
description: Prep raw footage for an editor — a folder of camera, phone, recorder, GoPro, drone or 360 files becomes synced, cleaned timelines (retakes and long pauses cut, chapters, shots tagged, podcast angles switched on the speaker) exported as FCPXML for DaVinci Resolve and FCP7 XML for Premiere. Use when the user points at a footage folder or SD card, says "prep this shoot", "make me a selects timeline", "sync these cameras", "export for my editor / Resolve / Premiere", or asks about a shoot on the Shoots screen.
---

# Shoot prep

The desk chops, cleans and lays out; the editor finishes in Resolve or Premiere. Everything mechanical is
a command; your judgement is three small hand-offs: **chapters**, **shot tags**, and the **angle map** when the guess
is wrong. `docs/raw-footage.md` says how each device is treated.

```
shoot add <folder> → shoot prep <id> → shoot pack <id> → (you) chapters / tags / angles → shoot export <id> → report
```

## 1 · Add and prep

```bash
python3 reel.py shoot add "<folder>" [--name "…"]     # probe, devices, GoPro chapters, sidecars, roles, sync — never copies
python3 reel.py shoot prep <id>                         # speech · pictures · angles (add --mezzanines for VFR phone clips)
```

Read the `shoot add` output before going on: every source's `role`, `start` and `sync`. `sync: created` means it was
placed by the file's clock, not by sound — say so in the report. The page shows the same at `#/shoots/<id>`; the
user may have started from there (the server runs `shoot_add` / `shoot_prep` / `shoot_export` itself).

`shoot prep` prints what it removed: each retake and false start with its words, the pauses, the seconds kept.
Sanity-check it — a removed "retake" that is really a repeated phrase for emphasis is possible; if the user
disagrees, the *synced* timeline in the export has everything uncut.

## 2 · Your part

```bash
python3 reel.py shoot pack <id>                         # sentences with starts (removed ones struck) + a frame path per shot
```

- **Chapters.** Read the sentences; mark where the topic turns (the candidates after long pauses are hints, not
  answers). 3–8 chapters for 10 minutes of talk; titles are what a viewer would scan for, ≤ 80 characters.
  `[{"at": 21.5, "title": "…"}]` — `at` must be a sentence start from the pack.
  `python3 reel.py shoot chapters <id> --file /tmp/ch.json`
- **Shot tags.** Open each frame with the Read tool. One line of what is in it, then up to 8 tags: subject, place,
  motion (static/pan/drone/handheld), light, mood.
  `{"s004/002": {"desc": "drone pulls back over the ridge at dusk", "tags": ["drone", "ridge", "dusk", "wide"]}}`
  `python3 reel.py shoot tags <id> --file /tmp/tags.json`
- **Angles** (two or more mics and cameras). The map is a guess until set. Ask the user who wore which mic and which
  camera faced whom, or look at a frame of each camera; then
  `python3 reel.py shoot angles <id> --map <mic>=<camera>,…` (ids from `shoot show`: mics are `<source>:<channel>`).

Refusals list every reason; fix and save again.

## 3 · Export and report

```bash
python3 reel.py shoot export <id> [--mezzanine]        # selects · synced · string-out, FCPXML 1.8 + FCP7 XML, captions, README
```

Exit 2 means a binding reader disagreed — do not hand that package over; report it. Tell the user in a few lines:
the package path, what the selects timeline took out (seconds before → after, the retakes by their words), the
chapters, anything placed by clock or guessed, and that it has been read back by two independent readers but not yet
opened in their NLE (the editor test kit, `shoot testkit`, is how that gets proven).

Rules: never move, copy or re-encode the originals (proxies and CFR copies live in the shoot folder); never claim an
NLE supports something until the test kit's box for it is ticked.
