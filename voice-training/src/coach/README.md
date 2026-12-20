# coach/

The Python package behind `./coach`: the CLI, the local HTTP server, the job queue, the validators and the
speech and text measurements. Standard library plus `numpy`, `praat-parselmouth` and `sarvamai` (see
`pyproject.toml`). 

| file | what it holds |
|---|---|
| `cli.py` | `./coach` commands: `ui`, `serve`, `jobs`, `pack`, `save`, `bank`, `config`, `db query`, `doctor` |
| `server.py` | `ThreadingHTTPServer`: serves `ui/`, the `/api/` routes, and the worker thread that runs server jobs |
| `service.py` | operations behind the routes: attempts, responses, drills, practice docs and takes, `run_analyse` |
| `session.py` | the daily speaking session: its steps, the 15 s rule, the weekly check, when a missed word comes back |
| `jobs.py` | the SQLite job queue shared by the server (`analyse_audio`) and Claude Code (the five agent kinds) |
| `judge.py` | `pack` (what the agent reads) and `save` (validates and stores the agent's envelope), incl. the no-rewrite rule |
| `bank.py` | test-bank form schemas (`validate`), stock and top-up, and W6 note picking from the vault |
| `battery.py` | the W1–W6 and S1–S7 test definitions, the 8 skills per tool, labels, the Rainbow Passage |
| `speech.py` | audio → ffmpeg → parselmouth acoustics → Sarvam `saaras:v3` verbatim transcript → speech metrics |
| `textmetrics.py` | deterministic writing measures: readability, editor flags, per-test metrics, style distance (stdlib only) |
| `db.py` | SQLite schema and helpers; `*_json` columns are parsed on read |
| `config.py` | paths for both layouts (here, and `src/coach/` in the standalone export from `scripts/export-coach.sh`), port, `COACH_DATA`/`STUDIO_DATA`, `COACH_PORT`/`STUDIO_PORT`, `COACH_RUBRICS`, `COACH_UI`, `COACH_VAULT`, `.env` loading, `sarvam_key()` |
| `__main__.py` | `python -m coach`, which `ui` uses to start the server in either layout |

How it connects: `./coach` runs `python -m coach` (`__main__.py`), which calls `cli.main`. `cli` starts `server`, which calls `service`; `service` uses `bank`,
`battery`, `jobs`, `judge`, `textmetrics` and (lazily) `speech`. `cli pack`/`save` call `judge`, which reads the
rubrics in `.claude/skills/studio/rubrics/` (or `rubrics/` in the export). Everything stores through `db` into `data/studio.db`.
