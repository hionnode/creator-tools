#!/usr/bin/env python3
"""kitbisect — find the first kit snapshot where `xv kit-demo --check` fails. Run through `xv bisect`.

    ./xv bisect SNAP SNAP … [--trust-ends] [--json]     # oldest first; headless, not while a render runs

A snapshot is any of:
  a git commit of the repository  (e.g. HEAD~3): this engine's kit/ as it was then, read with `git archive`
  a folder                        a kit copy (holding desk.js) or a project that has one in kit/
  a tarball (.tar, .tar.gz, .tgz) holding either of those; members are checked with safepath before extraction
Each is checked with its own demo scenes and goldens when it has kit/demo (so the check is that snapshot's own
`kit-demo --check`), else with the current ones.

The search is a plain binary search over the list: the first snapshot is assumed good and the last bad, and both
are tested first unless --trust-ends. Every step is printed (index, snapshot, pass/fail), and the result names the
first failing snapshot and the last passing one before it. `plan`/`Bisect` are pure; `materialise` reads git or
the disk; xv runs the check. Idea seen in Graphite's contributor docs (a guided bisect over build links).
"""
from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path

import safepath

SCHEMA_VERSION = 1
HERE = Path(__file__).resolve().parent


class BisectError(ValueError):
    pass


class Bisect:
    """Binary search for the first bad index in [0, n). Feed it results with mark(); next() says what to test."""

    def __init__(self, n: int, trust_ends: bool = False):
        if n < 2:
            raise BisectError(f"bisect needs at least 2 snapshots (got {n})\n  fix: list an older good one and the bad one")
        self.n, self.steps = n, []
        self.good, self.bad = (0, n - 1) if trust_ends else (None, None)
        self.verdict = None  # set when the search ends early: "first-is-bad" / "last-is-good"

    def next(self) -> int | None:
        if self.verdict:
            return None
        if self.good is None:
            return 0
        if self.bad is None:
            return self.n - 1
        return None if self.bad - self.good <= 1 else (self.good + self.bad) // 2

    def mark(self, i: int, ok: bool) -> None:
        if i != self.next():
            raise BisectError(f"marked {i}, but the next to test is {self.next()}")
        self.steps.append({"index": i, "ok": bool(ok)})
        if self.good is None:
            if not ok:
                self.verdict = "first-is-bad"
            self.good = 0
        elif self.bad is None:
            if ok:
                self.verdict = "last-is-good"
            self.bad = self.n - 1
        elif ok:
            self.good = i
        else:
            self.bad = i

    def result(self) -> dict:
        if self.next() is not None:
            raise BisectError("the search is not finished")
        if self.verdict == "first-is-bad":
            return {"verdict": "first-is-bad", "first_bad": 0, "last_good": None, "steps": self.steps}
        if self.verdict == "last-is-good":
            return {"verdict": "last-is-good", "first_bad": None, "last_good": self.n - 1, "steps": self.steps}
        return {"verdict": "found", "first_bad": self.bad, "last_good": self.good, "steps": self.steps}


def run(snapshots: list[str], test, trust_ends: bool = False, say=print) -> dict:
    """Drive a Bisect with `test(snapshot) -> bool` (True = kit-demo --check passes). Returns the JSON report."""
    b = Bisect(len(snapshots), trust_ends)
    while (i := b.next()) is not None:
        ok = test(snapshots[i])
        b.mark(i, ok)
        say(f"step {len(b.steps)}: [{i}] {snapshots[i]}: {'pass' if ok else 'FAIL'}")
    r = b.result()
    name = lambda i: None if i is None else snapshots[i]  # noqa: E731
    return {"schema_version": SCHEMA_VERSION, "snapshots": snapshots, **r,
            "first_bad_snapshot": name(r["first_bad"]), "last_good_snapshot": name(r["last_good"])}


def summary(rep: dict) -> str:
    if rep["verdict"] == "first-is-bad":
        return f"already failing at the oldest snapshot ({rep['snapshots'][0]}): list an older good one"
    if rep["verdict"] == "last-is-good":
        return f"the newest snapshot ({rep['snapshots'][-1]}) passes: nothing to find"
    return (f"first failing: {rep['first_bad_snapshot']} (last passing: {rep['last_good_snapshot']}) "
            f"in {len(rep['steps'])} checks")


# --------------------------------------------------------------------------------------------------- snapshots
def kind_of(snap: str) -> str:
    p = Path(snap)
    if p.is_dir():
        return "dir"
    if p.is_file() and (snap.endswith((".tar", ".tar.gz", ".tgz"))):
        return "tar"
    return "git"


def find_kit(root: Path) -> Path:
    for k in (root, root / "kit"):
        if (k / "desk.js").is_file():
            return k
    raise BisectError(f"{root}: no desk.js here or in kit/\n  fix: point at a kit copy or a project")


def safe_extract(data: bytes, dest: Path, prefix: str = "") -> None:
    """Extract a tar's regular files and folders under `dest`; any unsafe member name stops the extraction."""
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        for m in tf.getmembers():
            name = m.name[len(prefix):] if prefix and m.name.startswith(prefix) else m.name
            name = name.rstrip("/")
            if not name or name == ".":
                continue
            if not (m.isfile() or m.isdir()):
                raise BisectError(f"archive member {m.name!r} is a link or device: refused")
            target = safepath.inside(dest, name)
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(tf.extractfile(m).read())


def materialise(snap: str, dest: Path, git_root: Path) -> Path:
    """Put snapshot `snap` under `dest` and return its kit folder."""
    k = kind_of(snap)
    if k == "dir":
        return find_kit(Path(snap).resolve())
    if k == "tar":
        safe_extract(Path(snap).read_bytes(), dest)
        return find_kit(dest)
    try:
        kit_in_repo = (HERE / "kit").relative_to(git_root.resolve()).as_posix()
    except ValueError:
        raise BisectError(f"this engine is not inside the git repository {git_root}")
    r = subprocess.run(["git", "-C", str(git_root), "archive", "--format=tar", snap, kit_in_repo],
                       capture_output=True)
    if r.returncode:
        raise BisectError(f"{snap!r} is not a folder, a tarball or a commit with {kit_in_repo}: "
                          f"{r.stderr.decode(errors='replace').strip()[-200:]}\n  fix: check the name (git log --oneline)")
    safe_extract(r.stdout, dest, kit_in_repo + "/")
    return find_kit(dest)
