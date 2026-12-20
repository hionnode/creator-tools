#!/usr/bin/env python3
"""migrate — versioned upgrades of a project's JSON files, run on the raw JSON before anything loads it.

    python3 $ENGINE/migrate.py check <project> [--json]    # what an upgrade would change; nothing is written
    python3 $ENGINE/migrate.py apply <project>             # write the upgraded files (only those that change)
    python3 $ENGINE/migrate.py aliases                     # the alias table and its guards (exit 1 on a problem)

One place for format changes, instead of each loader patching old shapes on its own:

  MIGRATIONS  {kind: [(from_version, fn)]}: fn takes the raw dict at `from_version` and returns it at a higher
              version. `upgrade(kind, doc)` applies the steps in order until the kind's CURRENT version. A file
              with no schema_version is version 0. A version newer than CURRENT fails loudly (a newer engine wrote it).
  LEGACY      versions read as they are because no faithful upgrade exists: a v0 timeline.json (the first format)
              has scene starts off the frame grid, and snapping them would move every cut. invariants.py relaxes
              the grid rule for it instead.
  ALIASES     renamed names, (kind, old, new, why): applied to scene text by `apply_aliases`. Guarded by
              `alias_problems`: the table is not empty, no old name is listed twice, no old name is also a new one
              (no chains), and every new name exists in the kit today.

Upgrading a current file changes nothing (`upgrade` returns no changes); tests/test_steps.py asserts that for
every file the engine writes. Idea seen in Graphite (MIT/Apache-2.0). Pure functions take data; the
CLI reads and writes files. Same input → byte-identical output.
"""
from __future__ import annotations

import argparse
import copy
import difflib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_VERSION = 1  # of this tool's own JSON report


class MigrateError(ValueError):
    pass


# --------------------------------------------------------------------------------------------------- upgrades
def _check_v0_to_v2(doc: dict) -> dict:
    """.check.json in its first format ({passed, errors, when, summary}) → the shape xv.check() writes today (v2):
    the fields it did not record yet are filled with "not measured" values, never invented results."""
    doc["schema_version"] = 2
    doc.setdefault("hyperframes", None)
    doc.setdefault("warnings", None)  # not recorded then; None, not 0, so nothing reads it as "no warnings"
    doc.setdefault("caption_zone", [])
    return doc


# the version each kind's writer produces today
CURRENT = {"timeline": 1, "check": 2, "goldens": 1, "partial": 1, "invariants": 1, "assets": 1}
LEGACY = {"timeline": {0}}
MIGRATIONS: dict[str, list[tuple[int, callable]]] = {
    "check": [(0, _check_v0_to_v2)],
}
# which file in a project holds which kind (the CLI walks these)
FILES = {"timeline": "timeline.json", "check": ".check.json", "goldens": "goldens.json"}


def version(doc) -> int:
    """schema_version of a raw document; a bare list (scenes.json) or a dict without one is version 0."""
    if isinstance(doc, dict) and "schema_version" in doc:
        v = doc["schema_version"]
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise MigrateError(f"schema_version {v!r} is not a whole number ≥ 0\n  fix: correct the file by hand")
        return v
    return 0


def field_changes(old, new, path: str = "") -> list[str]:
    """Plain-language list of what differs between two JSON values, one line per field (sorted, so stable)."""
    if isinstance(old, dict) and isinstance(new, dict):
        out = []
        for k in sorted(set(old) | set(new), key=str):
            p = f"{path}.{k}" if path else str(k)
            if k not in old:
                out.append(f"{p}: added {json.dumps(new[k], sort_keys=True)}")
            elif k not in new:
                out.append(f"{p}: removed")
            else:
                out += field_changes(old[k], new[k], p)
        return out
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return [c for i, (a, b) in enumerate(zip(old, new)) for c in field_changes(a, b, f"{path}[{i}]")]
    if old != new or type(old) is not type(new):
        return [f"{path or '(root)'}: {json.dumps(old, sort_keys=True)} → {json.dumps(new, sort_keys=True)}"]
    return []


def upgrade(kind: str, doc):
    """(upgraded copy, changes). Never mutates `doc`. A current or legacy document comes back equal, with []."""
    if kind not in CURRENT:
        near = difflib.get_close_matches(kind, list(CURRENT), n=2)
        raise MigrateError(f"unknown kind {kind!r}\n  fix: one of {', '.join(sorted(CURRENT))}"
                           + (f" (did you mean {', '.join(near)}?)" if near else ""))
    cur, want = copy.deepcopy(doc), CURRENT[kind]
    steps = dict(MIGRATIONS.get(kind, []))
    v = version(cur)
    if v > want:
        raise MigrateError(f"{kind}: schema_version {v} is newer than this engine reads ({want})\n"
                           "  fix: update the engine, or rebuild the file with this engine")
    while v < want:
        if v in steps:
            nxt = steps[v](cur)
            nv = version(nxt)
            if nv <= v:
                raise MigrateError(f"{kind}: the v{v} upgrade did not raise schema_version (got {nv})")
            cur, v = nxt, nv
        elif v in LEGACY.get(kind, set()):
            break  # read as it is (see LEGACY)
        else:
            raise MigrateError(f"{kind}: no upgrade from schema_version {v}\n  fix: rebuild the file with this engine")
    return cur, field_changes(doc, cur)


def load(path: Path, kind: str):
    """Read raw JSON and upgrade it in memory: (doc, changes). Loud on a broken file."""
    try:
        raw = json.loads(Path(path).read_text())
    except json.JSONDecodeError as e:
        raise MigrateError(f"{path}: not JSON ({e.msg} at line {e.lineno})\n  fix: rebuild it with the step that writes it")
    return upgrade(kind, raw)


def registry_problems(migrations: dict = MIGRATIONS, current: dict = CURRENT) -> list[str]:
    """The registry's own guards: known kinds, one step per from-version, steps below the current version."""
    out = []
    for kind, steps in sorted(migrations.items()):
        if kind not in current:
            out.append(f"migrations for unknown kind {kind!r}")
            continue
        froms = [f for f, _ in steps]
        if len(set(froms)) != len(froms):
            out.append(f"{kind}: a from-version is listed twice ({froms})")
        if any(f >= current[kind] for f in froms):
            out.append(f"{kind}: a step starts at or above the current version {current[kind]}")
    return out


# --------------------------------------------------------------------------------------------------- aliases
ALIASES: list[tuple[str, str, str, str]] = [
    ("css-var", "--dk-sans", "--body",
     "older demo scenes used a variable desk.css never defined, so they fell back to the browser's sans-serif"),
]
ALIAS_KINDS = ("css-var", "helper", "pure")


def kit_names(kind: str, kit: Path = HERE / "kit") -> set[str]:
    """Names that exist in the kit today: CSS variables desk.css defines, D.* helpers, Desk.* exports."""
    if kind == "css-var":
        return set(re.findall(r"(--[\w-]+)\s*:", (kit / "desk.css").read_text()))
    sys.path.insert(0, str(HERE))
    import kitdemo  # the coverage test's own parsers, so both agree on what a helper is
    js = (kit / "desk.js").read_text()
    if kind == "helper":
        return set(kitdemo.kit_helpers(js))
    if kind == "pure":
        return set(kitdemo.pure_functions(js))
    raise MigrateError(f"unknown alias kind {kind!r}\n  fix: one of {', '.join(ALIAS_KINDS)}")


def alias_problems(aliases: list = ALIASES, exists=kit_names) -> list[str]:
    """Guards on the alias table (empty list = fine). `exists(kind)` gives the names that exist now."""
    if not aliases:
        return ["the alias table is empty: every upgrade it drives would silently stop"]
    out, seen = [], set()
    olds = {(k, o) for k, o, _, _ in aliases}
    for k, old, new, why in aliases:
        if k not in ALIAS_KINDS:
            out.append(f"{old}: unknown kind {k!r} (one of {', '.join(ALIAS_KINDS)})")
            continue
        if (k, old) in seen:
            out.append(f"{k} {old}: listed twice")
        seen.add((k, old))
        if (k, new) in olds:
            out.append(f"{k} {old} → {new}: {new} is itself renamed (a chain): point {old} at the final name")
        if old == new:
            out.append(f"{k} {old}: renamed to itself")
        if new not in exists(k):
            out.append(f"{k} {old} → {new}: {new} does not exist in the kit")
        if not why.strip():
            out.append(f"{k} {old}: no reason given")
    return out


def _alias_pattern(kind: str, old: str) -> re.Pattern:
    if kind == "css-var":
        return re.compile(re.escape(old) + r"(?![\w-])")
    if kind == "helper":
        return re.compile(r"(?<![\w.])D\." + re.escape(old) + r"(?=\s*\()")
    return re.compile(r"(?<![\w.])Desk\." + re.escape(old) + r"(?![\w$])")


def apply_aliases(text: str, aliases: list = ALIASES) -> tuple[str, list[str]]:
    """Scene text with renamed names replaced: (text, changes as 'line N: old → new'). Pure."""
    changes = []
    for kind, old, new, _ in aliases:
        pat = _alias_pattern(kind, old)
        for m in pat.finditer(text):
            changes.append((text[:m.start()].count("\n") + 1, f"{old} → {new}"))
        repl = {"css-var": new, "helper": f"D.{new}", "pure": f"Desk.{new}"}[kind]
        text = pat.sub(repl, text)
    return text, [f"line {n}: {c}" for n, c in sorted(changes)]


# --------------------------------------------------------------------------------------------------- project
def plan(proj: Path) -> dict:
    """What an upgrade of `proj` would change: JSON files by kind, scene files by alias. Reads only."""
    files = []
    for kind, name in FILES.items():
        f = proj / name
        if f.exists():
            doc, changes = load(f, kind)
            files.append({"file": name, "kind": kind, "from": version(json.loads(f.read_text())),
                          "to": version(doc), "changes": changes})
    for f in sorted((proj / "scenes").glob("*.html")) if (proj / "scenes").is_dir() else []:
        _, changes = apply_aliases(f.read_text())
        if changes:
            files.append({"file": f"scenes/{f.name}", "kind": "scene", "changes": changes})
    return {"schema_version": SCHEMA_VERSION, "project": proj.name,
            "changed": sum(bool(x["changes"]) for x in files), "files": files}


def apply(proj: Path) -> list[str]:
    """Write every file `plan` would change; returns the files written (none for a current project)."""
    written = []
    for kind, name in FILES.items():
        f = proj / name
        if f.exists():
            doc, changes = load(f, kind)
            if changes:
                f.write_text(json.dumps(doc, indent=1) + "\n")
                written.append(name)
    for f in sorted((proj / "scenes").glob("*.html")) if (proj / "scenes").is_dir() else []:
        text, changes = apply_aliases(f.read_text())
        if changes:
            f.write_text(text)
            written.append(f"scenes/{f.name}")
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="versioned upgrades of a project's JSON files and renamed names")
    ap.add_argument("action", choices=["check", "apply", "aliases"])
    ap.add_argument("project", nargs="?")
    ap.add_argument("--json", action="store_true", help="check: print the plan as JSON")
    a = ap.parse_args(argv)
    if a.action == "aliases":
        probs = alias_problems() + registry_problems()
        for k, o, n, why in ALIASES:
            print(f"{k:8} {o} → {n}  ({why})")
        for p in probs:
            print(f"problem: {p}")
        return 1 if probs else 0
    if not a.project:
        print(f"migrate {a.action}: give a project folder\n  fix: python3 migrate.py {a.action} <project>", file=sys.stderr)
        return 2
    proj = Path(a.project).resolve()
    if not proj.is_dir():
        print(f"migrate: no project folder {a.project}\n  fix: pass the folder that holds timeline.json", file=sys.stderr)
        return 2
    try:
        if a.action == "apply":
            w = apply(proj)
            print(f"{proj.name}: " + (f"upgraded {', '.join(w)}" if w else "already current, nothing written"))
            return 0
        p = plan(proj)
    except MigrateError as e:
        print(f"migrate: {e}", file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps(p, indent=1, sort_keys=True))
    else:
        for x in p["files"]:
            for c in x["changes"]:
                print(f"{x['file']}: {c}")
        print(f"{proj.name}: {p['changed']} file(s) would change" + (" (migrate.py apply to write them)" if p["changed"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
