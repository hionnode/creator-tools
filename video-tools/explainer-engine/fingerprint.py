"""The render fingerprint: which render a set of review notes was made on (the stale-feedback guard).

    python3 $ENGINE/fingerprint.py <project>            # prints the fingerprint of the video a review page shows
    python3 $ENGINE/fingerprint.py <project> --check FILE   # warnings for pasted feedback (FILE or - for stdin)

The video a review page shows is final.mp4, else preview.mp4 (`pick_video`). Its fingerprint is
  video:<12 hex>    sha256 of the file's size, first MiB and last MiB (the whole file when ≤ 2 MiB)
It hashes the video itself, not render_batch.py's .render.json: that file holds a sha1 of the render's *sources*
and is overwritten by every render, so a draft rendered after the final (or finish.py re-run by hand) would make
the same final.mp4 look new, or a new one look old. `inputs_label` still reads .render.json, for display only.

The review page stamps its "Copy feedback" text with `render: <fingerprint>` (`stamp_line`); `check_feedback`
compares a pasted text's stamps with the current fingerprint. Pure functions take data, not paths, except the three
readers at the top (`pick_video`, `fingerprint`, `inputs_label`).
"""
import argparse, hashlib, json, re, sys
from pathlib import Path

MIB = 1 << 20
VIDEOS = ("final.mp4", "preview.mp4")  # the order a review page prefers
STAMP = re.compile(r"^\s*render:\s*(\S+)\s*$", re.M)


# ---------------------------------------------------------------- I/O
def pick_video(project: Path) -> Path:
    """final.mp4, else preview.mp4. Fails loudly with the command that makes one."""
    for name in VIDEOS:
        if (project / name).exists():
            return project / name
    sys.exit(f"{project.name}: no final.mp4 or preview.mp4 to review.\n"
             f"  fix: ./xv render {num(project.name)} --draft   (or ./xv render {num(project.name)} for the final)")


def fingerprint(project: str | Path) -> str:
    """The fingerprint of the video a review page of `project` shows: a hash of the file itself."""
    video = pick_video(Path(project).resolve())
    size = video.stat().st_size
    with video.open("rb") as f:
        head = f.read(MIB)
        tail = b""
        if size > 2 * MIB:
            f.seek(size - MIB)
            tail = f.read(MIB)
        elif size > MIB:
            tail = f.read()  # the rest; together with head that is the whole file
    return video_fp(size, head, tail)


def inputs_label(project: str | Path) -> str | None:
    """render_batch's sources fingerprint ('inputs:<12 hex>') when .render.json describes the video a review page
    shows; None otherwise. For display next to the video fingerprint, never for the stale check."""
    p = Path(project).resolve()
    rj = p / ".render.json"
    if not rj.exists():
        return None
    meta = json.loads(rj.read_text())
    video = next((n for n in VIDEOS if (p / n).exists()), None)
    return inputs_fp(meta["fingerprint"]) if meta.get("fingerprint") and meta.get("output") == video else None


# ---------------------------------------------------------------- pure
def num(name: str) -> str:
    """The video number an ./xv command takes: '00-overview' → '00'; a name without one is returned whole."""
    m = re.match(r"(\d\d)-", name)
    return m[1] if m else name


def inputs_fp(sha1_hex: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{12,}", sha1_hex):
        raise ValueError(f"not a hex fingerprint: {sha1_hex!r} (fix: re-render so .render.json is rewritten)")
    return "inputs:" + sha1_hex[:12]


def video_fp(size: int, head: bytes, tail: bytes) -> str:
    h = hashlib.sha256()
    h.update(str(size).encode() + b"\n")
    h.update(head)
    h.update(tail)
    return "video:" + h.hexdigest()[:12]


def stamp_line(fp: str) -> str:
    """The header line the review page puts in its exported notes."""
    return f"render: {fp}"


def stamps(text: str) -> list[str]:
    """Every fingerprint stamped in a pasted text, in order, without repeats."""
    out: list[str] = []
    for fp in STAMP.findall(text):
        if fp not in out:
            out.append(fp)
    return out


def check_feedback(text: str, current_fp: str) -> list[str]:
    """Warnings for pasted feedback against the current render. [] when every stamp matches.
    Each string starts with 'warning:' (act on it: re-check the notes) or 'info:' (nothing to check against)."""
    found = stamps(text)
    if not found:
        return ["info: these notes carry no render stamp (e.g. storyboard notes), so they can't be checked "
                f"against the current render ({current_fp})"]
    return [f"warning: these notes were made on an older render ({fp}; now {current_fp}); re-check them against "
            "the current video before acting" for fp in found if fp != current_fp]


def main() -> None:
    ap = argparse.ArgumentParser(description="The render fingerprint of a project's review video.")
    ap.add_argument("project")
    ap.add_argument("--check", metavar="FILE", help="pasted feedback to check (- for stdin)")
    a = ap.parse_args()
    fp = fingerprint(a.project)
    if not a.check:
        print(fp)
        return
    text = sys.stdin.read() if a.check == "-" else Path(a.check).read_text()
    for w in check_feedback(text, fp):
        print(w)


if __name__ == "__main__":
    main()
