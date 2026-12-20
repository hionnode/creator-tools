"""Workspace layout, the state ledger, ffprobe and process helpers.

A workspace is one run on one video:

    workspaces/shorts-<video-id>/
      state.json          phase + stage results (the ledger)
      source/             video.mp4, proxy.mp4, info.json, comments.json, subs.*.json3
      transcript/         words.json (common word schema), packed.md
      analysis/           signals.json, waveform.json, shots.json
      candidates/         candidates.json, review_v<N>.json, review_draft.json
      plan/               framing_plan.json
      output/             <nn>_<slug>_<aspect>.mp4 + .jpg + .txt, index.md
      logs/

Phases, in order:
    new → ingesting → ingested → planned → approved → rendering → done
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_DIR = REPO_ROOT / "ui"
SCRIPTS_DIR = REPO_ROOT / "scripts"
DEFAULT_ROOT = REPO_ROOT / "workspaces"

SUBDIRS = ("source", "transcript", "analysis", "candidates", "plan", "output", "logs")
PHASES = ("new", "ingesting", "ingested", "planned", "approved", "rendering", "done")

MIN_FREE_GB = 3.0


# -------- process ------------------------------------------------------------


def run(cmd: list[str], check: bool = True, timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(c) for c in cmd], check=check, capture_output=True, text=True, timeout=timeout
    )


def which(name: str) -> str | None:
    return shutil.which(name)


# Homebrew's plain ffmpeg has no libass (captions) or zimg (HDR). The full build has both, but Homebrew keeps it off the PATH.
FULL_FFMPEG = (Path("/opt/homebrew/opt/ffmpeg-full/bin"), Path("/usr/local/opt/ffmpeg-full/bin"))
FILTERS = {"ass": "captions", "zscale": "HDR clips, which many phones record"}


def missing_filters(exe: str = "ffmpeg") -> list[str]:
    try:
        out = run([exe, "-hide_banner", "-filters"], check=False).stdout
    except OSError:
        return list(FILTERS)
    return [f for f in FILTERS if f" {f} " not in out]


def use_full_ffmpeg() -> list[str]:
    """Put a complete ffmpeg first on this program's PATH if the usual one lacks something. Returns what is still missing."""
    missing = missing_filters()
    for d in FULL_FFMPEG if missing else ():
        if (d / "ffprobe").exists() and not missing_filters(str(d / "ffmpeg")):
            os.environ["PATH"] = f"{d}{os.pathsep}{os.environ.get('PATH', '')}"
            return []
    return missing


def ffmpeg_help(missing: list[str]) -> str:
    return ("Your ffmpeg can't do " + " or ".join(FILTERS[f] for f in missing) + ". On a Mac, run: brew install ffmpeg-full\n"
            "It is found by itself after that. On other systems, install an ffmpeg built with libass and zimg.")


def require_binary(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise SystemExit(f"{name} not found on PATH — install it and retry (brew install {name})")
    return path


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# -------- naming -------------------------------------------------------------


def slugify(text: str, max_len: int = 40) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    text = re.sub(r"[\s_-]+", "-", text).strip("-")
    return text[:max_len].strip("-") or "clip"


def video_id_from_url(url: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else None


# -------- workspace ----------------------------------------------------------


class Workspace:
    def __init__(self, path: Path):
        self.path = Path(path).resolve()

    # paths
    @property
    def source(self) -> Path: return self.path / "source"
    @property
    def transcript(self) -> Path: return self.path / "transcript"
    @property
    def analysis(self) -> Path: return self.path / "analysis"
    @property
    def candidates_dir(self) -> Path: return self.path / "candidates"
    @property
    def plan(self) -> Path: return self.path / "plan"
    @property
    def output(self) -> Path: return self.path / "output"
    @property
    def logs(self) -> Path: return self.path / "logs"

    @property
    def video(self) -> Path: return self.source / "video.mp4"
    @property
    def proxy(self) -> Path: return self.source / "proxy.mp4"
    @property
    def info(self) -> Path: return self.source / "info.json"
    @property
    def words(self) -> Path: return self.transcript / "words.json"
    @property
    def packed(self) -> Path: return self.transcript / "packed.md"
    @property
    def candidates(self) -> Path: return self.candidates_dir / "candidates.json"
    @property
    def framing_plan(self) -> Path: return self.plan / "framing_plan.json"
    @property
    def approved(self) -> Path: return self.path / "approved.json"

    @property
    def name(self) -> str: return self.path.name

    def create(self) -> "Workspace":
        for d in SUBDIRS:
            (self.path / d).mkdir(parents=True, exist_ok=True)
        if not (self.path / "state.json").exists():
            self.save_state({"phase": "new", "created_at": now_iso(), "stages": {}})
        return self

    def exists(self) -> bool:
        return (self.path / "state.json").exists()

    # ledger
    def state(self) -> dict[str, Any]:
        p = self.path / "state.json"
        if not p.exists():
            return {"phase": "new", "stages": {}}
        return json.loads(p.read_text())

    def save_state(self, state: dict[str, Any]) -> None:
        p = self.path / "state.json"
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False))
        tmp.replace(p)

    @property
    def phase(self) -> str:
        return self.state().get("phase", "new")

    def set_phase(self, phase: str) -> None:
        assert phase in PHASES, phase
        s = self.state()
        s["phase"] = phase
        s["updated_at"] = now_iso()
        self.save_state(s)

    def mark_stage(self, stage: str, **fields: Any) -> None:
        s = self.state()
        s.setdefault("stages", {})[stage] = {"at": now_iso(), **fields}
        self.save_state(s)

    def stage(self, stage: str) -> dict[str, Any]:
        return self.state().get("stages", {}).get(stage, {})

    def set_inputs(self, **fields: Any) -> None:
        s = self.state()
        s.setdefault("inputs", {}).update({k: v for k, v in fields.items() if v is not None})
        self.save_state(s)

    @property
    def inputs(self) -> dict[str, Any]:
        return self.state().get("inputs", {})

    # json helpers
    def read_json(self, p: Path, default: Any = None) -> Any:
        if not p.exists():
            return default
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            return default

    def write_json(self, p: Path, data: Any) -> None:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
        tmp.replace(p)

    def log(self, name: str, line: str) -> None:
        self.logs.mkdir(parents=True, exist_ok=True)
        with (self.logs / name).open("a") as fh:
            fh.write(f"{now_iso()} {line}\n")

    def next_review_version(self) -> int:
        existing = sorted(self.candidates_dir.glob("review_v*.json"))
        return len(existing) + 1

    def latest_review(self) -> dict | None:
        existing = sorted(self.candidates_dir.glob("review_v*.json"),
                          key=lambda p: int(re.search(r"v(\d+)", p.name).group(1)))
        return self.read_json(existing[-1]) if existing else None


def latest_workspace(root: Path = DEFAULT_ROOT) -> Workspace | None:
    if not root.exists():
        return None
    cands = [p for p in root.glob("shorts-*") if (p / "state.json").exists()]
    if not cands:
        return None
    return Workspace(max(cands, key=lambda p: (p / "state.json").stat().st_mtime))


def resolve_workspace(arg: str | None, root: Path = DEFAULT_ROOT) -> Workspace | None:
    if arg:
        p = Path(arg)
        if not p.is_absolute() and not p.exists():
            p = root / arg
        ws = Workspace(p)
        return ws if ws.exists() else None
    return latest_workspace(root)


# -------- ffprobe ------------------------------------------------------------


def probe_video(path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_entries",
        "stream=index,codec_type,codec_name,width,height,r_frame_rate,color_transfer"
        ":format=duration,size",
        str(path),
    ]
    data = json.loads(run(cmd).stdout or "{}")
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    fps_raw = video.get("r_frame_rate", "0/1")
    try:
        num, den = (float(x) for x in fps_raw.split("/"))
        fps = num / den if den else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "codec": video.get("codec_name"),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": round(fps, 3),
        "color_transfer": video.get("color_transfer"),
        "duration": float(data.get("format", {}).get("duration") or 0.0),
        "size_bytes": int(data.get("format", {}).get("size") or 0),
        "has_audio": bool(audio),
    }


def is_hdr(probe: dict[str, Any]) -> bool:
    return probe.get("color_transfer") in ("smpte2084", "arib-std-b67")


# -------- disk + env ---------------------------------------------------------


def free_gb(path: Path | None = None) -> float:
    return shutil.disk_usage(path or REPO_ROOT).free / (1024**3)


def load_dotenv_keys(names: tuple[str, ...]) -> dict[str, str]:
    """Which of `names` are set — environment first, then .env files. Values never leave here."""
    found: dict[str, str] = {}
    for n in names:
        v = os.environ.get(n, "").strip()
        if v:
            found[n] = "env"
    for env_file in (REPO_ROOT / ".env", Path.home() / ".config" / "reel-cutter" / ".env"):
        if not env_file.exists():
            continue
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k in names and v and k not in found:
                os.environ[k] = v
                found[k] = str(env_file)
    return found


def human_duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{seconds:.1f}s"
    m, s = divmod(int(seconds), 60)
    if m < 60:
        return f"{m}m{s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m"


def timecode(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def eprint(*a: Any) -> None:
    print(*a, file=sys.stderr, flush=True)
