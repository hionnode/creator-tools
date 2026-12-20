#!/usr/bin/env python3
"""assets — what a media file really is, from its bytes first and its extension second.

    python3 $ENGINE/assets.py <file or folder> … [--json]        (xv assets NN: the project's assets/, vo/, sfx)

A stock-site download named .png that is really a WebP, or an .mp3 that is an HTML error page, fails in the render
far from its cause. Here each file is sniffed from its first SNIFF_WINDOW bytes:
  binary magic   PNG, JPEG, GIF, WebP, WAV, MP3 (ID3 tag or frame sync), MP4/MOV (ftyp box), WOFF2, WOFF
  text           SVG: a `<svg` element within the window, after an optional BOM, whitespace, `<?xml …?>`, comments
                 and a doctype; a multibyte UTF-8 character cut by the window is tolerated
Then the extension is compared: a known type under another extension is a mismatch (an error, with the fix); an
unknown file under a media extension is an error too ("not a PNG: starts with '<!DOCTYPE html'"). Files whose
extension we do not treat as media are listed as skipped.

Output (schema_version 1): {schema_version, files: [{path, ext, sniffed, ok, error?}], errors: n}. Exit 1 on errors.
Idea seen in Graphite (MIT/Apache-2.0): the content decides, the name only settles what it leaves open.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCHEMA_VERSION = 1
SNIFF_WINDOW = 512

# extension → the sniffed type it should hold
EXT = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp", ".svg": "svg",
       ".mp4": "mp4", ".m4v": "mp4", ".mov": "mp4", ".wav": "wav", ".mp3": "mp3", ".woff2": "woff2", ".woff": "woff"}
_SVG_PRELUDE = re.compile(r"\A(?:\s+|<\?xml[^>]*\?>|<!--.*?-->|<!DOCTYPE[^>]*>)*<svg[\s>/]", re.S | re.I)


def sniff(head: bytes) -> str | None:
    """The type a file's first bytes say it is, or None. Reads at most SNIFF_WINDOW bytes of `head`. Pure."""
    h = head[:SNIFF_WINDOW]
    if h.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if h.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return "webp"
    if h[:4] == b"RIFF" and h[8:12] == b"WAVE":
        return "wav"
    if h[:4] == b"wOF2":
        return "woff2"
    if h[:4] == b"wOFF":
        return "woff"
    if len(h) >= 12 and h[4:8] == b"ftyp":
        return "mp4"
    if h[:3] == b"ID3" or (len(h) >= 2 and h[0] == 0xFF and (h[1] & 0xE0) == 0xE0 and (h[1] & 0x06) != 0):
        return "mp3"  # an ID3 tag, or an MPEG audio frame sync with a layer set (0xFFD8 is JPEG, caught above)
    text = h[3:] if h.startswith(b"\xef\xbb\xbf") else h
    # the window can cut a multibyte character in half: drop at most 3 trailing bytes that do not decode
    for cut in range(4):
        try:
            s = text[:len(text) - cut].decode("utf-8")
            break
        except UnicodeDecodeError:
            continue
    else:
        return None
    return "svg" if _SVG_PRELUDE.match(s) else None


def judge(path: str, head: bytes) -> dict:
    """One file's verdict from its name and first bytes. Pure."""
    ext = Path(path).suffix.lower()
    got = sniff(head)
    row = {"path": path, "ext": ext, "sniffed": got}
    want = EXT.get(ext)
    if want is None:
        row["ok"] = None  # not a media extension: skipped
        return row
    if got == want:
        row["ok"] = True
        return row
    row["ok"] = False
    if got:
        real = next(e for e, t in EXT.items() if t == got)
        row["error"] = (f"{path}: named {ext} but the bytes are {got.upper()}\n"
                        f"  fix: rename it to {Path(path).stem}{real}, or convert it to {want.upper()}")
    else:
        start = head[:24].decode("latin-1").encode("unicode_escape").decode()
        row["error"] = (f"{path}: not a {want.upper()} (starts with '{start}')\n"
                        "  fix: download the file again; an HTML error page saved under a media name looks like this")
    return row


def scan(paths: list[Path]) -> dict:
    files = []
    for p in paths:
        for f in sorted(p.rglob("*")) if p.is_dir() else [p]:
            if f.is_file() and not f.name.startswith("."):
                with f.open("rb") as fh:
                    files.append(judge(str(f), fh.read(SNIFF_WINDOW)))
    return {"schema_version": SCHEMA_VERSION, "files": files, "errors": sum(r["ok"] is False for r in files)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="check media files' real type against their extension")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    missing = [p for p in a.paths if not Path(p).exists()]
    if missing:
        print(f"error: no such file or folder: {', '.join(missing)}\n  fix: pass files or folders that exist", file=sys.stderr)
        return 2
    r = scan([Path(p) for p in a.paths])
    if a.json:
        print(json.dumps(r, indent=1, sort_keys=True))
    else:
        for f in r["files"]:
            if f["ok"] is False:
                print(f"error: {f['error']}")
        n = sum(f["ok"] is not None for f in r["files"])
        print(f"{n} media file(s) checked · {r['errors']} error(s)")
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
