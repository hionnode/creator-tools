#!/usr/bin/env python3
"""fonts — extra typefaces a project can ask for, vendored for offline renders.

    python3 $ENGINE/fonts.py plan                     # families + weights in fonts/families.json
    python3 $ENGINE/fonts.py fetch --commit SHA       # pull them from google/fonts at a pinned commit (gh api, raw)
    python3 $ENGINE/fonts.py check                    # manifest hashes match the files; every listed family present
    python3 $ENGINE/fonts.py css FAMILY [FAMILY …]    # @font-face rules for those families (paths fonts/<file>)
    python3 $ENGINE/fonts.py notices FAMILY [FAMILY …]  # third-party notices for those families

Renders never fetch fonts. The kit's own three families live in kit/fonts; any other family a project names in its
fonts.json is copied from this engine's fonts/ folder. To add one: list it in fonts/families.json ({family: weights})
and run `fetch` with a google/fonts commit. Variable fonts are instanced to those weights (fontTools instancer, other
axes at their defaults); static families use the nearest cut. Output is woff2, recorded in manifest.json with sha256,
the source path and the licence, whose text is kept in fonts/LICENCES.

`fetch` converts and instances fonts, which makes them modified versions. A font whose OFL text has a Reserved Font
Name (IBM Plex, for one) may not be shared that way under its own name, so `fetch` refuses it: use the maker's own
woff2 files instead, as kit/fonts does.

A family may carry a reason it is held at this commit in the manifest's optional `pin_reason` map ({family: text});
fetch keeps it, check validates it. A font bump changes renders: check your goldens first.

The pure parts (plan, css, weight choice) are tested without the network; fetch is the only step that touches it.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE / "fonts"
FAMILIES = LIB / "families.json"  # {family: [weights]} to vendor
SCHEMA_VERSION = 1
REPO = "google/fonts"
LICENCE_DIRS = ("ofl", "apache", "ufl")
# the licences a vendored font may have, with what each asks of us.
LICENCE_ALLOWLIST = {
    "OFL-1.1": "embed and ship freely; keep the licence text; never sell the font on its own",
    "Apache-2.0": "keep the licence text (and any NOTICE) with the copy",
    "UFL-1.0": "embed and ship freely; keep the licence text; a modified font must be renamed",
}

# --------------------------------------------------------------------------------------------------- pure


def family_dir(family: str) -> str:
    """google/fonts folder name: lower case, no spaces ("IBM Plex Sans" → "ibmplexsans")."""
    return re.sub(r"[^a-z0-9]", "", family.lower())


def slug(family: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", family)


def plan(families: dict[str, list[int]]) -> dict[str, list[int]]:
    """{family: sorted unique weights}, sorted by family; a family with no valid weight fails loudly. Pure."""
    out = {}
    for fam, ws in sorted(families.items()):
        if not ws or not all(isinstance(w, int) and 1 <= w <= 1000 for w in ws):
            raise SystemExit(f"fonts: {fam}: weights must be whole numbers from 1 to 1000 (got {ws!r})")
        out[fam] = sorted(set(ws))
    return out


def reserved_name(licence_text: str) -> str:
    """The Reserved Font Name an OFL text declares in its copyright lines, or "". Pure."""
    head = licence_text.split("This Font Software is licensed", 1)[0]
    m = re.search(r"Reserved Font Names?\s+(.+)", head, re.I)
    return m[1].strip().strip('."“”') if m else ""


def nearest(available: list[int], want: int) -> int:
    """The available weight nearest `want`; ties go to the heavier one. Pure."""
    if not available:
        raise ValueError("no weights available")
    return min(available, key=lambda w: (abs(w - want), -w))


def font_face_css(entries: list[dict], prefix: str = "fonts/") -> str:
    """@font-face rules (one per file), sorted by family then weight; font-display block. Pure."""
    rows = sorted(entries, key=lambda e: (e["family"], e["weight"]))
    return "\n".join(f"@font-face{{font-family:'{e['family']}';font-style:normal;font-weight:{e['weight']};"
                     f"font-display:block;src:url('{prefix}{e['file']}') format('woff2')}}" for e in rows) + "\n"


def entries_for(manifest: dict, families: list[str]) -> list[dict]:
    """The manifest files of these families; unknown names fail loudly with the nearest known ones."""
    known = sorted({e["family"] for e in manifest["files"]})
    out = []
    for fam in families:
        hits = [e for e in manifest["files"] if e["family"] == fam]
        if not hits:
            import difflib
            near = difflib.get_close_matches(fam, known, n=3)
            raise SystemExit(f"fonts: '{fam}' is not vendored" + (f" (did you mean {', '.join(near)}?)" if near else "")
                             + "; add it to fonts/families.json and run fonts.py fetch (the kit's own families need no entry)")
        out += hits
    return out


def pin_reason_problems(manifest: dict) -> list[str]:
    """Problems with the manifest's optional `pin_reason` map: a dict of vendored family → non-empty text. Pure."""
    pr = manifest.get("pin_reason")
    if pr is None:
        return []
    if not isinstance(pr, dict):
        return [f"pin_reason must be a map of family → reason, not {type(pr).__name__}"]
    import difflib
    known = sorted({e["family"] for e in manifest["files"]})
    errs = []
    for fam, why in sorted(pr.items()):
        if fam not in known:
            near = difflib.get_close_matches(fam, known, n=1)
            errs.append(f"pin_reason: '{fam}' is not a vendored family" + (f" (did you mean {near[0]}?)" if near else ""))
        if not isinstance(why, str) or not why.strip():
            errs.append(f"pin_reason['{fam}'] must be a non-empty string saying why the font is held")
    return errs


def notices_text(manifest: dict, families: list[str], licence_text) -> str:
    """Third-party notices for these families: family, licence, source paths at the pinned commit, the pin reason
    when there is one, then the licence text (`licence_text(licence_file)`), once per family. Sorted, no dates. Pure."""
    kit = {"files": manifest["files"] + manifest.get("kit", [])}  # the kit's own families carry notices too
    entries = entries_for(kit, sorted(set(families)))
    pins = manifest.get("pin_reason") or {}
    out = []
    for fam in sorted({e["family"] for e in entries}):
        cuts = [e for e in entries if e["family"] == fam]
        lic, lic_file = cuts[0]["licence"], cuts[0]["licence_file"]
        body = licence_text(lic_file).strip()
        if not body:
            raise SystemExit(f"fonts: {fam}: empty licence text {lic_file}; re-run fonts.py fetch")
        srcs = ", ".join(sorted({e["source"] for e in cuts}))
        head = (f"{fam} ({lic}), weights {', '.join(map(str, sorted({e['weight'] for e in cuts})))}\n"
                f"source: {cuts[0].get('origin') or manifest['source'] + '@' + manifest['commit']} {srcs}\n")
        if fam in pins:
            head += f"pinned: {pins[fam]}\n"
        out.append(f"{head}\n{body}\n")
    return ("\n" + "-" * 72 + "\n\n").join(out)


# --------------------------------------------------------------------------------------------------- I/O


def wanted() -> dict[str, list[int]]:
    return plan(json.loads(FAMILIES.read_text()))


def gh_raw(path: str, ref: str) -> bytes:
    r = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github.raw", f"repos/{REPO}/contents/{path}?ref={ref}"],
                       capture_output=True)
    if r.returncode:
        raise RuntimeError(f"gh api {path}@{ref[:7]}: {r.stderr.decode()[:200]}")
    return r.stdout


def gh_list(path: str, ref: str) -> list[str] | None:
    r = subprocess.run(["gh", "api", f"repos/{REPO}/contents/{path}?ref={ref}", "--jq", ".[].name"], capture_output=True, text=True)
    return None if r.returncode else r.stdout.split()


def build_weight(ttf: bytes, want: int):
    """(woff2 bytes, actual weight) from one source TTF: a variable font is instanced at `want` (clamped to its
    range), a static one keeps its own weight."""
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    # recalcTimestamp=False: saving otherwise stamps head.modified with the current time, so the same source would
    # give different bytes on every run (found by tests/test_fonts.py)
    f = TTFont(io.BytesIO(ttf), recalcTimestamp=False)
    if "fvar" in f:
        axes = {a.axisTag: a for a in f["fvar"].axes}
        loc = {tag: a.defaultValue for tag, a in axes.items()}
        w = want
        if "wght" in axes:
            w = int(min(max(want, axes["wght"].minValue), axes["wght"].maxValue))
            loc["wght"] = w
        f = instancer.instantiateVariableFont(f, loc, updateFontNames=False)
        f["OS/2"].usWeightClass = w
    else:
        w = f["OS/2"].usWeightClass
    f.flavor = "woff2"
    buf = io.BytesIO()
    f.save(buf)
    return buf.getvalue(), w


def fetch(commit: str) -> dict:
    from fontTools import version as ft_version
    from fontTools.ttLib import TTFont
    LIB.mkdir(exist_ok=True)
    (LIB / "LICENCES").mkdir(exist_ok=True)
    files = []
    for fam, weights in wanted().items():
        d = family_dir(fam)
        lic_dir = names = None
        for ld in LICENCE_DIRS:
            names = gh_list(f"{ld}/{d}", commit)
            if names:
                lic_dir = ld
                break
        if not lic_dir:
            raise SystemExit(f"fonts: {fam} not found under {'/'.join(LICENCE_DIRS)}/{d} at {commit[:7]}")
        lic_file = "OFL.txt" if lic_dir == "ofl" else "LICENSE.txt" if lic_dir == "apache" else "UFL.txt"
        lic = gh_raw(f"{lic_dir}/{d}/{lic_file}", commit)
        if rfn := reserved_name(lic.decode(errors="replace")):
            raise SystemExit(f"fonts: {fam} has the Reserved Font Name '{rfn}': a converted copy may not be shared under "
                             "that name\n  fix: take it out of fonts/families.json and use the maker's own woff2 files")
        (LIB / "LICENCES" / f"{d}.txt").write_bytes(lic)
        upright = [n for n in names if n.endswith(".ttf") and "Italic" not in n]
        var = [n for n in upright if "[" in n]
        if var:
            src = {var[0]: gh_raw(f"{lic_dir}/{d}/{var[0]}", commit)}
            pick = {w: var[0] for w in weights}
        else:
            src = {n: gh_raw(f"{lic_dir}/{d}/{n}", commit) for n in upright}
            have = {TTFont(io.BytesIO(b))["OS/2"].usWeightClass: n for n, b in src.items()}
            pick = {w: have[nearest(sorted(have), w)] for w in weights}
        done = set()
        for want, name in pick.items():
            data, w = build_weight(src[name], want)
            if w in done:
                continue  # a static family whose nearest cut serves two wanted weights
            done.add(w)
            fn = f"{slug(fam)}-{w}.woff2"
            (LIB / fn).write_bytes(data)
            files.append({"family": fam, "weight": w, "file": fn, "sha256": hashlib.sha256(data).hexdigest(),
                          "source": f"{lic_dir}/{d}/{name}", "licence": "OFL-1.1" if lic_dir == "ofl" else "Apache-2.0" if lic_dir == "apache" else "UFL-1.0",
                          "licence_file": f"LICENCES/{d}.txt"})
        print(f"{fam:26} {lic_dir}/{d}  weights {sorted(done)}")
    m = {"schema_version": SCHEMA_VERSION, "source": REPO, "commit": commit, "fonttools": ft_version,
         "files": sorted(files, key=lambda e: (e["family"], e["weight"]))}
    old = json.loads((LIB / "manifest.json").read_text()) if (LIB / "manifest.json").exists() else {}
    m.update({k: old[k] for k in ("kit", "pin_reason") if k in old})  # hand-kept parts outlive a re-fetch
    (LIB / "manifest.json").write_text(json.dumps(m, indent=1) + "\n")
    return m


def load_manifest() -> dict:
    p = LIB / "manifest.json"
    if not p.exists():
        raise SystemExit("fonts: no fonts/manifest.json; run fonts.py fetch")
    m = json.loads(p.read_text())
    if m.get("schema_version") != SCHEMA_VERSION:
        raise SystemExit(f"fonts: manifest schema_version {m.get('schema_version')} (want {SCHEMA_VERSION}); re-run fetch")
    return m


def notices(families: list[str]) -> str:
    """The notices text for these vendored families (unknown ones fail with did-you-mean); "" for none."""
    if not families:
        return ""
    def read(rel):
        p = LIB / rel
        if not p.exists():
            raise SystemExit(f"fonts: licence file {rel} missing; run fonts.py check")
        return p.read_text()
    return notices_text(load_manifest(), families, read)


def check() -> list[str]:
    m = load_manifest()
    errs = []
    for e in m["files"] + m.get("kit", []):
        p = (LIB / e["file"]).resolve()
        if not p.exists():
            errs.append(f"{e['file']}: missing")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != e["sha256"]:
            errs.append(f"{e['file']}: sha256 differs from the manifest")
        if not (LIB / e["licence_file"]).exists():
            errs.append(f"{e['file']}: licence file {e['licence_file']} missing")
        if e["licence"] not in LICENCE_ALLOWLIST:
            errs.append(f"{e['file']}: licence {e['licence']} is not on LICENCE_ALLOWLIST ({', '.join(LICENCE_ALLOWLIST)})")
    errs += pin_reason_problems(m)
    have = {e["family"] for e in m["files"]}
    errs += [f"'{f}' is in families.json but not vendored (run fonts.py fetch)" for f in wanted() if f not in have]
    return errs


def main() -> None:
    ap = argparse.ArgumentParser(description="vendored typefaces")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    f = sub.add_parser("fetch")
    f.add_argument("--commit", required=True, help="google/fonts commit SHA to pin")
    sub.add_parser("check")
    c = sub.add_parser("css")
    c.add_argument("families", nargs="+")
    n = sub.add_parser("notices")
    n.add_argument("families", nargs="+")
    a = ap.parse_args()
    if a.cmd == "plan":
        print(json.dumps(wanted(), indent=1))
    elif a.cmd == "fetch":
        if not re.fullmatch(r"[0-9a-f]{40}", a.commit):
            raise SystemExit("fonts: --commit must be a full 40-character SHA (pinned, not a branch)")
        m = fetch(a.commit)
        print(f"{len(m['files'])} files from {REPO}@{a.commit[:7]}")
    elif a.cmd == "check":
        errs = check()
        print("\n".join(errs) or f"fonts: {sum(len(load_manifest().get(k, [])) for k in ('files', 'kit'))} files ok")
        sys.exit(1 if errs else 0)
    elif a.cmd == "notices":
        sys.stdout.write(notices(a.families))
    else:
        sys.stdout.write(font_face_css(entries_for(load_manifest(), a.families)))


if __name__ == "__main__":
    main()
