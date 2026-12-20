#!/usr/bin/env python3
"""The run log: every `xv` command on a video, with its full output and the tool outputs it changed, kept in
one folder so one run can be compared with the next.

Turned on per project by `runs = "<dir>"` in `.xv.toml` (or a profile). xv re-runs itself as a child with
XV_RUNLOG_CHILD=1, streams the child's stdout + stderr to the terminal and to the step's output.txt, then copies every
output file whose content changed since the last step:

    <runs>/<series>-<video>/
      log.jsonl                    one line per command: seq, cmd, argv, started, ended, secs, exit, copied
      manifest.json                {relative path: sha256} as of the last step (what "changed" is measured against)
      gates.jsonl                  optional: approvals you record yourself, one JSON object per line
      steps/<seq>-<cmd>/output.txt the command's full output
      steps/<seq>-<cmd>/<path>     the outputs it changed, at their project-relative paths

    python3 runlog.py summary <run dir> [--json]   → a table of the steps (time, exit, files changed)

The log is a record, not an output: it carries wall-clock times on purpose. The copy is pure (`changed_outputs`).
"""
import argparse, fnmatch, hashlib, json, os, shutil, subprocess, sys, time
from pathlib import Path

SCHEMA_VERSION = 1
CHILD_ENV = "XV_RUNLOG_CHILD"
UNLOGGED = {"status", "issues", "sfx-screen", "kit-demo"}  # no single video to log against
OUTPUT_GLOBS = ("BRIEF.md", "SCRIPT.md", "STORYBOARD.md", "SOURCES.md", "scenes.json", "timeline.json", "cues.json",
                "notes.md", "FEEDBACK.md", "mix.flags.json", "vo/verify.json", "vo/words.json", "vo/voice.json",
                ".check.json", ".render.json", "review/*.json", "review/*.md", "snapshots/*/sheet.png",
                "scenes/*.html")
MAX_BYTES = 5_000_000


def is_child() -> bool:
    return os.environ.get(CHILD_ENV) == "1"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def outputs(proj: Path) -> dict[str, str]:
    """{project-relative path: sha256} of every output file worth keeping, sorted."""
    found = {}
    for f in sorted(proj.rglob("*")):
        rel = f.relative_to(proj).as_posix()
        if f.is_file() and f.stat().st_size <= MAX_BYTES and any(fnmatch.fnmatch(rel, g) for g in OUTPUT_GLOBS):
            found[rel] = sha(f)
    return found


def changed_outputs(now: dict[str, str], before: dict[str, str]) -> list[str]:
    """Paths that are new or whose content changed, in path order."""
    return [k for k in sorted(now) if before.get(k) != now[k]]


def run_id(series: Path, proj: Path) -> str:
    return f"{series.name}-{proj.name}"


def video_names(a) -> list[str]:
    names = list(getattr(a, "names", None) or [])
    for k in ("name", "num", "project"):
        if getattr(a, k, None):
            names.append(getattr(a, k))
    return names


def next_seq(run_dir: Path) -> int:
    log = run_dir / "log.jsonl"
    return 1 + (sum(1 for l in log.read_text().splitlines() if l.strip()) if log.exists() else 0)


def record(run_dir: Path, proj: Path, seq: int, cmd: str, argv: list[str], output: str, started: float,
           ended: float, code: int) -> dict:
    """Copy the outputs that changed into steps/<seq>-<cmd>/, write output.txt, append the log line."""
    step = run_dir / "steps" / f"{seq:03d}-{cmd}"
    step.mkdir(parents=True, exist_ok=True)
    (step / "output.txt").write_text(output)
    mf = run_dir / "manifest.json"
    before = json.loads(mf.read_text())["files"] if mf.exists() else {}
    now = outputs(proj)
    copied = changed_outputs(now, before)
    for rel in copied:
        (step / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(proj / rel, step / rel)
    mf.write_text(json.dumps({"schema_version": SCHEMA_VERSION, "files": now}, indent=1, sort_keys=True) + "\n")
    line = {"schema_version": SCHEMA_VERSION, "seq": seq, "cmd": cmd, "argv": argv, "video": proj.name,
            "project": str(proj), "started": round(started, 3), "ended": round(ended, 3),
            "secs": round(ended - started, 2), "exit": code, "copied": copied,
            "output": f"steps/{step.name}/output.txt"}
    with (run_dir / "log.jsonl").open("a") as f:
        f.write(json.dumps(line, sort_keys=True) + "\n")
    return line


def run_logged(a, argv: list[str], repo: Path, series: Path, runs_root: Path, resolve) -> int:
    """Run this xv command again as a child, tee its output, then record it against each video it named."""
    started = time.time()
    env = {**os.environ, CHILD_ENV: "1", "PYTHONUNBUFFERED": "1"}
    p = subprocess.Popen([sys.executable, *argv], cwd=Path.cwd(), env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1)
    buf = []
    for line in p.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()
        buf.append(line)
    code = p.wait()
    ended = time.time()
    for name in video_names(a):
        proj = resolve(name)
        if proj is None:
            continue
        run_dir = runs_root / run_id(series, proj)
        run_dir.mkdir(parents=True, exist_ok=True)
        rec = record(run_dir, proj, next_seq(run_dir), a.cmd, argv[1:], "".join(buf), started, ended, code)
        print(f"run log: {run_dir}/{rec['output']} ({len(rec['copied'])} outputs changed)")
    return code


def summary(run_dir: Path) -> list[dict]:
    log = run_dir / "log.jsonl"
    if not log.exists():
        sys.exit(f"no run log at {log} (is `runs = \"…\"` set in .xv.toml or the profile?)")
    rows = [json.loads(l) for l in log.read_text().splitlines() if l.strip()]
    gates = run_dir / "gates.jsonl"
    g = [json.loads(l) for l in gates.read_text().splitlines() if l.strip()] if gates.exists() else []
    return [{"seq": r["seq"], "cmd": r["cmd"], "secs": r["secs"], "exit": r["exit"], "changed": len(r["copied"])}
            for r in rows] + [{"gate": x.get("gate"), "step": x.get("step"), "status": x.get("status"),
                               "note": x.get("note", "")} for x in g]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="the xv run log")
    ap.add_argument("cmd", choices=["summary"])
    ap.add_argument("run_dir")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = summary(Path(a.run_dir))
    if a.json:
        print(json.dumps({"schema_version": SCHEMA_VERSION, "rows": rows}, indent=1))
        return 0
    for r in rows:
        if "seq" in r:
            print(f"{r['seq']:>3}  {r['cmd']:<9} {r['secs']:>8.1f}s  exit {r['exit']}  {r['changed']} changed")
        else:
            print(f"gate {r['gate']:>3}  {r['step']:<10} {r['status']:<9} {r['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
