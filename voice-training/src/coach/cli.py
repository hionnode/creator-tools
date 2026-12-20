"""`./coach <command>` — the commands Claude Code (and you) drive the studio with.

  ui [--no-open] [--timeout S]  start the server if needed, open the page, block until an agent job waits,
                                then print one JSON line {"event":"jobs","jobs":[{id,kind}]} and exit
  today                         start the server if needed, open today's speaking drill, and exit
  serve [--port N]              run the server in the foreground
  jobs list | next [--kind K] [--limit N] | done ID | fail ID --error MSG
  pack JOB                      print what the job needs (claims it)
  save JOB --file F [--model M] validate the envelope and store it (exit 2 with reasons when rejected)
  bank status | bank fill       show stock / queue bank_fill jobs for tests running low
  config get [KEY] | config set KEY VALUE     (vault_path, vault_include a,b,c, speech_language)
  db query "<sql>"              read-only SQL
  doctor                        check keys, ffmpeg, python deps, vault, server
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
import webbrowser

from . import bank, config, db, jobs, judge


def _up(port: int = config.PORT) -> bool:
    try:
        with urllib.request.urlopen(f"http://{config.HOST}:{port}/api/status", timeout=1.5) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def _start_server() -> None:
    log = config.DATA / "server.log"
    config.DATA.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(config.PKG_PARENT), os.environ.get("PYTHONPATH")]))}
    subprocess.Popen([sys.executable, "-m", "coach", "serve"], stdout=open(log, "a"), stderr=subprocess.STDOUT,
                     start_new_session=True, cwd=config.ROOT, env=env)
    for _ in range(40):
        if _up():
            return
        time.sleep(0.25)
    sys.exit(f"server did not start; see {log}")


def cmd_ui(a) -> int:
    con = db.connect()
    fresh = not _up()
    if fresh:
        _start_server()
    url = f"http://{config.HOST}:{config.PORT}/"
    if fresh and not a.no_open:
        webbrowser.open(url)
    t0 = time.time()
    while True:
        jobs.touch_presence(con)
        pend = [j for j in jobs.pending(con, "agent") if j["status"] == "pending"]
        if pend:
            print(json.dumps({"event": "jobs", "url": url,
                              "jobs": [{"id": j["id"], "kind": j["kind"], "params": j["params"]} for j in pend]}))
            return 0
        if a.timeout and time.time() - t0 > a.timeout:
            print(json.dumps({"event": "timeout", "url": url}))
            return 0
        time.sleep(2)


def cmd_today(a) -> int:
    if not _up():
        _start_server()
    url = f"http://{config.HOST}:{config.PORT}/"
    webbrowser.open(url)
    print(url)
    return 0


def cmd_serve(a) -> int:
    from . import server
    server.serve(a.port)
    return 0


def cmd_jobs(a) -> int:
    con = db.connect()
    if a.op == "list":
        for j in db.rows(con.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 30")):
            print(json.dumps({k: j[k] for k in ("id", "kind", "owner", "status", "params", "error")}, ensure_ascii=False))
    elif a.op == "next":
        jobs.touch_presence(con)
        got = jobs.claim(con, "agent", tuple(a.kind.split(",")) if a.kind else None, a.limit)
        print(json.dumps([{"id": j["id"], "kind": j["kind"], "params": j["params"]} for j in got]))
    elif a.op == "done":
        jobs.done(con, int(a.id))
        print(json.dumps({"ok": True}))
    elif a.op == "fail":
        jobs.fail(con, int(a.id), a.error or "failed")
        _after_fail(con, int(a.id))
        print(json.dumps({"ok": True}))
    return 0


def _after_fail(con, jid: int) -> None:
    j = jobs.get(con, jid)
    if j and j["kind"] == "review_doc":
        con.execute("UPDATE reviews SET status='failed' WHERE id=?", (j["params"]["review"],))


def _job(con, jid: int) -> dict:
    j = jobs.get(con, jid)
    if not j:
        sys.exit(f"job {jid} not found")
    if j["owner"] != "agent":
        sys.exit(f"job {jid} is a server job")
    return j


def cmd_pack(a) -> int:
    con = db.connect()
    jobs.touch_presence(con)
    j = _job(con, int(a.job))
    if j["status"] == "pending":
        con.execute("UPDATE jobs SET status='claimed', claimed_at=? WHERE id=?", (db.now(), j["id"]))
    print(judge.pack(con, j))
    return 0


def cmd_save(a) -> int:
    con = db.connect()
    j = _job(con, int(a.job))
    try:
        env = json.loads(open(a.file).read())
    except (OSError, json.JSONDecodeError) as e:
        print(json.dumps({"ok": False, "errors": [f"cannot read {a.file}: {e}"]}))
        return 2
    try:
        res = judge.save(con, j, env, a.model or "unknown")
    except judge.Invalid as e:
        print(json.dumps({"ok": False, "errors": e.errors}, ensure_ascii=False, indent=1))
        return 2
    print(json.dumps({"ok": True, **res}, ensure_ascii=False))
    return 0


def cmd_bank(a) -> int:
    con = db.connect()
    if a.op == "fill":
        print(json.dumps({"queued": bank.ensure_stock(con)}))
    else:
        print(json.dumps({"unused_forms": bank.counts(con), "low_water": bank.LOW_WATER}, indent=1))
    return 0


def cmd_config(a) -> int:
    con = db.connect()
    if a.op == "set":
        db.set_setting(con, a.key, a.value.split(",") if a.key == "vault_include" else a.value)
    keys = ("vault_path", "vault_include", "speech_language")
    cur = {k: db.setting(con, k, None) for k in keys}
    cur["vault_path"] = cur["vault_path"] or str(config.vault_default() or f"(not set: {bank.VAULT_HINT.format(cmd=config.CMD)})")
    cur["vault_include"] = cur["vault_include"] or bank.DEFAULT_INCLUDE
    cur["speech_language"] = cur["speech_language"] or "en-IN"
    print(json.dumps(cur if not a.key or a.op == "set" else {a.key: cur.get(a.key)}, indent=1))
    return 0


def cmd_db(a) -> int:
    con = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    for r in con.execute(a.sql):
        print(json.dumps(dict(r), ensure_ascii=False, default=str))
    return 0


def cmd_doctor(a) -> int:
    con = db.connect()
    checks = {"ffmpeg": bool(shutil.which("ffmpeg")), "SARVAM_API_KEY": bool(config.sarvam_key())}
    for mod in ("numpy", "parselmouth", "sarvamai"):
        try:
            __import__(mod)
            checks[mod] = True
        except ImportError:
            checks[mod] = False
    vp = bank.vault_path(con)
    checks["vault"] = (f"{vp} ({len(bank.vault_notes(con))} usable notes)" if vp
                       else f"not set; {bank.VAULT_HINT.format(cmd=config.CMD)}")
    checks["server"] = _up()
    checks["bank"] = bank.counts(con)
    optional = {"SARVAM_API_KEY": "transcripts", "vault": "writing test 6", "server": "starts by itself"}
    ok = all(v for k, v in checks.items() if isinstance(v, bool) and k not in optional)
    print(json.dumps({"ready_to_practise": ok, **checks, "optional": optional}, indent=1))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog=config.CMD.lstrip("./"), description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ui")
    s.add_argument("--no-open", action="store_true")
    s.add_argument("--timeout", type=float, default=0)
    s.set_defaults(fn=cmd_ui)
    s = sub.add_parser("today")
    s.set_defaults(fn=cmd_today)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=config.PORT)
    s.set_defaults(fn=cmd_serve)
    s = sub.add_parser("jobs")
    s.add_argument("op", choices=["list", "next", "done", "fail"])
    s.add_argument("id", nargs="?")
    s.add_argument("--kind")
    s.add_argument("--limit", type=int, default=1)
    s.add_argument("--error")
    s.set_defaults(fn=cmd_jobs)
    s = sub.add_parser("pack")
    s.add_argument("job")
    s.set_defaults(fn=cmd_pack)
    s = sub.add_parser("save")
    s.add_argument("job")
    s.add_argument("--file", required=True)
    s.add_argument("--model")
    s.set_defaults(fn=cmd_save)
    s = sub.add_parser("bank")
    s.add_argument("op", choices=["status", "fill"], nargs="?", default="status")
    s.set_defaults(fn=cmd_bank)
    s = sub.add_parser("config")
    s.add_argument("op", choices=["get", "set"], nargs="?", default="get")
    s.add_argument("key", nargs="?")
    s.add_argument("value", nargs="?")
    s.set_defaults(fn=cmd_config)
    s = sub.add_parser("db")
    s.add_argument("op", choices=["query"])
    s.add_argument("sql")
    s.set_defaults(fn=cmd_db)
    s = sub.add_parser("doctor")
    s.set_defaults(fn=cmd_doctor)
    a = ap.parse_args(argv)
    return a.fn(a)
