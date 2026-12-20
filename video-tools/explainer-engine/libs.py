#!/usr/bin/env python3
"""libs — the third-party libraries a render may load, beside GSAP: an approved list, vendored and pinned.

    python3 $ENGINE/libs.py check          # every approved file present with its sha256 and an allowed licence
    python3 $ENGINE/libs.py notices NAME…  # the third-party notices text for those libraries

A project asks for them in libs.json ({"schema_version": 1, "libs": ["d3", "roughjs"]}); the build copies the files
into the project's kit/libs and loads them before the kit, in the page and in the headless checks. A name that is
not on APPROVED fails the build: adding one is a decision to make on purpose (the one-runtime rule
still holds: these compute shapes and numbers; GSAP animates everything).

Approved:
  d3 7.9.0        ISC      scales, ticks, shapes, layouts. Never d3.transition / d3.timer: they run on the page clock
  roughjs 4.6.6   MIT      hand-drawn shapes as SVG paths. Always with a seed: unseeded it uses Math.random
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE / "libs"
SCHEMA_VERSION = 1
APPROVED = {
    "d3": {"version": "7.9.0", "file": "d3-7.9.0.min.js", "licence": "ISC", "licence_file": "LICENCES/d3.txt",
           "source": "https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js",
           "sha256": "f2094bbf6141b359722c4fe454eb6c4b0f0e42cc10cc7af921fc158fceb86539", "global": "d3"},
    "roughjs": {"version": "4.6.6", "file": "roughjs-4.6.6.js", "licence": "MIT", "licence_file": "LICENCES/roughjs.txt",
                "source": "https://cdn.jsdelivr.net/npm/roughjs@4.6.6/bundled/rough.js",
                "sha256": "6853af8619532f3939b156cd16824d2e14f31e71d3df306ad5558eeafacab194", "global": "rough"},
}

# the licences a vendored render library may have. Its code ships inside every project's kit copy, so only
# permissive licences, each with what it asks of us.
LICENCE_ALLOWLIST = {
    "MIT": "keep the copyright and licence text with the copy (NOTICES.txt does)",
    "ISC": "keep the copyright and licence text with the copy (NOTICES.txt does)",
    "BSD-3-Clause": "keep the copyright and licence text; never use the authors' names to promote",
    "Apache-2.0": "keep the licence text and any NOTICE file with the copy",
}


def resolve(names: list[str]) -> list[dict]:
    """The approved entries for these names, in the order asked; anything else fails loudly. Pure."""
    out = []
    for n in names:
        if n not in APPROVED:
            near = difflib.get_close_matches(n, list(APPROVED), 1)
            raise SystemExit(f"libs: '{n}' is not an approved render library" + (f" (did you mean {near[0]}?)" if near else "")
                             + f"; approved: {', '.join(APPROVED)}. To add one, pin it in libs.py with its licence")
        out.append({"name": n, **APPROVED[n]})
    return out


def project_libs(proj: Path) -> list[dict]:
    """The libraries a project's libs.json asks for (none when there is no libs.json)."""
    f = proj / "libs.json"
    if not f.exists():
        return []
    spec = json.loads(f.read_text())
    if spec.get("schema_version") != SCHEMA_VERSION or not isinstance(spec.get("libs"), list):
        raise SystemExit(f'{f}: want {{"schema_version": 1, "libs": [...]}}')
    return resolve(spec["libs"])


def check() -> list[str]:
    errs = []
    for n, e in APPROVED.items():
        p = LIB / e["file"]
        if not p.exists():
            errs.append(f"{n}: {e['file']} missing")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != e["sha256"]:
            errs.append(f"{n}: {e['file']} sha256 differs from the pinned one (re-fetch {e['source']})")
        if not (LIB / e["licence_file"]).exists():
            errs.append(f"{n}: licence file missing")
        if e["licence"] not in LICENCE_ALLOWLIST:
            errs.append(f"{n}: licence {e['licence']} is not on LICENCE_ALLOWLIST ({', '.join(LICENCE_ALLOWLIST)}); "
                        "a render library needs a permissive licence")
    return errs


def notices_text(entries: list[dict], licence_text) -> str:
    """Third-party notices for these approved entries: name, version, licence, source, then the licence text
    (`licence_text(entry)` returns it). Sorted by name, no dates: the same entries give the same bytes. Pure."""
    out = []
    for e in sorted(entries, key=lambda e: e["name"]):
        body = licence_text(e).strip()
        if not body:
            raise SystemExit(f"libs: {e['name']}: empty licence text ({e['licence_file']}); re-fetch it from {e['source']}")
        out.append(f"{e['name']} {e['version']} ({e['licence']})\nsource: {e['source']}\n\n{body}\n")
    return ("\n" + "-" * 72 + "\n\n").join(out)


def notices(names: list[str]) -> str:
    """The notices text for these library names (unknown names fail with did-you-mean); "" for none. Reads the
    vendored LICENCES files; a missing one fails loudly, so a delivered project never lacks its notices."""
    def read(e):
        p = LIB / e["licence_file"]
        if not p.exists():
            raise SystemExit(f"libs: {e['name']}: {e['licence_file']} missing; run libs.py check")
        return p.read_text()
    return notices_text(resolve(sorted(set(names))), read)


def main() -> None:
    ap = argparse.ArgumentParser(description="approved render libraries")
    ap.add_argument("cmd", choices=["check", "notices"])
    ap.add_argument("names", nargs="*", help="notices: library names (default: every approved one)")
    a = ap.parse_args()
    if a.cmd == "notices":
        sys.stdout.write(notices(a.names or list(APPROVED)))
        return
    errs = check()
    print("\n".join(errs) or f"libs: {len(APPROVED)} approved, files and hashes ok")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
