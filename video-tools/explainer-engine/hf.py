"""The one place the engine names the HyperFrames CLI: a pinned version and the switches that keep it quiet.

Every step calls `hf.cmd("render", …)` and runs it with `env=hf.env()` (xv also sets the switches in its own
environment, so anything it starts inherits them). Moving to a new CLI release is one edit here, followed by
`xv kit-demo --check` and a golden check on one video. `.render.json` records the version of each render.
"""
import os

HF_VERSION = "0.8.102"
HF_CLI = f"hyperframes@{HF_VERSION}"
# telemetry, the update check, auto-installs and the skills sync all stay off
QUIET = {"HYPERFRAMES_NO_TELEMETRY": "1", "DO_NOT_TRACK": "1", "HYPERFRAMES_NO_UPDATE_CHECK": "1",
         "HYPERFRAMES_NO_AUTO_INSTALL": "1", "HYPERFRAMES_SKIP_SKILLS": "1"}


def cmd(*args: str) -> list[str]:
    """`npx --yes hyperframes@<pinned> <args…>`."""
    return ["npx", "--yes", HF_CLI, *map(str, args)]


def env(base: dict | None = None) -> dict:
    """The environment for a CLI call: `base` (default os.environ) with the quiet switches set."""
    return {**(os.environ if base is None else base), **QUIET}


def apply_to_process() -> None:
    """Set the quiet switches in this process, so every subprocess inherits them."""
    for k, v in QUIET.items():
        os.environ[k] = v
