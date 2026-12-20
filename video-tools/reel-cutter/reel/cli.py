"""CLI — `python3 reel.py <command>`.

Server + hand-off
    serve   [--port]                     run the local server in the foreground (stays up)
    ui      [--port] [--no-open]         start the server if needed, open the page, then `jobs wait`
    jobs    wait|list|next|done|fail     the queue the agent and the server share
    gate    open|wait|list|show          approval gates: you approve each step of a run on the page

Channel data
    channel add <url> | refresh | facts  list a channel (all tabs) into the DB, stats snapshot, rel-perf
    videos  list|show|search             what is in the DB
    fetch   --video ID [--tier 1|2|3]    1 = metadata+captions+comments, 2 = audio+Whisper, 3 = full reel ingest
    db      migrate|path|schema|query|export|sync

Analysis
    analyse queue|pack|save|show         analysts: pack the inputs, validate + store the results

Reel cutter (per video)
    probe   --url URL                    metadata only
    ingest  --url URL [...]              full ingest without the UI
    plan    --workspace WS|VIDEO         snap + validate candidates.json, build framing plan
    textshots --workspace WS|VIDEO       mark document / title-card shots for framing (tesseract; plan runs it too)
    render  --workspace WS|VIDEO         render approved clips without the UI
    status  [--workspace WS|VIDEO]       where a run is
    doctor                               preflight

Agents
    tools   [--all]                      the tool manifest (JSON) — what any agent may call and how
    mcp     [--allow-writes]             the same manifest as an MCP server on stdio
    procedures [NAME]                    the step-by-step skills, as text any agent can read
    setup-agent claude|codex|hermes      skills links + MCP config for that agent

Human output goes to stderr; JSON to stdout. `ui` and `jobs wait` print exactly
one JSON line on exit — that line is the hand-off to the agent.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from .workspace import (
    DEFAULT_ROOT, REPO_ROOT, Workspace, eprint, ffmpeg_help, free_gb, human_duration, load_dotenv_keys,
    missing_filters, resolve_workspace, use_full_ffmpeg, video_id_from_url,
)

KEYS = ("ELEVENLABS_API_KEY", "YOUTUBE_API_KEY")


def _progress(step: str, msg: str) -> None:
    eprint(f"[{step}] {msg}")


def _out(data) -> None:
    print(json.dumps(data, ensure_ascii=False), flush=True)


def _con(readonly: bool = False) -> sqlite3.Connection:
    from . import db
    con = db.connect(readonly=readonly)
    if readonly:
        if not db.schema_ok(con):
            raise RuntimeError("database schema is behind — run `reel.py db migrate`")
    else:
        db.migrate(con)
    return con


def _ws(arg: str | None) -> Workspace | None:
    """A workspace from a path, a video id, or the most recently touched one."""
    from . import channel as CH
    from . import sync as SY
    if arg and len(arg) == 11 and not Path(arg).exists() and not (DEFAULT_ROOT / arg).exists():
        con = _con()
        try:
            ws = CH.reel_workspace(con, arg)
        except RuntimeError:
            ws = None
        if ws and ws.exists():
            return ws
        return resolve_workspace(f"shorts-{arg}")
    if arg:
        return resolve_workspace(arg)
    all_ws = [w for w in SY.all_workspaces() if w.exists()]
    if not all_ws:
        return None
    return max(all_ws, key=lambda w: (w.path / "state.json").stat().st_mtime)


# -------- doctor -------------------------------------------------------------


def _ytdlp_stale(version: str) -> bool:
    """yt-dlp versions are dates; YouTube breaks old ones within weeks."""
    from datetime import date
    m = __import__("re").match(r"(\d{4})\.(\d{2})\.(\d{2})", version)
    if not m:
        return False
    y, mo, d = (int(x) for x in m.groups())
    return (date.today() - date(y, mo, d)).days > 45


def cmd_doctor(args: argparse.Namespace) -> int:
    rows: list[tuple[str, str, str]] = []
    for name, why in (("ffmpeg", "cutting and encoding"), ("ffprobe", "media inspection"),
                      ("yt-dlp", "downloading")):
        path = shutil.which(name)
        if not path:
            rows.append(("FAIL", name, f"not on PATH — needed for {why}. brew install {name}"))
            continue
        flag = "--version" if name == "yt-dlp" else "-version"
        out = subprocess.run([name, flag], capture_output=True, text=True).stdout
        ver = (out.splitlines() or ["?"])[0][:70]
        if name == "yt-dlp" and _ytdlp_stale(ver):
            rows.append(("warn", name, f"{ver} is over 6 weeks old — YouTube 403s are the usual symptom. "
                                       f"Update: uv tool upgrade yt-dlp  (or pip install -U yt-dlp)"))
            continue
        rows.append(("ok", name, ver))
    if shutil.which("ffmpeg"):
        filters = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        if " ass " in filters and " subtitles " in filters:
            with tempfile.TemporaryDirectory() as tmp:
                ass = Path(tmp) / "t.ass"
                ass.write_text("[Script Info]\nScriptType: v4.00+\nPlayResX: 100\nPlayResY: 100\n\n[V4+ Styles]\n"
                               "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                               "Style: D,Helvetica,20,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,2,10,10,10,1\n\n"
                               "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                               "Dialogue: 0,0:00:00.00,0:00:01.00,D,,0,0,0,,TEST\n")
                proc = subprocess.run(["ffmpeg", "-v", "verbose", "-f", "lavfi", "-i", "color=c=black:size=100x100:rate=5:duration=0.4",
                                       "-vf", f"ass='{ass}'", "-frames:v", "1", "-f", "null", "-"], capture_output=True, text=True)
            if proc.returncode != 0:
                rows.append(("FAIL", "libass", "test render failed"))
            elif "fontselect: failed to find" in proc.stderr.lower():
                rows.append(("warn", "libass", "Helvetica not found; another font will be substituted"))
            else:
                rows.append(("ok", "libass", "ass filter present, Helvetica resolves"))
        else:
            rows.append(("FAIL", "libass", ffmpeg_help(missing_filters() or ["ass"])))
    uv = shutil.which("uv")
    rows.append(("ok" if uv else "warn", "uv", "face tracking + local Whisper available" if uv else
                 "not found — centred crops only, no local Whisper (curl -LsSf https://astral.sh/uv/install.sh | sh)"))
    from .textshots import languages as ocr_langs
    langs = ocr_langs()
    rows.append(("ok" if langs else "info", "tesseract",
                 f"text shots read ({'+'.join(langs)}{'' if 'hin' in langs else '; Devanagari needs brew install tesseract-lang'})"
                 if langs else "not found — document shots are framed like the rest (brew install tesseract)"))
    from .hyperframes import available as hf_available
    hf_ok, hf_why = hf_available()
    rows.append(("ok" if hf_ok else "info", "hyperframes", hf_why if hf_ok else
                 f"{hf_why} — spring titles fall back to the fade; SFX still mix"))
    v = sys.version_info
    rows.append(("ok", "python", f"{v.major}.{v.minor} (stdlib only; uv brings 3.12 for mediapipe)"))
    try:
        from . import db
        db._check_sqlite()
        rows.append(("ok", "sqlite", f"{sqlite3.sqlite_version} with FTS5 · db at {db.DB_PATH}"))
    except RuntimeError as exc:
        rows.append(("FAIL", "sqlite", str(exc)))
    found = load_dotenv_keys(KEYS)
    hints = {"ELEVENLABS_API_KEY": "only needed for --provider elevenlabs (paid)",
             "YOUTUBE_API_KEY": "stats refresh and comments go through yt-dlp (slower)"}
    for k in KEYS:
        rows.append(("ok" if k in found else "info", k, f"present ({found[k]})" if k in found else f"not set — {hints[k]}"))
    free = free_gb()
    rows.append(("FAIL" if free < 3 else "warn" if free < 10 else "ok", "disk", f"{free:.1f} GiB free"))
    width = max(len(n) for _, n, _ in rows)
    eprint()
    for status, name, detail in rows:
        eprint(f"  [{status:4}] {name.ljust(width)}  {detail}")
    eprint()
    bad = any(s == "FAIL" for s, _, _ in rows)
    eprint("Some checks failed." if bad else "Ready.")
    return 1 if bad else 0


# -------- reel cutter (per video) -------------------------------------------


def cmd_probe(args: argparse.Namespace) -> int:
    from .ingest import caption_lang, probe, slim_info
    info, client = probe(args.url)
    info = slim_info(info)
    lang, kind = caption_lang(info, args.language)
    out = {"id": info.get("id"), "title": info.get("title"), "channel": info.get("channel"), "channel_id": info.get("channel_id"),
           "duration": info.get("duration"), "duration_h": human_duration(float(info.get("duration") or 0)),
           "chapters": len(info.get("chapters") or []), "heatmap": bool(info.get("heatmap")),
           "captions": f"{kind}:{lang}" if lang else None, "player_client": client}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    from . import channel as CH
    from . import sync as SY
    from .ingest import ingest
    load_dotenv_keys(KEYS)
    if args.root:
        ws = ingest(args.url, Path(args.root), count=args.count, context=args.context or "", language=args.language,
                    aspect=args.aspect, provider=args.provider, max_height=args.max_height, progress=_progress)
    else:
        con = _con()
        vid = CH.ensure_video(con, args.url, _progress)
        ws = CH.seed_reel_workspace(con, vid)
        ws = ingest(args.url, ws.path.parent, count=args.count, context=args.context or "", language=args.language,
                    aspect=args.aspect, provider=args.provider, max_height=args.max_height, progress=_progress, workspace=ws)
        SY.sync_workspace(con, ws)
    _out({"event": "ingested", "workspace": str(ws.path), "packed": str(ws.packed), "inputs": ws.inputs})
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    from . import sync as SY
    from .candidates import prepare
    ws = _ws(args.workspace)
    if not ws:
        eprint("no workspace found")
        return 1
    load_dotenv_keys(KEYS)
    data = prepare(ws, progress=_progress, framing_mode="centre" if args.centre else "auto")
    try:
        SY.sync_workspace(_con(), ws)
    except Exception as exc:
        eprint(f"(db sync skipped: {exc})")
    _out({"event": "planned", "workspace": str(ws.path),
          "candidates": [{"id": c["id"], "in": c["in"], "out": c["out"], "duration": c["duration"], "title": c.get("title")} for c in data["candidates"]],
          "dropped": [{"id": d.get("id"), "reason": d.get("drop_reason")} for d in data.get("dropped", [])]})
    return 0


def cmd_textshots(args: argparse.Namespace) -> int:
    from .textshots import detect
    ws = _ws(args.workspace)
    if not ws:
        eprint("no workspace found")
        return 1
    if not ws.framing_plan.exists():
        eprint("no framing plan yet — run `reel.py plan` first")
        return 1
    ids = [x.strip() for x in args.ids.split(",")] if args.ids else None
    _out({"event": "textshots", "workspace": str(ws.path), **detect(ws, ids, force=args.force, progress=_progress)})
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    from . import sync as SY
    from .render import render_all
    ws = _ws(args.workspace)
    if not ws:
        eprint("no workspace found")
        return 1
    load_dotenv_keys(KEYS)
    results = render_all(ws, _progress, quality="preview" if args.preview else "final", captions=not args.no_captions,
                         only=args.ids.split(",") if args.ids else None)
    try:
        SY.sync_workspace(_con(), ws)
    except Exception as exc:
        eprint(f"(db sync skipped: {exc})")
    _out({"event": "done", "workspace": str(ws.path), "results": results})
    return 0 if all("file" in r for r in results) else 1


def cmd_selfcheck(args: argparse.Namespace) -> int:
    from . import selfcheck as SC
    ws = _ws(args.workspace)
    if not ws:
        eprint("no workspace found")
        return 1
    if args.sc == "pack":
        print(SC.pack(ws, args.ids.split(",") if args.ids else None, progress=_progress))
        return 0
    if args.sc == "show":
        _out(SC.load(ws))
        return 0
    try:
        env = json.loads(Path(args.file).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        eprint(f"cannot read {args.file}: {exc}")
        return 1
    try:
        _out(SC.save(ws, env, apply=args.apply))
    except ValueError as exc:
        eprint(f"refused:\n{exc}")
        return 2
    return 0


def cmd_brand(args: argparse.Namespace) -> int:
    from . import brand as BR
    from . import channel as CH
    from . import db
    from .workspace import now_iso
    con = _con()
    ch = db.q(con, "SELECT * FROM channels WHERE id=?", (args.channel,), one=True) if args.channel else CH.active_channel(con)
    if not ch:
        eprint("no channel — add one first (reel.py channel add <url>)")
        return 1
    cdir = CH.channel_dir(ch["id"])
    if args.br == "pack":
        try:
            print(BR.pack(cdir, args.src))
        except (ValueError, RuntimeError) as exc:
            eprint(str(exc))
            return 1
        return 0
    if args.br == "show":
        _out({"channel": ch["id"], "brand": BR.load(cdir), "style_guide": str(BR.brand_dir(cdir) / "style_guide.md")})
        return 0
    try:
        kit = json.loads(Path(args.file).read_text())
        guide = Path(args.guide).read_text() if args.guide else None
    except (OSError, json.JSONDecodeError) as exc:
        eprint(f"cannot read the kit: {exc}")
        return 1
    try:
        saved = BR.save(cdir, kit, guide)
    except ValueError as exc:
        eprint(f"refused:\n{exc}")
        return 2
    settings = json.loads(ch.get("settings_json") or "{}")
    settings["brand"] = saved
    with db.tx(con):
        con.execute("UPDATE channels SET settings_json=?, updated_at=? WHERE id=?",
                    (json.dumps(settings, ensure_ascii=False), now_iso(), ch["id"]))
    _out({"event": "brand_saved", "channel": ch["id"], "brand": saved})
    return 0


def cmd_shoot(args: argparse.Namespace) -> int:
    from . import shoot as SH
    if args.sh == "add":
        cdir = None
        try:
            from . import channel as CH
            ch = CH.active_channel(_con())
            cdir = CH.channel_dir(ch["id"]) if ch and not args.no_channel else None
        except Exception:
            cdir = None
        try:
            d, data = SH.add(Path(args.folder), name=args.name, channel_dir=cdir, say=lambda m: _progress("shoot", m))
        except ValueError as exc:
            eprint(str(exc))
            return 1
        _out({"event": "shoot_added", "shoot": data["id"], "dir": str(d), "kind": data["kind"], "fps": data["fps"],
              "sources": [{k: s[k] for k in ("name", "device", "role", "start", "sync", "notes")} for s in data["sources"]]})
        return 0
    if args.sh == "testkit":
        from . import testkit as TK
        _out(TK.build(Path(args.out), say=lambda m: _progress("testkit", m)))
        return 0
    if args.sh == "list":
        _out([{"shoot": p.name, "dir": str(p), **{k: SH.load(p).get(k) for k in ("name", "kind", "created_at")},
               "sources": len(SH.load(p).get("sources", []))} for p in SH.all_shoots()])
        return 0
    d = SH.find(args.id)
    if not d:
        eprint(f"no shoot {args.id!r} (reel.py shoot list)")
        return 1
    if args.sh == "show":
        _out(SH.load(d))
        return 0
    if args.sh in ("prep", "pack", "chapters", "tags", "angles"):
        from . import prep as P
        data = SH.load(d)
        say = lambda m: _progress("prep", m)
        if args.sh == "pack":
            print(P.pack(data), end="")
            return 0
        if args.sh == "prep":
            every = not (args.speech or args.pictures or args.angles or args.mezzanines)
            done = {}
            try:
                if every and not P.speech_source(data):
                    done["speech"] = {"skipped": "no mic and no main camera — nothing to transcribe"}
                elif every or args.speech:
                    sp = P.speech_prep(d, data, language=args.language, model=args.model, say=say)
                    done["speech"] = {"words": len(sp["words"]), "removed": [{k: r[k] for k in ("kind", "a", "b", "text")} for r in sp["removed"]],
                                      "kept_s": round(sum(b - a for a, b in sp["kept"]), 2), "chapter_candidates": sp["chapter_candidates"]}
                if every or args.pictures:
                    done["pictures"] = {k: len(v["shots"]) for k, v in P.picture_prep(d, data, say=say).items()}
                if every or args.angles:
                    an = P.angles_prep(d, data, say=say)
                    done["angles"] = {"turns": len(an["turns"]), "map": an["map"], "guessed": an.get("guessed"), "why": an.get("why")}
                if every or args.mezzanines:
                    done["mezzanines"] = P.mezzanines(d, data, say=say)
            except (ValueError, RuntimeError) as exc:
                SH.save(d, data)
                eprint(str(exc))
                return 1
            SH.save(d, data)
            _out({"event": "shoot_prepped", "shoot": data["id"], **done})
            return 0
        if args.sh == "angles":
            try:
                mapping = dict(x.split("=", 1) for x in args.map.split(",")) if args.map else None
            except ValueError:
                eprint("--map is mic=source,mic=source (ids from `shoot show`)")
                return 1
            ids = {s["id"] for s in data["sources"]}
            bad = [v for v in (mapping or {}).values() if v not in ids]
            if bad:
                eprint(f"unknown source(s): {bad}")
                return 1
            an = P.angles_prep(d, data, mapping, say=say)
            SH.save(d, data)
            _out({"event": "shoot_angles", "shoot": data["id"], "turns": len(an["turns"]), "map": an["map"], "why": an.get("why")})
            return 0
        try:
            payload = json.loads(Path(args.file).read_text())
        except (OSError, json.JSONDecodeError) as exc:
            eprint(f"cannot read {args.file}: {exc}")
            return 1
        errs = P.save_chapters(data, payload) if args.sh == "chapters" else P.save_tags(data, payload)
        if errs:
            eprint("rejected:\n  " + "\n  ".join(errs))
            return 1
        SH.save(d, data)
        _out({"event": f"shoot_{args.sh}", "shoot": data["id"], "saved": len(payload)})
        return 0
    try:
        res = SH.export(d, verify=not args.no_verify, mezzanine=args.mezzanine, say=lambda m: _progress("export", m))
    except ValueError as exc:
        eprint(str(exc))
        return 1
    _out(res)
    return 0 if all((t.get("verify") or {}).get("ok") in (True, None) for t in res["timelines"]) else 2


def cmd_export(args: argparse.Namespace) -> int:
    from . import reel_export as X
    ws = _ws(args.workspace)
    if not ws:
        eprint("no workspace found")
        return 1
    try:
        res = X.export_clip(ws, args.clip, progress=_progress, verify=not args.no_verify)
    except (ValueError, RuntimeError) as exc:
        eprint(str(exc))
        return 1
    _out(res)
    return 0 if (res.get("verify") or {}).get("ok") in (True, None) else 2


def cmd_status(args: argparse.Namespace) -> int:
    ws = _ws(args.workspace)
    if not ws:
        eprint("no workspace found")
        return 1
    st = ws.state()
    cands = ws.read_json(ws.candidates, {}).get("candidates", [])
    out = {"workspace": str(ws.path), "phase": st.get("phase"), "inputs": st.get("inputs", {}),
           "stages": {k: {kk: vv for kk, vv in v.items() if kk != "probe"} for k, v in st.get("stages", {}).items()},
           "candidates": [{"id": c["id"], "status": c.get("status"), "in": c["in"], "out": c["out"], "title": c.get("title")} for c in cands],
           "approved": ws.read_json(ws.approved), "results": ws.read_json(ws.output / "results.json")}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


# -------- server + hand-off --------------------------------------------------


def cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve
    return serve(port=args.port, open_browser=args.open)


def cmd_ui(args: argparse.Namespace) -> int:
    from . import jobs as J
    from .server import ensure_running, stop_server
    load_dotenv_keys(KEYS)
    if args.restart:
        stop_server()
    if not ensure_running(args.port):
        _out({"event": "error", "error": f"could not start the server on port {args.port} — see data/logs/serve.log"})
        return 2
    url = f"http://127.0.0.1:{args.port}/"
    if args.workspace:
        ws = _ws(args.workspace)
        vid = None
        if ws:
            vid = (ws.read_json(ws.info, {}) or {}).get("id") or (ws.name[7:] if ws.name.startswith("shorts-") else None)
        if vid:
            url += f"#/reel/{vid}"
    elif args.video:
        url += f"#/reel/{args.video}"
    eprint(f"reel-cutter UI: {url}")
    if not args.no_open:
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass
    event = J.wait_for_agent(timeout_minutes=args.timeout_minutes, holder=args.agent)
    _out(event)
    return _wait_rc(event)


def _wait_rc(event: dict) -> int:
    """0 = work to do · 2 = timeout/error."""
    return 2 if event.get("event") in ("error", "timeout") else 0


def cmd_jobs(args: argparse.Namespace) -> int:
    from . import jobs as J
    if args.sub == "wait":
        event = J.wait_for_agent(timeout_minutes=args.timeout_minutes, holder=args.agent)
        _out(event)
        return _wait_rc(event)
    con = _con()
    if args.sub == "list":
        rows = J.list_jobs(con, status=args.status, owner=args.owner, limit=args.limit)
        _out([{k: r[k] for k in ("id", "kind", "owner", "status", "target_id", "video_title", "params", "progress", "error", "created_at")} for r in rows])
        return 0
    if args.sub == "next":
        out = []
        for _ in range(args.limit):
            job = J.claim(con, J.AGENT, args.agent, tuple(args.kind.split(",")) if args.kind else None)
            if not job:
                break
            out.append(_job_brief(con, job))
        _out(out)
        return 0
    if args.sub == "done":
        result = json.loads(Path(args.result_file).read_text()) if args.result_file else None
        J.finish(con, args.id, result)
        _out({"ok": True, "job": args.id})
        return 0
    if args.sub == "fail":
        J.fail(con, args.id, args.error or "failed")
        _out({"ok": True, "job": args.id})
        return 0
    if args.sub == "cancel":
        _out({"ok": J.cancel(con, args.id)})
        return 0
    return 1


def _gate_step(value: str) -> str:
    """argparse type for --step: runs before `choices`, so a typo gets a did-you-mean instead of the bare list."""
    from . import gates as G
    try:
        return G.check_step(value)
    except G.GateError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def cmd_gate(args: argparse.Namespace) -> int:
    from . import gates as G
    if args.sub == "wait":
        try:
            g = G.wait(args.id, args.timeout)
        except LookupError as exc:
            eprint(f"{exc} — `reel.py gate list` shows the gates")
            return 1
        _out(G.wait_line(g))
        return G.EXIT[g["status"]]
    con = _con()
    if args.sub == "open":
        try:
            summary = Path(args.summary_file).read_text() if args.summary_file else (args.summary or "")
            g = G.open_gate(con, args.run, args.step, args.title, summary, G.resolve_artifacts(args.artifact or []), args.run_dir or "")
        except OSError as exc:
            eprint(f"cannot read --summary-file: {exc}")
            return 1
        except G.GateError as exc:
            eprint(f"refused: {exc}")
            return 2
        _out({"schema_version": G.SCHEMA_VERSION, "gate": g["id"], "url": G.page_url(g["run"])})
        return 0
    if args.sub == "list":
        rows = G.list_gates(con, args.run)
        if args.json:
            _out({"schema_version": G.SCHEMA_VERSION, "gates": rows})
        else:
            from . import db
            print(db.format_rows([{k: r[k] for k in ("id", "run", "step", "status", "title", "created_at", "decided_at")} for r in rows], "table"))
        return 0
    g = G.get(con, args.id)
    if not g:
        eprint(f"no gate {args.id} — `reel.py gate list` shows the gates")
        return 1
    _out({"schema_version": G.SCHEMA_VERSION, **g})
    return 0


def cmd_tools(args: argparse.Namespace) -> int:
    from . import tools as T
    _out(T.manifest(include_all=args.all))
    return 0


def cmd_procedures(args: argparse.Namespace) -> int:
    from . import tools as T
    out = T.procedures(args.name)
    if isinstance(out, str):
        print(out)
    else:
        _out(out)
    return 0


def cmd_setup_agent(args: argparse.Namespace) -> int:
    from . import tools as T
    report = T.setup_agent(args.harness, write=args.write, mcp=not args.no_mcp)
    if not args.write:
        report["next"].insert(0, "re-run with --write to apply")
    _out(report)
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from . import tools as T
    return T.serve_mcp(allow_writes=args.allow_writes)


def _job_brief(con, job: dict) -> dict:
    from . import channel as CH
    out = {"id": job["id"], "kind": job["kind"], "video": job["target_id"] or None, "params": job["params"]}
    if job["target_type"] == "video" and job["target_id"]:
        v = con.execute("SELECT title FROM videos WHERE id=?", (job["target_id"],)).fetchone()
        out["title"] = v[0] if v else None
        try:
            vdir = CH.video_dir(con, job["target_id"])
            out["dir"] = str(vdir)
            out["packed"] = str(vdir / "packed.md") if (vdir / "packed.md").exists() else None
        except RuntimeError:
            pass
    return out


# -------- db -----------------------------------------------------------------


def cmd_db(args: argparse.Namespace) -> int:
    from . import db
    if args.sub == "migrate":
        con = db.connect()
        applied = db.migrate(con)
        _out({"db": str(db.DB_PATH), "applied": applied, "version": con.execute("PRAGMA user_version").fetchone()[0]})
        return 0
    if args.sub == "path":
        print(f"file:{db.DB_PATH.as_posix()}?mode=ro" if args.ro else str(db.DB_PATH))
        return 0
    if args.sub == "schema":
        print(db.schema_text(_con(readonly=True)))
        return 0
    if args.sub == "query":
        con = _con(readonly=not args.write)
        sql = args.sql.strip()
        if not args.write and args.limit and " limit " not in sql.lower() and sql.lower().startswith("select"):
            sql = f"{sql.rstrip(';')} LIMIT {args.limit}"
        try:
            cur = con.execute(sql)
        except sqlite3.Error as exc:
            eprint(f"sql error: {exc}")
            return 1
        if cur.description:
            rows = [dict(r) for r in cur.fetchall()]
            print(db.format_rows(rows, args.format))
        else:
            _out({"ok": True, "rows_affected": cur.rowcount})
        return 0
    if args.sub == "export":
        con = _con(readonly=True)
        sql = f"SELECT * FROM {args.table}" + (f" WHERE {args.where}" if args.where else "")
        rows = [dict(r) for r in con.execute(sql).fetchall()]
        text = db.format_rows(rows, args.format)
        if args.out:
            Path(args.out).write_text(text)
            eprint(f"{len(rows)} rows → {args.out}")
        else:
            print(text)
        return 0
    if args.sub == "sync":
        from . import sync as SY
        con = _con()
        if args.workspace:
            ws = _ws(args.workspace)
            res = [SY.sync_workspace(con, ws)] if ws else []
        else:
            res = SY.sync_all(con)
        _out(res)
        return 0
    return 1


# -------- channel / videos / fetch ------------------------------------------


def cmd_channel(args: argparse.Namespace) -> int:
    from . import channel as CH
    from . import metrics as M
    con = _con()
    if args.sub == "add":
        ch = CH.add_channel(con, args.url, _progress, kind=args.kind, limit=args.limit)
        _out({"channel": ch["id"], "handle": ch["handle"], "title": ch["title"], "videos": ch["video_count"], "subscribers": ch["subscriber_count"]})
        return 0
    ch = CH.active_channel(con) if not args.channel else con.execute("SELECT * FROM channels WHERE id=?", (args.channel,)).fetchone()
    if not ch:
        eprint("no channel yet — reel.py channel add <url>")
        return 1
    ch = dict(ch)
    if args.sub == "refresh":
        ch = CH.refresh_listing(con, ch["id"], _progress)
        _out({"channel": ch["id"], "videos": ch["video_count"]})
        return 0
    if args.sub == "facts":
        print(json.dumps(M.channel_facts(con, ch["id"]), ensure_ascii=False, indent=1))
        return 0
    if args.sub == "show":
        print(json.dumps(ch, ensure_ascii=False, indent=1))
        return 0
    return 1


def cmd_videos(args: argparse.Namespace) -> int:
    from . import channel as CH
    from . import db
    con = _con(readonly=True)
    if args.sub == "list":
        ch = CH.active_channel(con) if not args.channel else {"id": args.channel}
        if not ch:
            eprint("no channel yet")
            return 1
        rows = CH.list_videos(con, ch["id"], sort=args.sort, kind=args.kind, needs=args.needs, limit=args.limit, quartile=args.quartile)
        cols = ("id", "title", "upload_date", "duration_s", "view_count", "relperf", "relperf_quartile", "detail_level", "analysts_done", "score", "reel_phase")
        print(db.format_rows([{c: r.get(c) for c in cols} for r in rows], args.format))
        return 0
    if args.sub == "show":
        d = CH.video_detail(con, args.id)
        if not d:
            eprint("unknown video")
            return 1
        d.pop("heatmap", None)
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    if args.sub == "search":
        print(json.dumps(CH.search(con, args.query, where=getattr(args, "in"), limit=args.limit), ensure_ascii=False, indent=1))
        return 0
    return 1


def cmd_fetch(args: argparse.Namespace) -> int:
    from . import channel as CH
    from . import sync as SY
    load_dotenv_keys(KEYS)
    con = _con()
    vid = args.video if len(args.video) == 11 else video_id_from_url(args.video)
    if not vid:
        eprint("--video takes an id or URL")
        return 1
    if not con.execute("SELECT 1 FROM videos WHERE id=?", (vid,)).fetchone():
        CH.ensure_video(con, f"https://www.youtube.com/watch?v={vid}", _progress)
    if args.tier == 1:
        _out(CH.fetch_detail(con, vid, _progress, language=args.language, force=args.force))
    elif args.tier == 2:
        _out(CH.fetch_audio_transcript(con, vid, _progress, language=args.language))
    else:
        from .ingest import ingest
        ws = CH.seed_reel_workspace(con, vid)
        ws = ingest(f"https://www.youtube.com/watch?v={vid}", ws.path.parent, count=args.count, context=args.context or "",
                    language=args.language, aspect=args.aspect, provider=args.provider, progress=_progress, workspace=ws)
        SY.sync_workspace(con, ws)
        _out({"event": "ingested", "workspace": str(ws.path), "packed": str(ws.packed), "inputs": ws.inputs})
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    from . import channel as CH
    con = _con()
    ch = CH.active_channel(con) if not args.channel else {"id": args.channel}
    if not ch:
        eprint("no channel yet")
        return 1
    load_dotenv_keys(KEYS)
    from . import ytapi
    if ytapi.available():
        _out(ytapi.snapshot_channel(con, ch["id"], _progress))
        return 0
    ch = CH.refresh_listing(con, ch["id"], _progress)
    _out({"channel": ch["id"], "source": "yt-dlp"})
    return 0


def cmd_analyse(args: argparse.Namespace) -> int:
    from . import analyse as A
    con = _con()
    load_dotenv_keys(KEYS)
    if args.sub == "queue":
        ids = args.videos.split(",") if args.videos else []
        _out(A.queue(con, ids, args.analysts, new_only=args.new, top=args.top))
        return 0
    if args.sub == "pack":
        print(A.pack(con, args.video, args.analyst, max_tokens=args.max_tokens))
        return 0
    if args.sub == "save":
        result = json.loads(Path(args.file).read_text())
        _out(A.save(con, args.video, args.analyst, result, model=args.model, job_id=args.job))
        return 0
    if args.sub == "show":
        print(json.dumps(A.show(con, args.video, analyst=args.analyst), ensure_ascii=False, indent=1))
        return 0
    if args.sub == "list":
        print(json.dumps(A.analysts(), ensure_ascii=False, indent=1))
        return 0
    if args.sub == "rollup":
        print(A.rollup_pack(con, args.analyst))
        return 0
    if args.sub == "save-rollup":
        result = json.loads(Path(args.file).read_text())
        _out(A.save_rollup(con, args.analyst, result, model=args.model, job_id=args.job))
        return 0
    return 1


# -------- parser -------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """The whole command tree. `reel.tools` walks it for the manifest and the MCP server."""
    ap = argparse.ArgumentParser(prog="reel.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"reel-cutter {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("doctor", help="preflight checks")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("probe", help="metadata only")
    p.add_argument("--url", required=True)
    p.add_argument("--language")
    p.set_defaults(fn=cmd_probe)

    p = sub.add_parser("ingest", help="download + transcript + signals into the video's reel workspace")
    p.add_argument("--url", required=True)
    p.add_argument("--root", help="put the workspace under this dir instead of data/")
    p.add_argument("--count", type=int, default=5)
    p.add_argument("--context", default="")
    p.add_argument("--language")
    p.add_argument("--aspect", default="9x16", choices=("9x16", "1x1", "4x5"))
    p.add_argument("--provider", default="auto", choices=("auto", "youtube", "elevenlabs", "local"))
    p.add_argument("--max-height", type=int, default=1080)
    p.set_defaults(fn=cmd_ingest)

    p = sub.add_parser("plan", help="validate + snap candidates, build framing plan")
    p.add_argument("--workspace", help="path or video id")
    p.add_argument("--centre", action="store_true", help="skip face tracking")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("textshots", help="mark the document / title-card shots of planned clips (tesseract)")
    p.add_argument("--workspace", help="path or video id")
    p.add_argument("--ids", help="comma-separated subset")
    p.add_argument("--force", action="store_true", help="read every shot again, ignoring the cache")
    p.set_defaults(fn=cmd_textshots)

    p = sub.add_parser("serve", help="run the local server (foreground)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", action="store_true")
    p.set_defaults(fn=cmd_serve)

    p = sub.add_parser("ui", help="start the server if needed, open the page, block until the agent is needed")
    p.add_argument("--workspace", help="open this reel workspace (path or video id)")
    p.add_argument("--video", help="open this video's reel page")
    p.add_argument("--new", action="store_true", help="(kept for compatibility)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--restart", action="store_true", help="stop a running server first (after a code change)")
    p.add_argument("--timeout-minutes", type=float, default=180)
    p.add_argument("--agent", default="cli", help="who is waiting (claude-code, codex, hermes …); shown on the page")
    p.set_defaults(fn=cmd_ui)

    p = sub.add_parser("stop", help="stop the background server")
    p.set_defaults(fn=lambda a: 0 if __import__("reel.server", fromlist=["stop_server"]).stop_server() else 1)

    p = sub.add_parser("jobs", help="the shared queue")
    js = p.add_subparsers(dest="sub", required=True)
    x = js.add_parser("wait"); x.add_argument("--timeout-minutes", type=float, default=180); x.add_argument("--agent", default="cli")
    x = js.add_parser("list"); x.add_argument("--status"); x.add_argument("--owner"); x.add_argument("--limit", type=int, default=50)
    x = js.add_parser("next"); x.add_argument("--kind"); x.add_argument("--limit", type=int, default=1); x.add_argument("--agent", default="cli")
    x = js.add_parser("done"); x.add_argument("id", type=int); x.add_argument("--result-file")
    x = js.add_parser("fail"); x.add_argument("id", type=int); x.add_argument("--error")
    x = js.add_parser("cancel"); x.add_argument("id", type=int)
    p.set_defaults(fn=cmd_jobs)

    from .gates import STEPS
    p = sub.add_parser("gate", help="approval gates: the agent opens one per step, you decide on the page")
    gs = p.add_subparsers(dest="sub", required=True)
    x = gs.add_parser("open", help="register a step for approval; cancels a pending gate of the same run+step")
    x.add_argument("--run", required=True, help="a name for the run, e.g. explainer/01")
    x.add_argument("--step", required=True, type=_gate_step, choices=STEPS)
    x.add_argument("--title", required=True)
    sm = x.add_mutually_exclusive_group()
    sm.add_argument("--summary", help="markdown shown above the artifacts"); sm.add_argument("--summary-file", help="read the summary from this file")
    x.add_argument("--artifact", action="append", help="LABEL=PATH of an existing file (repeatable)")
    x.add_argument("--run-dir", help="the run's folder; each decision is appended to <run-dir>/gates.jsonl")
    x = gs.add_parser("wait", help="block until you decide: exit 0 approved, 2 changes, 3 cancelled, 4 timeout")
    x.add_argument("id", type=int); x.add_argument("--timeout", type=float, default=3600, help="seconds (default 3600)")
    x = gs.add_parser("list", help="gates, newest first"); x.add_argument("--run"); x.add_argument("--json", action="store_true")
    x = gs.add_parser("show", help="one gate as JSON"); x.add_argument("id", type=int)
    p.set_defaults(fn=cmd_gate)

    p = sub.add_parser("db", help="the SQLite database")
    ds = p.add_subparsers(dest="sub", required=True)
    ds.add_parser("migrate")
    x = ds.add_parser("path"); x.add_argument("--ro", action="store_true", help="print a read-only URI for the sqlite3 CLI")
    ds.add_parser("schema")
    x = ds.add_parser("query"); x.add_argument("sql"); x.add_argument("--write", action="store_true")
    x.add_argument("--format", default="table", choices=("table", "json", "csv", "md")); x.add_argument("--limit", type=int, default=200)
    x = ds.add_parser("export"); x.add_argument("--table", required=True); x.add_argument("--where")
    x.add_argument("--format", default="json", choices=("json", "csv", "md")); x.add_argument("--out")
    x = ds.add_parser("sync"); x.add_argument("--workspace"); x.add_argument("--all", action="store_true")
    p.set_defaults(fn=cmd_db)

    p = sub.add_parser("channel", help="channels")
    cs = p.add_subparsers(dest="sub", required=True)
    x = cs.add_parser("add"); x.add_argument("url"); x.add_argument("--kind", default="own", choices=("own", "competitor"))
    x.add_argument("--limit", type=int, help="only the first N per tab (testing)")
    for name in ("refresh", "facts", "show"):
        x = cs.add_parser(name); x.add_argument("--channel")
    p.set_defaults(fn=cmd_channel)

    p = sub.add_parser("videos", help="videos in the DB")
    vs = p.add_subparsers(dest="sub", required=True)
    x = vs.add_parser("list"); x.add_argument("--channel"); x.add_argument("--sort", default="date", choices=("date", "views", "relperf", "score", "duration"))
    x.add_argument("--kind", default="video"); x.add_argument("--needs", choices=("analysis", "transcript")); x.add_argument("--quartile", type=int)
    x.add_argument("--limit", type=int, default=100); x.add_argument("--format", default="table", choices=("table", "json", "csv", "md"))
    x = vs.add_parser("show"); x.add_argument("id")
    x = vs.add_parser("search"); x.add_argument("query"); x.add_argument("--in", default="all", choices=("all", "titles", "transcripts", "comments"))
    x.add_argument("--limit", type=int, default=30)
    p.set_defaults(fn=cmd_videos)

    p = sub.add_parser("fetch", help="fetch a video: tier 1 metadata+captions+comments, 2 audio+Whisper, 3 full reel ingest")
    p.add_argument("--video", required=True, help="video id or URL")
    p.add_argument("--tier", type=int, default=1, choices=(1, 2, 3))
    p.add_argument("--language"); p.add_argument("--force", action="store_true")
    p.add_argument("--count", type=int, default=5); p.add_argument("--context", default="")
    p.add_argument("--aspect", default="9x16", choices=("9x16", "1x1", "4x5"))
    p.add_argument("--provider", default="auto", choices=("auto", "youtube", "elevenlabs", "local"))
    p.set_defaults(fn=cmd_fetch)

    p = sub.add_parser("stats", help="stats snapshot for the channel (Data API when a key is set)")
    p.add_argument("sub", nargs="?", default="snapshot")
    p.add_argument("--channel")
    p.set_defaults(fn=cmd_stats)

    p = sub.add_parser("analyse", help="analysts")
    an = p.add_subparsers(dest="sub", required=True)
    x = an.add_parser("queue"); x.add_argument("--videos", help="comma-separated ids"); x.add_argument("--analysts", default="all")
    x.add_argument("--new", action="store_true", help="every video without analyses"); x.add_argument("--top", type=int, help="the N most recent")
    x = an.add_parser("pack"); x.add_argument("--video", required=True); x.add_argument("--analyst", required=True); x.add_argument("--max-tokens", type=int, default=9000)
    x = an.add_parser("save"); x.add_argument("--video", required=True); x.add_argument("--analyst", required=True); x.add_argument("--file", required=True)
    x.add_argument("--model"); x.add_argument("--job", type=int)
    x = an.add_parser("show"); x.add_argument("--video", required=True); x.add_argument("--analyst")
    an.add_parser("list")
    x = an.add_parser("rollup"); x.add_argument("--analyst", required=True)
    x = an.add_parser("save-rollup"); x.add_argument("--analyst", required=True); x.add_argument("--file", required=True)
    x.add_argument("--model"); x.add_argument("--job", type=int)
    p.set_defaults(fn=cmd_analyse)

    p = sub.add_parser("render", help="render approved clips")
    p.add_argument("--workspace", help="path or video id")
    p.add_argument("--ids", help="comma-separated subset")
    p.add_argument("--preview", action="store_true")
    p.add_argument("--no-captions", action="store_true")
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("export", help="one approved reel clip → a timeline package for Resolve/Premiere")
    p.add_argument("--workspace", help="path or video id"); p.add_argument("--clip", required=True)
    p.add_argument("--no-verify", action="store_true", help="skip the independent readers")
    p.set_defaults(fn=cmd_export)

    p = sub.add_parser("shoot", help="raw footage from any devices → synced, prepped timelines for Resolve/Premiere")
    sh = p.add_subparsers(dest="sh", required=True)
    x = sh.add_parser("add", help="scan a folder: probe, classify devices, group GoPro chapters, read sidecars, sync")
    x.add_argument("folder"); x.add_argument("--name"); x.add_argument("--no-channel", action="store_true", help="keep it under data/shoots/")
    sh.add_parser("list", help="every shoot on disk")
    x = sh.add_parser("testkit", help="the editor test kit: synthetic shoot + 3 exported timelines + a frame-exact checklist")
    x.add_argument("--out", default="editor-test-kit")
    x = sh.add_parser("show", help="the shoot: sources, roles, sync, notes"); x.add_argument("id")
    x = sh.add_parser("export", help="write the prepped timelines (FCPXML 1.8 + FCP7 XML + README) and verify them")
    x.add_argument("id"); x.add_argument("--no-verify", action="store_true", help="skip the independent readers")
    x.add_argument("--mezzanine", action="store_true", help="link VFR sources to their CFR copies (made by `shoot prep --mezzanines`)")
    x = sh.add_parser("prep", help="the chopping: speech (retakes, pauses), pictures (shots), angles (who talks), CFR mezzanines; all by default")
    x.add_argument("id")
    for f in ("speech", "pictures", "angles", "mezzanines"):
        x.add_argument(f"--{f}", action="store_true")
    x.add_argument("--language", help="speech language (default: detect)"); x.add_argument("--model", default="small", help="faster-whisper model")
    x = sh.add_parser("pack", help="the agent's pack: sentences (for chapters) and one frame per shot (for tags)"); x.add_argument("id")
    x = sh.add_parser("chapters", help="save the agent's chapters, validated onto sentence starts"); x.add_argument("id"); x.add_argument("--file", required=True)
    x = sh.add_parser("tags", help="save the agent's shot descriptions and tags, validated against the shots"); x.add_argument("id"); x.add_argument("--file", required=True)
    x = sh.add_parser("angles", help="set which camera each mic's speaker is on (and recompute the turns)")
    x.add_argument("id"); x.add_argument("--map", help="mic=source,… e.g. s03:0=s01,s03:1=s02")
    p.set_defaults(fn=cmd_shoot)

    p = sub.add_parser("brand", help="the channel's brand kit: palette, fonts, caption preset, crop motion")
    br = p.add_subparsers(dest="br", required=True)
    x = br.add_parser("pack", help="gather the look (newest thumbnails, or an image / folder / video) → sheet + swatch + pack")
    x.add_argument("--src", default="thumbnails", help="thumbnails (default) or a path"); x.add_argument("--channel")
    x = br.add_parser("save", help="validate (hex, fonts, contrast) and save the kit; becomes every clip's caption default")
    x.add_argument("--file", required=True); x.add_argument("--guide", help="style_guide.md to store beside it"); x.add_argument("--channel")
    x = br.add_parser("show", help="the saved kit"); x.add_argument("--channel")
    p.set_defaults(fn=cmd_brand)

    p = sub.add_parser("selfcheck", help="the agent checks its own proposals from exact stills before review")
    sc = p.add_subparsers(dest="sc", required=True)
    x = sc.add_parser("pack", help="render exact stills + a contact sheet per proposed clip; print the pack")
    x.add_argument("--workspace", help="path or video id"); x.add_argument("--ids", help="comma-separated subset")
    x = sc.add_parser("save", help="validate the self-check envelope; --apply folds its fixes into candidates.json")
    x.add_argument("--workspace", help="path or video id"); x.add_argument("--file", required=True)
    x.add_argument("--apply", action="store_true", help="apply the typed fixes (then run plan)")
    x = sc.add_parser("show", help="the latest saved self-check")
    x.add_argument("--workspace", help="path or video id")
    p.set_defaults(fn=cmd_selfcheck)

    p = sub.add_parser("status", help="where a run is")
    p.add_argument("--workspace", help="path or video id")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("tools", help="the machine-readable tool manifest every harness reads")
    p.add_argument("--json", action="store_true", help="(default) print the manifest as JSON")
    p.add_argument("--all", action="store_true", help="include commands no agent should call (serve, mcp …)")
    p.set_defaults(fn=cmd_tools)

    p = sub.add_parser("procedures", help="the step-by-step skills as text: no name = the index")
    p.add_argument("name", nargs="?")
    p.set_defaults(fn=cmd_procedures)

    p = sub.add_parser("setup-agent", help="make a harness (claude | codex | hermes) able to drive this repo")
    p.add_argument("harness", choices=("claude", "codex", "hermes"))
    p.add_argument("--write", action="store_true", help="create the project-local config (never touches user-global files)")
    p.add_argument("--no-mcp", action="store_true", help="skills + CLI only")
    p.set_defaults(fn=cmd_setup_agent)

    p = sub.add_parser("mcp", help="serve the manifest as an MCP server on stdio (Claude Code, Codex, Hermes)")
    p.add_argument("--allow-writes", action="store_true", help="also expose commands that change data (default: read-only + the job hand-off)")
    p.set_defaults(fn=cmd_mcp)
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    use_full_ffmpeg()
    try:
        return args.fn(args)
    except KeyboardInterrupt:
        return 130
    except (RuntimeError, SystemExit) as exc:
        if isinstance(exc, SystemExit) and exc.code in (0, None):
            return 0
        eprint(f"error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
