"""Paths, settings and keys. Keys are read from the environment or `.env` at the repo root; only their presence is
ever printed."""

from __future__ import annotations

import os
from pathlib import Path

# Two layouts share this code: the studio (<root>/coach/) and the standalone export (<root>/src/coach/, made by
# scripts/export-coach.sh). Everything else is found from ROOT; each path can be overridden by an env var.
PKG_PARENT = Path(__file__).resolve().parent.parent
ROOT = PKG_PARENT.parent if PKG_PARENT.name == "src" else PKG_PARENT
DATA = Path(os.environ.get("COACH_DATA") or os.environ.get("STUDIO_DATA") or ROOT / "data")
DB_PATH = DATA / "studio.db"
AUDIO = DATA / "audio"
UI = Path(os.environ.get("COACH_UI") or ROOT / "ui")
SKILL = ROOT / ".claude" / "skills" / "studio"
RUBRICS = Path(os.environ.get("COACH_RUBRICS") or (ROOT / "rubrics" if (ROOT / "rubrics").is_dir() else SKILL / "rubrics"))
PORT = int(os.environ.get("COACH_PORT") or os.environ.get("STUDIO_PORT") or "8777")
HOST = "127.0.0.1"
CMD = "./coach" if (ROOT / "coach").is_file() else "./coach"   # the launcher the user types, for messages


def load_env() -> None:
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def sarvam_key() -> str | None:
    load_env()
    return os.environ.get("SARVAM_API_KEY") or None


def vault_default() -> Path | None:
    """The vault W6 draws notes from when the `vault_path` setting is unset: `COACH_VAULT` (env or `.env`), else none."""
    load_env()
    v = os.environ.get("COACH_VAULT")
    return Path(v).expanduser() if v else None
