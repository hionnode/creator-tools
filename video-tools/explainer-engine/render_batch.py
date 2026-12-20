"""Render several explainer projects one after another: HyperFrames render → finish.py (−14 LUFS, captions last).

    python3 $ENGINE/render_batch.py <series> 01-plan-a-bed 02-watering-plan … [--draft]

For each project: `npx hyperframes render -q delivery` (or `draft`) → renders/final-raw.mp4 (renders/raw.mp4),
then `finish.py` → final.mp4 (preview.mp4). One at a time: every render already uses all cores. Writes a line per
video to <parent>/renders.log and prints a summary; a failed video is reported and the batch moves on.
Batches queue themselves: each holds an exclusive lock on <parent>/.render.lock, so a batch started while another
runs waits its turn (start one per finished video without watching the clock).
"""
import fcntl, hashlib, json, re, subprocess, sys, time
from pathlib import Path

import hf  # the pinned, quiet HyperFrames CLI
import safepath

HERE = Path(__file__).resolve().parent
_SLOT = re.compile(r'<div id="(?P<id>[\w-]+)-slot" data-composition-id="(?P=id)"(?P<attrs>[^>]*)></div>')
_AUDIO = re.compile(r'<audio id="(?:vo|sfx)-(?P<rest>[\w-]+)"(?P<attrs>[^>]*)></audio>')
_REF = re.compile(r"""(?:src|href)="([^"#?]+)"|url\(['"]?([^'")#?]+)['"]?\)""")
_HEAD = re.compile(r'<(?:script|link)\b[^>]*?(?:src|href)="([^"]+)"')


def reason(tail: str) -> str:
    """Why a render failed, on one line: HyperFrames' last "✗" block, else the end of its output. Pure."""
    lines = [l.strip() for l in re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", tail).splitlines() if l.strip()]
    marks = [i for i, l in enumerate(lines) if l.startswith("✗")]
    return " · ".join(lines[marks[-1]:][:4] if marks else lines[-3:])[:300]


def fingerprint(p: Path) -> str:
    """What the render is made of: the master page, every composition and every voice clip. A rebuild that
    changes nothing keeps the fingerprint, so `xv status` only calls a final stale when it really is."""
    h = hashlib.sha1()
    for f in [p / "index.html", *sorted((p / "compositions").glob("*.html")), *sorted((p / "vo").glob("*.wav"))]:
        if f.exists():
            h.update(f.name.encode()); h.update(f.read_bytes())
    return h.hexdigest()


def _num(attrs: str, name: str) -> float:
    m = re.search(rf'{name}="(-?[\d.]+)"', attrs)
    return float(m[1]) if m else 0.0


def _file_digest(p: Path, ref: str, h) -> None:
    """Feed a referenced file into `h`: its name and bytes; a URL by its text; an unsafe or missing one by a marker."""
    if re.match(r"^[a-z][a-z0-9+.-]*:", ref, re.I):
        h.update(f"url {ref}\n".encode())
        return
    try:
        f = safepath.inside(p, ref)
    except safepath.SafePathError:
        h.update(f"unsafe {ref}\n".encode())
        return
    h.update(f"file {ref}\n".encode())
    h.update(f.read_bytes() if f.is_file() else b"(missing)")


def scene_keys(p: Path) -> dict[str, str]:
    """one key per scene, built only from what that scene's frames depend on:
    the page's shared scripts and styles (kit/desk.js, desk.css, libraries, the pinned GSAP URL), its composition,
    every file the composition references (fonts, images), its slot's length and track, and its own sounds placed
    relative to its slot (with the sound files). Another scene's edit, or this scene moving in time, keeps the key;
    a kit change changes every key. Recorded in .render.json and partial-<label>.json; nothing reuses a render by
    it yet. Idea seen in Graphite's fine-grained context caching RFC (MIT/Apache-2.0)."""
    idx = (p / "index.html").read_text() if (p / "index.html").exists() else ""
    shared = hashlib.sha1()
    for ref in _HEAD.findall(idx.split("<body", 1)[0]):
        _file_digest(p, ref, shared)
    slots = {m["id"]: m["attrs"] for m in _SLOT.finditer(idx)}
    sounds: dict[str, list[str]] = {}
    for m in _AUDIO.finditer(idx):
        sid = next((s for s in slots if m["rest"] == s or re.fullmatch(re.escape(s) + r"-\d+", m["rest"])), None)
        if sid:
            sounds.setdefault(sid, []).append(m["attrs"])
    keys = {}
    for sid, attrs in slots.items():
        h = hashlib.sha1(shared.digest())
        start = _num(attrs, "data-start")
        h.update(f"slot {_num(attrs, 'data-duration')} {_num(attrs, 'data-track-index')}\n".encode())
        comp = p / "compositions" / f"{sid}.html"
        text = comp.read_text() if comp.exists() else ""
        h.update(text.encode())
        for a, b in sorted(set(_REF.findall(text))):
            _file_digest(p, a or b, h)
        for au in sorted(sounds.get(sid, [])):
            local = re.sub(r'data-start="(-?[\d.]+)"', lambda m: f'at="{round(float(m[1]) - start, 3)}"', au)
            h.update(f"sound {local.strip()}\n".encode())
            src = re.search(r'src="([^"]+)"', au)
            if src:
                _file_digest(p, src[1], h)
        keys[sid] = h.hexdigest()
    return dict(sorted(keys.items()))


def unchanged(old: dict[str, str], new: dict[str, str]) -> list[str]:
    """Scenes whose key is the same in both: their earlier render is still right for them. Sorted."""
    return sorted(s for s in new if old.get(s) == new[s])


def run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=hf.env())
    return r.returncode, (r.stdout + r.stderr)[-1500:]


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    draft = "--draft" in sys.argv
    parent, names = Path(args[0]).resolve(), args[1:]
    log = parent / "renders.log"
    lock = open(parent / ".render.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)  # wait for any batch already rendering
    results = []
    for name in names:
        p = parent / name
        t0 = time.time()
        raw, out = ("renders/raw.mp4", "preview.mp4") if draft else ("renders/final-raw.mp4", "final.mp4")
        code, tail = run(hf.cmd("render", "-q", "draft" if draft else "delivery", "-o", raw), p)
        if code != 0:
            results.append((name, "RENDER FAILED", reason(tail)))
        else:
            fin = [sys.executable, str(HERE / "finish.py"), ".", "--in", raw, "--out", out] + ([] if draft else ["--final"])
            code, tail = run(fin, p)
            results.append((name, "ok" if code == 0 else "FINISH FAILED", tail.strip().splitlines()[-1] if tail else ""))
            if code == 0:
                (p / ".render.json").write_text(json.dumps({"output": out, "fingerprint": fingerprint(p),
                                                            "hyperframes": hf.HF_VERSION, "when": time.time(),
                                                            "scene_keys": scene_keys(p)}, indent=1))
        line = f"{time.strftime('%H:%M')} {name:24} {results[-1][1]:14} {time.time() - t0:5.0f}s  {results[-1][2]}"
        print(line, flush=True)
        with log.open("a") as f:
            f.write(line + "\n")
    bad = [r for r in results if r[1] != "ok"]
    print(f"\n{len(results) - len(bad)}/{len(results)} rendered" + (f"; failed: {', '.join(r[0] for r in bad)}" if bad else ""))


if __name__ == "__main__":
    main()
