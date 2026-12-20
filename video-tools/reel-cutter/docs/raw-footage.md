# Raw footage

```bash
python3 reel.py shoot add "<folder>"     # find, identify, sync
python3 reel.py shoot prep <id>          # cut retakes and long pauses, split shots, choose angles
python3 reel.py shoot export <id>        # timelines for Resolve and Premiere, with a note for the editor
```

Originals are only read. They are never moved, copied or re-encoded. The export points at them where they are, so keep the
drive attached.

## How files are recognised

| Source | Recognised by | Treated as |
|---|---|---|
| Camera | Anything not below | The longest clip with sound is the main camera. Other long clips are extra angles |
| iPhone | Apple tags in the file | Like a camera |
| Audio recorder | Audio-only file | Dialogue |
| GoPro | `GX010045.MP4` style names | Like a camera. Chapters of one recording are joined end to end |
| DJI drone | `DJI_` names | B-roll. The `.SRT` file beside it gives position and height |
| Insta360 | `.insv` files | B-roll. The `.lrv` file beside it is used as the proxy |
| Screen recording | The words "screen recording" in the name | Like a camera |

## Sync

Matching timecode comes first. Next, each recording is lined up with the main camera by comparing sound. If neither works,
the tool uses the file's clock and marks that source as `created`. Check those by eye.

A long clip whose sound does not match the main camera is treated as b-roll.

## Warnings to expect

- **Variable frame rate.** Phone clips often have it, and Resolve can drift. Use `shoot prep <id> --mezzanines` and
  `shoot export <id> --mezzanine` to make constant-rate copies.
- **HDR.** Set the project's colour space to match, or convert first.
- **360 footage.** Reframe it in the camera maker's own software first.

## Privacy

A drone's `.SRT` file contains the place you filmed. The exported timeline carries the
first position as a note on that clip's marker, and `shoot.json` keeps the first and last. Remove them before you send the
files to anyone who should not know the place.
