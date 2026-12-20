"""The persistent local server: serves ui/, the DB-backed JSON API, media, and runs
mechanical jobs on worker threads.

    python3 reel.py serve            stays up; the page polls it
    python3 reel.py jobs wait        blocks until the agent is needed (see jobs.py)
    python3 reel.py ui               both: start `serve` if the port is free, then `jobs wait`

Nothing here calls an LLM. When judgement is needed (pick reel candidates,
apply review notes, run an analyst) the server inserts an agent-owned job and
carries on serving; `jobs wait` tells the agent.

Reel sessions (one per video) keep the review flow exactly as it was: the
same state shape, the same review/submit/render handlers, under
/api/reels/<video id>/… and /media/<video id>/…
"""

from __future__ import annotations

import json
import mimetypes
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from contextlib import contextmanager
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from . import brand as BR
from . import candidates as C
from . import channel as CH
from . import db
from . import framing as FR
from . import gates as G
from . import ingest as I
from . import jobs as J
from . import metrics as M
from . import render as R
from . import sync as SY
from . import transcript as T
from .workspace import UI_DIR, Workspace, load_dotenv_keys, now_iso, video_id_from_url

DEFAULT_PORT = 8765
KEYS = ("ELEVENLABS_API_KEY", "YOUTUBE_API_KEY")
# This server has no accounts, so only the page it serves may talk to it. A web page you happen to visit can send
# requests to 127.0.0.1 (its Origin gives it away) or point its own domain at 127.0.0.1 (its Host gives it away).
LOCAL_HOSTS = ("127.0.0.1", "localhost")
LIGHT_KINDS = ("list_channel", "fetch", "stats_snapshot", "metrics", "sync")
HEAVY_KINDS = ("ingest_reel", "render", "fetch_audio", "shoot_add", "shoot_prep", "shoot_export")


# -------- a reel session: one video's review flow --------------------------


class ReelSession:
    def __init__(self, app: "App", vid: str, ws: Workspace):
        self.app = app
        self.vid = vid
        self.ws = ws
        self.lock = threading.Lock()
        self.log: list[dict] = []
        self.running: str | None = None
        self.error: str | None = None
        self.job_id: int | None = None

    def say(self, step: str, msg: str) -> None:
        with self.lock:
            entry = {"t": now_iso(), "step": step, "msg": msg}
            if step == "download" and "%" in msg and self.log and self.log[-1]["step"] == "download" and "%" in self.log[-1]["msg"]:
                self.log[-1] = entry
            else:
                self.log.append(entry)
                if len(self.log) > 400:
                    del self.log[:100]
        print(f"[{self.vid}] [{step}] {msg}", file=sys.stderr, flush=True)
        if self.job_id and "%" not in msg:
            try:
                with self.app.db() as con:
                    J.progress(con, self.job_id, step, msg)
            except Exception:
                pass

    def handoff(self, kind: str, event: dict) -> dict:
        """Ask the agent for the next step: an agent-owned job the skill reads via `jobs wait`."""
        params = {**event, "workspace": str(self.ws.path), "phase": self.ws.phase, "video": self.vid}
        with self.app.db() as con:
            SY.sync_workspace(con, self.ws)
            return J.enqueue(con, kind, "video", self.vid, params, dedupe=False)

    # ---- workers
    def run_ingest(self, url: str, opts: dict, job_id: int | None = None) -> None:
        self.running = "ingest"
        self.error = None
        self.job_id = job_id
        try:
            with self.app.db() as con:
                CH.seed_reel_workspace(con, self.vid)
            ws = I.ingest(url, self.ws.path.parent, count=int(opts.get("count") or 5), context=opts.get("context") or "",
                          language=opts.get("language") or None, aspect=opts.get("aspect") or "9x16",
                          provider=opts.get("provider") or "auto", progress=self.say, workspace=self.ws)
            self.ws = ws
            self.say("done", "handing off to the agent to pick candidates")
            self.running = None
            self.handoff("reel_select", {"event": "ingested", "inputs": ws.inputs})
        except Exception as exc:
            self.error = str(exc)
            self.say("error", str(exc))
            self.running = None
            traceback.print_exc()
            raise
        finally:
            self.job_id = None
            with self.app.db() as con:
                SY.sync_workspace(con, self.ws)

    def start_render(self, quality: str) -> None:
        if self.running:
            raise RuntimeError(f"{self.running} already running")
        self.running = "render"
        self.error = None

        def work() -> None:
            try:
                results = R.render_all(self.ws, self.say, quality=quality)
                self.say("done", f"{sum(1 for r in results if 'file' in r)} clip(s) rendered")
            except Exception as exc:
                self.error = str(exc)
                self.say("error", str(exc))
                traceback.print_exc()
            finally:
                self.running = None
                with self.app.db() as con:
                    SY.sync_workspace(con, self.ws)

        threading.Thread(target=work, daemon=True).start()

    def start_export(self, review: dict, clip_id: str) -> dict:
        """Export one clip for the editor's NLE: fold the page's edits in, approve that clip — the click is
        the approval, exactly as Approve & cut — and write the package in the background."""
        if self.running:
            raise RuntimeError(f"{self.running} already running")
        ws = self.ws
        v = ws.next_review_version()
        review = {**review, "final": False, "version": v, "submitted_at": now_iso(), "export": clip_id}
        ws.write_json(ws.candidates_dir / f"review_v{v}.json", review)
        C.apply_review(ws, review, progress=self.say)
        ids = sorted(set((ws.read_json(ws.approved, {}) or {}).get("clip_ids", [])) | {clip_id})
        ws.write_json(ws.approved, {"approved_at": now_iso(), "clip_ids": ids})
        self.running, self.error, self.export_result = "export", None, None

        def work() -> None:
            from . import reel_export as X
            try:
                self.export_result = X.export_clip(ws, clip_id, progress=self.say)
                ok = (self.export_result.get("verify") or {}).get("ok")
                self.say("done", f"{clip_id} exported for the editor" + (" · verified" if ok else " · check verify.json"))
            except Exception as exc:
                self.error = str(exc)
                self.say("error", str(exc))
                traceback.print_exc()
            finally:
                self.running = None

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True, "exporting": clip_id}

    # ---- state for the page (same shape the review page has always used)
    def state(self) -> dict:
        ws = self.ws
        base = {"phase": "new", "running": self.running, "error": self.error, "workspace": None, "video_id": self.vid,
                "scribe": T.scribe_available() and bool(ws) and ws.inputs.get("provider") == "elevenlabs", "port": self.app.port}
        with self.app.db() as con:
            v = db.q(con, "SELECT id, title, url, channel_id FROM videos WHERE id=?", (self.vid,), one=True)
            pending = db.q(con, "SELECT id, kind FROM jobs WHERE target_type='video' AND target_id=? AND owner='agent' AND status IN ('queued','running') ORDER BY id DESC LIMIT 1", (self.vid,), one=True)
            active = db.q(con, "SELECT id, kind, status, error FROM jobs WHERE target_type='video' AND target_id=? AND kind='ingest_reel' ORDER BY id DESC LIMIT 1", (self.vid,), one=True)
        base["video_row"] = v
        base["agent_job"] = pending
        if active and active["status"] in ("queued", "running") and not self.running:
            base["running"] = "ingest"
        if active and active["status"] == "failed" and not self.error:
            base["error"] = active["error"]
        if not ws or not ws.exists():
            return base
        st = ws.state()
        if st.get("phase") == "ingested" and not pending and not base["running"] and not base["error"]:
            # ingested outside the server (the CLI, an older run): nobody was asked to pick, and the page would show
            # "Choosing candidates…" forever — ask the agent now
            base["agent_job"] = self.handoff("reel_select", {"event": "ingested", "inputs": st.get("inputs", {})})
        base.update({"phase": st.get("phase", "new"), "workspace": str(ws.path), "inputs": st.get("inputs", {}),
                     "error": base["error"] or st.get("error"), "stages": st.get("stages", {})})
        info = ws.read_json(ws.info, {})
        base["video"] = {k: info.get(k) for k in ("id", "title", "channel", "duration", "webpage_url", "chapters")}
        probe = (st.get("stages", {}).get("download") or {}).get("probe") or {}
        pprobe = (st.get("stages", {}).get("proxy") or {}).get("probe") or {}
        base["video"].update({"width": probe.get("width"), "height": probe.get("height"), "fps": probe.get("fps"),
                              "proxy_width": pprobe.get("width"), "proxy_height": pprobe.get("height")})
        if base["phase"] in ("planned", "approved", "rendering", "done"):
            base["candidates"] = ws.read_json(ws.candidates, {})
            base["export"] = getattr(self, "export_result", None)
            sc = ws.read_json(ws.path / "review" / "selfcheck.json", {}) or {}
            base["selfcheck"] = {"round": sc.get("round"), "saved_at": sc.get("saved_at")} if sc else None
            base["plan"] = ws.read_json(ws.framing_plan, {})
            base["signals"] = ws.read_json(ws.analysis / "signals.json", {})
            base["waveform"] = ws.read_json(ws.analysis / "waveform.json", {})
            base["shots"] = ws.read_json(ws.analysis / "shots.json", {}).get("shots", [])
            base["words"] = C.load_words(ws)
            base["speaker_names"] = ws.read_json(ws.transcript / "speakers.json", {})
            kit = BR.for_workspace(ws)
            base["framing_defaults"] = BR.framing_defaults(kit)
            base["caption_defaults"] = BR.caption_defaults(kit)
            base["brand"] = kit
            from . import visuals as VS
            base["house"] = VS.ui_spec()
            base["fonts"] = R.FONT_CHOICES
            base["draft"] = ws.read_json(ws.candidates_dir / "review_draft.json")
            base["previous_review"] = ws.latest_review()
            base["review_version"] = ws.next_review_version()
            base["approved"] = ws.read_json(ws.approved)
            cost = 0.0
            if T.scribe_available() and ws.inputs.get("provider") == "elevenlabs":
                for c in base["candidates"].get("candidates", []):
                    if c.get("status") == "approve" and not (ws.transcript / f"words_{c['id']}.json").exists():
                        cost += float(c["out"]) - float(c["in"]) + 2 * R.SCRIBE_PAD
                base["scribe_estimate"] = {"seconds": round(cost, 1), "usd": T.scribe_cost_estimate(cost)}
        if base["phase"] in ("rendering", "done"):
            base["results"] = ws.read_json(ws.output / "results.json", [])
        return base

    def progress(self, since: int) -> dict:
        with self.lock:
            log = self.log[since:]
            total = len(self.log)
        ws = self.ws
        st = self.state()
        return {"phase": st["phase"], "running": st["running"], "error": st["error"], "log": log, "total": total,
                "workspace": str(ws.path) if ws else None, "agent_job": st.get("agent_job"),
                "results": ws.read_json(ws.output / "results.json", []) if ws and ws.exists() else []}

    # ---- review
    def save_draft(self, review: dict) -> None:
        self.ws.write_json(self.ws.candidates_dir / "review_draft.json", review)

    def submit(self, review: dict) -> dict:
        ws = self.ws
        v = ws.next_review_version()
        review = {**review, "version": v, "submitted_at": now_iso()}
        path = ws.candidates_dir / f"review_v{v}.json"
        ws.write_json(path, review)
        draft = ws.candidates_dir / "review_draft.json"
        if draft.exists():
            draft.unlink()
        self.say("review", f"review v{v} saved")
        data = C.apply_review(ws, review, progress=self.say)
        if review.get("final"):
            ids = C.write_approval(ws, data)
            if not ids:
                ws.set_phase("planned")
                raise RuntimeError("no clips are marked approve")
            self.say("review", f"approved {len(ids)} clip(s): {', '.join(ids)}")
            self.start_render(review.get("quality") or "final")
            return {"ok": True, "approved": ids, "rendering": True}
        self.handoff("reel_review", {"event": "review", "file": str(path), "final": False,
                                     "global_note": review.get("global_note", ""),
                                     "notes": [{"id": i["id"], "note": i.get("note")} for i in review.get("items", []) if i.get("note")]})
        return {"ok": True, "handoff": True}


# -------- the app ------------------------------------------------------------


class App:
    def __init__(self, port: int = DEFAULT_PORT):
        self.port = port
        self.sessions: dict[str, ReelSession] = {}
        self.sessions_lock = threading.Lock()
        self.pool: queue.LifoQueue = queue.LifoQueue()
        self.job_logs: dict[int, list[dict]] = {}
        self.stop = threading.Event()
        self.started_at = now_iso()
        with self.db() as con:
            J.requeue_stale(con, "server", everything=True)

    @contextmanager
    def db(self):
        try:
            con = self.pool.get_nowait()
        except queue.Empty:
            con = db.connect()
            db.migrate(con)
        try:
            yield con
        finally:
            self.pool.put(con)

    def reel(self, vid: str, create: bool = False) -> ReelSession | None:
        with self.sessions_lock:
            s = self.sessions.get(vid)
            if s:
                return s
            with self.db() as con:
                if not db.q(con, "SELECT 1 FROM videos WHERE id=?", (vid,), one=True):
                    # a legacy workspace not yet mirrored?
                    for ws in SY.all_workspaces():
                        if ws.name == f"shorts-{vid}" or (ws.name == "reel" and ws.path.parent.name == vid):
                            SY.sync_workspace(con, ws)
                            break
                    else:
                        return None
                ws = CH.reel_workspace(con, vid)
            s = ReelSession(self, vid, ws)
            self.sessions[vid] = s
            return s

    # ---- jobs
    def start_workers(self) -> None:
        threading.Thread(target=self._worker, args=("light", LIGHT_KINDS), daemon=True).start()
        threading.Thread(target=self._worker, args=("heavy", HEAVY_KINDS), daemon=True).start()
        threading.Thread(target=self._scheduler, daemon=True).start()

    def _scheduler(self) -> None:
        """Once a day: re-list the channel (stats snapshot + rel-perf). Off with setting auto_refresh=false."""
        while not self.stop.is_set():
            try:
                with self.db() as con:
                    if db.setting(con, "auto_refresh", True):
                        for ch in db.q(con, "SELECT id, last_listed_at FROM channels WHERE is_active=1 AND kind='own' AND last_listed_at IS NOT NULL"):
                            if not ch["last_listed_at"] or ch["last_listed_at"] < CH._hours_ago(24):
                                J.enqueue(con, "list_channel", "channel", ch["id"], {}, priority=0)
            except Exception:
                traceback.print_exc()
            self.stop.wait(600)

    def digest(self, days: int = 7) -> dict:
        """What changed lately: views gained per video, new actions, requests, jobs — deterministic."""
        with self.db() as con:
            ch = CH.active_channel(con)
            if not ch:
                return {"channel": None}
            since = CH._hours_ago(24 * days)
            gained = db.q(con, """
                SELECT v.id, v.title, v.upload_date, s.view_count AS now_views,
                       (SELECT view_count FROM video_stats o WHERE o.video_id=v.id AND o.captured_at<=? ORDER BY captured_at DESC LIMIT 1) AS then_views,
                       (SELECT min(captured_at) FROM video_stats o WHERE o.video_id=v.id) AS first_at
                FROM videos v JOIN v_video_latest_stats s ON s.video_id=v.id
                WHERE v.channel_id=? AND v.kind='video' AND v.availability='public'""", (since, ch["id"]))
            rows = []
            for g in gained:
                base = g["then_views"]
                if base is None:
                    continue
                rows.append({**g, "gained": (g["now_views"] or 0) - base})
            rows.sort(key=lambda r: -r["gained"])
            new_videos = db.q(con, "SELECT id, title, upload_date FROM videos WHERE channel_id=? AND kind='video' AND upload_date>=? ORDER BY upload_date DESC", (ch["id"], since[:10]))
            actions = db.q(con, "SELECT a.*, v.title AS video_title FROM actions a LEFT JOIN videos v ON v.id=a.video_id WHERE a.status='open' AND a.created_at>=? ORDER BY a.id DESC LIMIT 30", (since,))
            done = db.q(con, "SELECT count(*) n FROM actions WHERE status='done' AND updated_at>=?", (since,), one=True)["n"]
            analysed = db.q(con, "SELECT count(DISTINCT video_id) n FROM analyses WHERE created_at>=?", (since,), one=True)["n"]
            requests = db.q(con, """SELECT a.text, v.title, v.id FROM actions a JOIN videos v ON v.id=a.video_id
                                    WHERE a.type='next_video_topic' AND a.status='open' ORDER BY a.id DESC LIMIT 10""")
            snaps = db.q(con, "SELECT captured_at, total_views, subscriber_count FROM channel_stats WHERE channel_id=? ORDER BY captured_at", (ch["id"],))
            return {"channel": ch["title"], "days": days, "since": since, "gained": rows[:15], "total_gained": sum(r["gained"] for r in rows),
                    "videos_with_baseline": len(rows), "new_videos": new_videos, "new_actions": actions, "actions_done": done,
                    "videos_analysed": analysed, "requests": requests, "snapshots": snaps[-2:]}

    def _worker(self, name: str, kinds: tuple[str, ...]) -> None:
        who = f"server:{name}"
        while not self.stop.is_set():
            job = None
            try:
                with self.db() as con:
                    job = J.claim(con, "server", who, kinds)
            except Exception:
                traceback.print_exc()
            if not job:
                time.sleep(1.0)
                continue
            self.job_logs[job["id"]] = []
            try:
                result = self.run_job(job)
                with self.db() as con:
                    J.finish(con, job["id"], result)
            except Exception as exc:
                traceback.print_exc()
                with self.db() as con:
                    J.fail(con, job["id"], str(exc))

    def job_say(self, jid: int):
        def say(step: str, msg: str) -> None:
            entry = {"t": now_iso(), "step": step, "msg": msg}
            log = self.job_logs.setdefault(jid, [])
            if step == "download" and "%" in msg and log and "%" in log[-1]["msg"]:
                log[-1] = entry
            else:
                log.append(entry)
                del log[:-200]
            print(f"[job {jid}] [{step}] {msg}", file=sys.stderr, flush=True)
            if "%" not in msg:
                with self.db() as con:
                    J.progress(con, jid, step, msg)
        return say

    def run_job(self, job: dict) -> dict | None:
        kind, p, jid = job["kind"], job["params"], job["id"]
        say = self.job_say(jid)
        if kind == "list_channel":
            with self.db() as con:
                if p.get("url"):
                    ch = CH.add_channel(con, p["url"], say, kind=p.get("kind", "own"), limit=p.get("limit"))
                    if p.get("profile"):
                        with db.tx(con):
                            con.execute("UPDATE channels SET profile_md=?, updated_at=? WHERE id=?", (p["profile"], now_iso(), ch["id"]))
                    if p.get("kind", "own") == "own":
                        db.set_setting(con, "active_channel_id", ch["id"])
                else:
                    ch = CH.refresh_listing(con, job["target_id"], say)
                return {"channel": ch["id"], "title": ch["title"]}
        if kind == "fetch":
            with self.db() as con:
                if int(p.get("tier", 1)) == 2:
                    return CH.fetch_audio_transcript(con, job["target_id"], say, language=p.get("language"))
                return CH.fetch_detail(con, job["target_id"], say, language=p.get("language"), force=bool(p.get("force")))
        if kind == "fetch_audio":
            with self.db() as con:
                return CH.fetch_audio_transcript(con, job["target_id"], say, language=p.get("language"))
        if kind == "stats_snapshot":
            with self.db() as con:
                return {"channel": CH.refresh_listing(con, job["target_id"], say)["id"]}
        if kind == "metrics":
            with self.db() as con:
                return {"relperf_rows": M.compute_relperf(con, job["target_id"])}
        if kind == "sync":
            with self.db() as con:
                return {"synced": len(SY.sync_all(con))}
        if kind == "ingest_reel":
            vid = job["target_id"]
            s = self.reel(vid, create=True)
            if not s:
                raise RuntimeError(f"unknown video {vid}")
            if s.running:
                raise RuntimeError(f"{s.running} already running for {vid}")
            s.run_ingest(p.get("url") or f"https://www.youtube.com/watch?v={vid}", p, job_id=jid)
            return {"workspace": str(s.ws.path)}
        if kind == "render":
            s = self.reel(job["target_id"])
            if not s:
                raise RuntimeError("unknown video")
            results = R.render_all(s.ws, say, quality=p.get("quality") or "final")
            with self.db() as con:
                SY.sync_workspace(con, s.ws)
            return {"rendered": sum(1 for r in results if "file" in r)}
        if kind.startswith("shoot_"):
            return self.run_shoot_job(kind, job["target_id"], p, say)
        raise RuntimeError(f"unknown job kind {kind}")

    # ---- shoots: heavy, server-owned, disk-authoritative
    def run_shoot_job(self, kind: str, sid: str, p: dict, say) -> dict:
        from . import prep as P
        from . import shoot as SH
        if kind == "shoot_add":
            with self.db() as con:
                ch = CH.active_channel(con)
            cdir = CH.channel_dir(ch["id"]) if ch and not p.get("no_channel") else None
            d, data = SH.add(Path(p["folder"]).expanduser(), name=p.get("name"), channel_dir=cdir, say=lambda m: say("shoot", m))
            return {"shoot": data["id"], "sources": len(data["sources"])}
        d = SH.find(sid)
        if not d:
            raise RuntimeError(f"no shoot {sid}")
        if kind == "shoot_export":
            res = SH.export(d, verify=True, mezzanine=bool(p.get("mezzanine")), say=lambda m: say("export", m))
            return {"package": res["package"], "ok": all((t.get("verify") or {}).get("ok") in (True, None) for t in res["timelines"])}
        data = SH.load(d)
        steps = p.get("steps") or ["speech", "pictures", "angles"]
        done = {}
        try:
            if "speech" in steps and P.speech_source(data):
                sp = P.speech_prep(d, data, language=p.get("language"), say=lambda m: say("speech", m))
                done["speech"] = len([r for r in sp["removed"] if r["kind"] != "pause"])
            if "pictures" in steps:
                done["pictures"] = sum(len(v["shots"]) for v in P.picture_prep(d, data, say=lambda m: say("pictures", m)).values())
            if "angles" in steps:
                done["angles"] = len(P.angles_prep(d, data, say=lambda m: say("angles", m))["turns"])
            if "mezzanines" in steps:
                done["mezzanines"] = P.mezzanines(d, data, say=lambda m: say("mezzanine", m))
        finally:
            SH.save(d, data)
        return done

    def shoot_view(self, d: Path) -> dict:
        """shoot.json for the page, without the word list (it can be 50k words)."""
        from . import shoot as SH
        data = SH.load(d)
        sp = data.get("speech")
        if sp:
            data["speech"] = {k: v for k, v in sp.items() if k != "words"} | {"words": len(sp["words"])}
        exports = sorted((d / "export").glob("*/verify.json")) if (d / "export").exists() else []
        data["exports"] = [{"package": str(x.parent), "stamp": x.parent.name,
                            "ok": all((t.get("verify") or {}).get("ok") in (True, None) for t in json.loads(x.read_text()))} for x in exports[-5:]][::-1]
        with self.db() as con:
            data["jobs"] = [j for j in J.list_jobs(con, limit=60) if j["kind"].startswith("shoot_") and j["target_id"] == data["id"]][:8]
        for j in data["jobs"]:
            j["log"] = self.job_logs.get(j["id"], [])[-3:]
        return data

    # ---- app state
    def state(self) -> dict:
        with self.db() as con:
            ch = CH.active_channel(con)
            channels = db.q(con, "SELECT id, handle, title, kind, video_count, subscriber_count, last_listed_at FROM channels ORDER BY kind, title")
            jobs = J.list_jobs(con, limit=30)
            agent_pending = [j for j in jobs if j["owner"] == J.AGENT and j["status"] == "queued"]
            open_actions = db.q(con, "SELECT count(*) n FROM actions WHERE status='open'", one=True)["n"]
            gates_pending = G.pending_count(con)
            agent = J.presence(con)
        return {"version": __version__, "port": self.port, "started_at": self.started_at,
                "channel": ch, "channels": channels, "jobs": jobs, "agent_pending": len(agent_pending), "agent": agent,
                "open_actions": open_actions, "gates_pending": gates_pending, "scribe": T.scribe_available(),
                "keys": {k: bool(__import__("os").environ.get(k)) for k in KEYS}}


# -------- http ---------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    app: App = None  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        pass

    def refuse_foreign(self) -> bool:
        """403 for anything that did not come from this server's own page or a local tool. True = already answered."""
        ok = {f"{h}:{self.app.port}" for h in LOCAL_HOSTS}
        host = (self.headers.get("Host") or "").strip().lower()
        origin = self.headers.get("Origin")
        if host in ok and (origin is None or origin.strip().lower() in {f"http://{h}" for h in ok}):
            return False
        self.close_connection = True      # the body, if any, is left unread
        self.send_json({"error": "this server only answers its own page (bad Host or Origin)"}, 403)
        return True

    # ---- helpers
    def send_json(self, data, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def read_json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return {}

    def send_file(self, path: Path, ranged: bool = True, ctype: str | None = None, headers: dict | None = None) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        size = path.stat().st_size
        ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix == ".js":
            ctype = "text/javascript"
        if path.suffix == ".md":
            ctype = "text/markdown; charset=utf-8"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        status = 200
        if ranged and rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                elif m.group(2):
                    start = max(0, size - int(m.group(2)))
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if path.suffix in (".html", ".js", ".css", ".md", ".json") and not (headers and "Cache-Control" in headers):
            self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(1 << 16, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                remaining -= len(chunk)

    def send_artifact(self, gate: dict, i: int) -> None:
        """Artifact i of a gate: only its registered path, never one from the request. Every answer is sandboxed
        (an html or svg artifact cannot run script against this origin) and nosniff'd; Range works for <video>."""
        path = G.artifact_path(gate, i)
        if path is None:
            return self.send_json({"error": f"gate {gate['id']} has no artifact {i}"}, 404)
        kind = gate["artifacts"][i].get("kind") or G.kind_of(path)
        self.send_file(path, ranged=True, ctype=G.CONTENT_TYPES.get(kind),
                       headers={"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})

    # ---- routes
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if self.refuse_foreign():
            return
        app = self.app
        url = urlparse(self.path)
        p = url.path
        q = parse_qs(url.query)
        g = lambda k, d=None: q.get(k, [d])[0]  # noqa: E731
        try:
            if p in ("/", "/index.html"):
                return self.send_file(UI_DIR / "index.html", ranged=False)
            if p.startswith("/static/"):
                target = (UI_DIR / p[len("/static/"):]).resolve()
                if not target.is_relative_to(UI_DIR.resolve()):
                    return self.send_error(HTTPStatus.FORBIDDEN)
                return self.send_file(target, ranged=False)
            if p == "/api/state":
                return self.send_json(app.state())
            if p == "/api/channel":
                with app.db() as con:
                    ch = CH.active_channel(con)
                    if not ch:
                        return self.send_json({"channel": None})
                    facts = M.channel_facts(con, ch["id"])
                    stats = db.q(con, "SELECT captured_at, subscriber_count, video_count, total_views FROM channel_stats WHERE channel_id=? ORDER BY captured_at", (ch["id"],))
                    counts = db.q(con, """SELECT count(*) videos, sum(detail_level>=2) fetched, sum(analysts_done>0) analysed,
                                          sum(reel_phase IS NOT NULL) reels FROM v_videos WHERE channel_id=? AND kind='video' AND availability='public'""", (ch["id"],), one=True)
                    actions = db.q(con, "SELECT a.*, v.title AS video_title FROM actions a LEFT JOIN videos v ON v.id=a.video_id WHERE a.status='open' ORDER BY a.id DESC LIMIT 50")
                    rollups = db.q(con, "SELECT analyst, version, summary_md, data_json, videos_covered, created_at FROM channel_analyses WHERE channel_id=? ORDER BY analyst, version DESC", (ch["id"],))
                seen = set(); latest = []
                for r in rollups:
                    if r["analyst"] not in seen:
                        seen.add(r["analyst"]); r["data"] = db.jload(r.pop("data_json"), {}); latest.append(r)
                bdir = BR.brand_dir(CH.channel_dir(ch["id"]))
                guide = bdir / "style_guide.md"
                brand = {"kit": BR.load(CH.channel_dir(ch["id"])), "guide": guide.read_text() if guide.exists() else None,
                         "caption_defaults": BR.caption_defaults(BR.load(CH.channel_dir(ch["id"])))}
                return self.send_json({"channel": ch, "facts": facts, "stats": stats, "counts": counts, "actions": actions, "rollups": latest,
                                       "brand": brand})
            if p == "/api/videos":
                with app.db() as con:
                    ch = CH.active_channel(con)
                    cid = g("channel") or (ch["id"] if ch else None)
                    if not cid:
                        return self.send_json({"videos": []})
                    rows = CH.list_videos(con, cid, sort=g("sort", "date"), kind=g("kind", "video"), q=g("q"),
                                          quartile=int(g("quartile")) if g("quartile") else None, needs=g("needs"),
                                          limit=int(g("limit", "500")), offset=int(g("offset", "0")))
                return self.send_json({"videos": rows})
            m = re.match(r"^/api/video/([\w\-]{11})(?:/(\w+))?$", p)
            if m:
                vid, sub = m.group(1), m.group(2)
                with app.db() as con:
                    if sub == "packed":
                        vdir = CH.video_dir(con, vid)
                        ws = CH.reel_workspace(con, vid)
                        path = vdir / "packed.md" if (vdir / "packed.md").exists() else ws.packed
                        return self.send_file(path, ranged=False)
                    if sub == "analyses":
                        return self.send_json({"analyses": CH.analyses_for(con, vid)})
                    d = CH.video_detail(con, vid)
                if not d:
                    return self.send_json({"error": "unknown video"}, 404)
                return self.send_json(d)
            m = re.match(r"^/media/video/([\w\-]{11})/thumb\.jpg$", p)
            if m:
                with app.db() as con:
                    vdir = CH.video_dir(con, m.group(1))
                return self.send_file(vdir / "thumb.jpg", ranged=False)
            if p == "/api/digest":
                return self.send_json(app.digest(int(g("days", "7"))))
            if p == "/api/shoots":
                from . import shoot as SH
                with app.db() as con:
                    adds = [j for j in J.list_jobs(con, limit=60) if j["kind"] == "shoot_add" and j["status"] in ("queued", "running")]
                rows = []
                for d in SH.all_shoots():
                    x = SH.load(d)
                    rows.append({"id": x["id"], "name": x.get("name"), "kind": x.get("kind"), "created_at": x.get("created_at"), "folder": x.get("folder"),
                                 "sources": len(x.get("sources", [])), "devices": sorted({s_["device"] for s_ in x.get("sources", [])}),
                                 "prepped": [k for k in ("speech", "pictures", "angles") if x.get(k)],
                                 "exports": len(list((d / "export").glob("*/verify.json"))) if (d / "export").exists() else 0})
                for j in adds:
                    j["log"] = app.job_logs.get(j["id"], [])[-2:]
                return self.send_json({"shoots": sorted(rows, key=lambda r: r.get("created_at") or "", reverse=True), "adding": adds})
            m = re.match(r"^/api/shoots/([\w\-]+)$", p)
            if m:
                from . import shoot as SH
                d = SH.find(m.group(1))
                return self.send_json(app.shoot_view(d)) if d else self.send_json({"error": "no such shoot"}, 404)
            m = re.match(r"^/media/shoot/([\w\-]+)/pictures/([\w\-]+\.jpg)$", p)
            if m:
                from . import shoot as SH
                d = SH.find(m.group(1))
                return self.send_file(d / "pictures" / m.group(2), ranged=False) if d else self.send_error(HTTPStatus.NOT_FOUND)
            # ---- approval gates (reel/gates.py): you approve each step of a run
            if p == "/api/gates":
                with app.db() as con:
                    return self.send_json({"schema_version": G.SCHEMA_VERSION, "gates": G.list_gates(con, g("run") or None),
                                           "runs": G.runs_summary(con), "steps": G.STEPS})
            m = re.match(r"^/api/gates/(\d+)(?:/artifact/(\d+))?$", p)
            if m:
                with app.db() as con:
                    gate = G.get(con, int(m.group(1)))
                if not gate:
                    return self.send_json({"error": "no such gate"}, 404)
                if m.group(2) is None:
                    return self.send_json({"schema_version": G.SCHEMA_VERSION, **gate})
                return self.send_artifact(gate, int(m.group(2)))
            if p == "/api/jobs":
                with app.db() as con:
                    rows = J.list_jobs(con, status=g("status"), owner=g("owner"), limit=int(g("limit", "50")))
                for r in rows:
                    r["log"] = app.job_logs.get(r["id"], [])[-int(g("log", "3")):]
                return self.send_json({"jobs": rows})
            if p == "/api/search":
                with app.db() as con:
                    return self.send_json(CH.search(con, g("q", ""), where=g("in", "all"), limit=int(g("limit", "40"))))
            if p == "/api/settings":
                with app.db() as con:
                    rows = db.q(con, "SELECT key, value_json FROM settings")
                return self.send_json({r["key"]: db.jload(r["value_json"]) for r in rows})

            # ---- reel session routes
            m = re.match(r"^/api/reels/([\w\-]{11})/(\w+)$", p)
            if m:
                vid, sub = m.group(1), m.group(2)
                s = app.reel(vid)
                if not s:
                    if sub == "state":
                        return self.send_json({"phase": "new", "running": None, "error": None, "workspace": None, "video_id": vid,
                                               "video_row": {"id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "title": None},
                                               "scribe": T.scribe_available(), "port": app.port, "unknown": True})
                    return self.send_json({"error": "unknown video"}, 404)
                if sub == "state":
                    return self.send_json(s.state())
                if sub == "progress":
                    return self.send_json(s.progress(int(g("since", "0"))))
                if sub == "packed":
                    return self.send_file(s.ws.packed, ranged=False)
                if sub == "selfcheck":
                    from . import selfcheck as SC
                    return self.send_json({**SC.load(s.ws), "sheets": {cid: f"/media/{vid}/selfcheck/{cid}/sheet.jpg"
                                                                      for cid in SC.load(s.ws).get("clips", {})}})
                if sub == "frame":
                    cid = g("id", "")
                    try:
                        t = float(g("t", "0"))
                        body = json.loads(g("c", "{}"))
                    except (ValueError, json.JSONDecodeError):
                        return self.send_json({"error": "bad params"}, 400)
                    data = C.load(s.ws)
                    c = next((x for x in data.get("candidates", []) if x["id"] == cid), None) or {"id": cid}
                    c = {**c, **{k: v for k, v in body.items() if k in ("in", "out", "cuts", "title", "aspect", "captions", "framing_mode", "framing_overrides", "framing_rules")}}
                    dest = s.ws.output / ".work" / "frame" / f"{cid}.jpg"
                    R.render_frame(s.ws, c, t, C.load_words(s.ws), dest)
                    return self.send_file(dest, ranged=False)
            m = re.match(r"^/media/([\w\-]{11})/selfcheck/(\w+)/([\w.]+\.jpg)$", p)
            if m:
                s = app.reel(m.group(1))
                if not s:
                    return self.send_error(HTTPStatus.NOT_FOUND)
                return self.send_file(s.ws.path / "review" / "selfcheck" / m.group(2) / m.group(3), ranged=False)
            m = re.match(r"^/media/([\w\-]{11})/(proxy\.mp4|output/[^/]+)$", p)
            if m:
                s = app.reel(m.group(1))
                if not s:
                    return self.send_error(HTTPStatus.NOT_FOUND)
                if m.group(2) == "proxy.mp4":
                    return self.send_file(s.ws.proxy)
                return self.send_file(s.ws.output / Path(m.group(2)).name)
        except Exception as exc:
            traceback.print_exc()
            return self.send_json({"error": str(exc)}, 500)
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.refuse_foreign():
            return
        app = self.app
        p = urlparse(self.path).path
        body = self.read_json()
        try:
            if p == "/api/channel":
                url = (body.get("url") or "").strip()
                if not url:
                    return self.send_json({"error": "url is required"}, 400)
                with app.db() as con:
                    job = J.enqueue(con, "list_channel", "channel", "", {"url": url, "kind": body.get("kind", "own"), "limit": body.get("limit"),
                                                                         "profile": str(body.get("profile") or "").strip() or None}, priority=5)
                return self.send_json({"ok": True, "job": job["id"]})
            if p == "/api/channel/refresh":
                with app.db() as con:
                    ch = CH.active_channel(con)
                    if not ch:
                        return self.send_json({"error": "no channel"}, 400)
                    job = J.enqueue(con, "list_channel", "channel", ch["id"], {}, priority=3)
                return self.send_json({"ok": True, "job": job["id"]})
            if p == "/api/channel/profile":
                with app.db() as con:
                    ch = CH.active_channel(con)
                    if not ch:
                        return self.send_json({"error": "no channel"}, 400)
                    with db.tx(con):
                        con.execute("UPDATE channels SET profile_md=?, updated_at=? WHERE id=?", (body.get("profile_md") or "", now_iso(), ch["id"]))
                return self.send_json({"ok": True})
            if p == "/api/channel/select":
                with app.db() as con:
                    db.set_setting(con, "active_channel_id", body.get("id"))
                return self.send_json({"ok": True})
            if p == "/api/fetch":
                vid = body.get("video_id")
                if not vid:
                    return self.send_json({"error": "video_id required"}, 400)
                tier = int(body.get("tier") or 1)
                with app.db() as con:
                    job = J.enqueue(con, "fetch", "video", vid, {"tier": tier, "force": bool(body.get("force"))}, priority=2)
                return self.send_json({"ok": True, "job": job["id"]})
            if p == "/api/analyse":
                from . import analyse as A
                with app.db() as con:
                    out = A.queue(con, body.get("video_ids") or [], body.get("analysts") or "all", new_only=bool(body.get("new_only")))
                return self.send_json({"ok": True, **out})
            if p == "/api/rollup":
                from . import analyse as A
                name = body.get("name")
                if name not in A.ROLLUPS:
                    return self.send_json({"error": f"unknown roll-up; one of {', '.join(A.ROLLUPS)}"}, 400)
                with app.db() as con:
                    ch = CH.active_channel(con)
                    n = db.q(con, "SELECT count(DISTINCT video_id) n FROM v_analyses_latest a JOIN videos v ON v.id=a.video_id WHERE v.channel_id=?", (ch["id"],), one=True)["n"] if ch else 0
                    if n < 3:
                        return self.send_json({"error": f"only {n} analysed video(s) — analyse at least 3 (6+ is better) first"}, 400)
                    job = J.enqueue(con, "channel_rollup", "channel", ch["id"], {"rollup": name}, priority=1)
                return self.send_json({"ok": True, "job": job["id"]})
            m = re.match(r"^/api/gates/(\d+)/decide$", p)
            if m:
                # the decision is an approval: only the page's own JSON POST, never a cross-site form or text/plain post
                if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                    return self.send_json({"error": "Content-Type must be application/json"}, 415)
                with app.db() as con:
                    try:
                        gate = G.decide(con, int(m.group(1)), str(body.get("decision") or ""), str(body.get("note") or ""))
                    except G.GateError as exc:
                        return self.send_json({"error": str(exc)}, 400)
                    except LookupError as exc:
                        return self.send_json({"error": str(exc)}, 404)
                    except G.NotPending as exc:
                        return self.send_json({"error": str(exc)}, 409)
                return self.send_json({"ok": True, "schema_version": G.SCHEMA_VERSION, **gate})
            m = re.match(r"^/api/jobs/(\d+)/cancel$", p)
            if m:
                with app.db() as con:
                    ok = J.cancel(con, int(m.group(1)))
                return self.send_json({"ok": ok})
            m = re.match(r"^/api/actions/(\d+)$", p)
            if m:
                status = body.get("status")
                if status not in ("open", "done", "dismissed"):
                    return self.send_json({"error": "bad status"}, 400)
                with app.db() as con:
                    with db.tx(con):
                        con.execute("UPDATE actions SET status=?, updated_at=? WHERE id=?", (status, now_iso(), int(m.group(1))))
                return self.send_json({"ok": True})
            if p == "/api/settings":
                with app.db() as con:
                    for k, v in body.items():
                        db.set_setting(con, k, v)
                return self.send_json({"ok": True})
            if p == "/api/start":
                # New reel run: from the grid (video_id) or from a pasted URL
                url = (body.get("url") or "").strip()
                vid = body.get("video_id") or video_id_from_url(url)
                if not vid:
                    return self.send_json({"error": "a YouTube video URL is required"}, 400)
                with app.db() as con:
                    if not db.q(con, "SELECT 1 FROM videos WHERE id=?", (vid,), one=True):
                        vid = CH.ensure_video(con, url or f"https://www.youtube.com/watch?v={vid}")
                    opts = {k: body.get(k) for k in ("count", "context", "language", "aspect", "provider") if body.get(k) not in (None, "")}
                    opts["url"] = url or f"https://www.youtube.com/watch?v={vid}"
                    job = J.enqueue(con, "ingest_reel", "video", vid, opts, priority=4)
                s = app.reel(vid, create=True)
                if s:
                    s.log.clear(); s.error = None
                return self.send_json({"ok": True, "video_id": vid, "job": job["id"]})

            if p == "/api/shoots":
                folder = str(body.get("folder") or "").strip()
                if not folder or not Path(folder).expanduser().is_dir():
                    return self.send_json({"error": "folder must be a folder on this machine"}, 400)
                with app.db() as con:
                    job = J.enqueue(con, "shoot_add", "none", str(Path(folder).expanduser().resolve()), {"folder": folder, "name": body.get("name") or None}, priority=3)
                return self.send_json({"ok": True, "job": job["id"]})
            m = re.match(r"^/api/shoots/([\w\-]+)/(prep|export|reveal)$", p)
            if m:
                from . import shoot as SH
                d = SH.find(m.group(1))
                if not d:
                    return self.send_json({"error": "no such shoot"}, 404)
                if m.group(2) == "reveal":
                    target = Path(str(body.get("path") or d)).resolve()
                    if not target.is_relative_to(d.resolve()) or not target.exists():
                        return self.send_json({"error": "not a folder of this shoot"}, 400)
                    if sys.platform == "darwin":
                        subprocess.run(["open", str(target)], check=False)
                    return self.send_json({"ok": True})
                steps = [x for x in (body.get("steps") or ["speech", "pictures", "angles"]) if x in ("speech", "pictures", "angles", "mezzanines")]
                params = {"steps": steps, "language": body.get("language") or None} if m.group(2) == "prep" else {"mezzanine": bool(body.get("mezzanine"))}
                with app.db() as con:
                    job = J.enqueue(con, f"shoot_{m.group(2)}", "none", SH.load(d)["id"], params, priority=3)
                return self.send_json({"ok": True, "job": job["id"]})
            m = re.match(r"^/api/reels/([\w\-]{11})/(\w+)$", p)
            if m:
                vid, sub = m.group(1), m.group(2)
                s = app.reel(vid)
                if not s or not s.ws.exists():
                    return self.send_json({"error": "no workspace for this video"}, 400)
                if sub == "review":
                    s.save_draft(body)
                    return self.send_json({"ok": True})
                if sub == "word":
                    w = C.edit_word(s.ws, int(body.get("i")), body.get("w"))
                    return self.send_json({"ok": True, "word": w})
                if sub == "submit":
                    return self.send_json(s.submit(body))
                if sub == "render":
                    if s.ws.phase not in ("approved", "done", "rendering"):
                        return self.send_json({"error": "nothing approved"}, 400)
                    s.start_render(body.get("quality") or "final")
                    return self.send_json({"ok": True})
                if sub == "export":   # the click approves this clip and exports it for the editor's NLE
                    cid = str(body.get("clip") or "")
                    if not cid:
                        return self.send_json({"error": "clip is required"}, 400)
                    return self.send_json(s.start_export(body.get("review") or {}, cid))
                if sub == "reveal":   # show the export package in Finder (local desk only; inside the workspace only)
                    target = Path(str(body.get("path") or "")).resolve()
                    if not target.is_relative_to(s.ws.path.resolve()) or not target.exists():
                        return self.send_json({"error": "not a package of this video"}, 400)
                    if sys.platform == "darwin":
                        subprocess.run(["open", str(target)], check=False)
                    return self.send_json({"ok": True})
                if sub == "reopen":
                    s.ws.set_phase("planned")
                    with app.db() as con:
                        SY.sync_workspace(con, s.ws)
                    return self.send_json({"ok": True})
                if sub == "finish":
                    results = s.ws.read_json(s.ws.output / "results.json", [])
                    s.handoff("reel_done", {"event": "done", "results": results, "index": str(s.ws.output / "index.md")})
                    return self.send_json({"ok": True})
                if sub == "handoff":
                    s.handoff("reel_select", {"event": body.get("event") or "ingested", "inputs": s.ws.inputs})
                    return self.send_json({"ok": True})
        except Exception as exc:
            traceback.print_exc()
            return self.send_json({"error": str(exc)}, 500)
        self.send_error(HTTPStatus.NOT_FOUND)


# -------- entry points -------------------------------------------------------


def serve(port: int = DEFAULT_PORT, open_browser: bool = False, idle_hours: float = 0) -> int:
    """Run the server in the foreground. Returns an exit code."""
    load_dotenv_keys(KEYS)
    app = App(port)
    Handler.app = app
    ThreadingHTTPServer.allow_reuse_address = True
    ThreadingHTTPServer.daemon_threads = True
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as exc:
        print(f"port {port} is busy ({exc})", file=sys.stderr, flush=True)
        return 2
    app.start_workers()
    url = f"http://127.0.0.1:{port}/"
    pid_file = db.DATA_DIR / "serve.pid"
    pid_file.write_text(str(__import__("os").getpid()))
    print(f"reel-cutter server: {url}  (data: {db.DATA_DIR})", file=sys.stderr, flush=True)
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        app.stop.set()
        httpd.server_close()
        try:
            pid_file.unlink()
        except OSError:
            pass
    return 0


def stop_server() -> bool:
    """Kill the server started by `ensure_running` (pid file), so a code change is picked up."""
    import os
    import signal
    pid_file = db.DATA_DIR / "serve.pid"
    if not pid_file.exists():
        return False
    try:
        pid = int(pid_file.read_text().strip())
        os.kill(pid, signal.SIGTERM)
    except (ValueError, ProcessLookupError, PermissionError):
        pid_file.unlink(missing_ok=True)
        return False
    for _ in range(20):
        time.sleep(0.2)
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
    pid_file.unlink(missing_ok=True)
    return True


def is_up(port: int = DEFAULT_PORT) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_running(port: int = DEFAULT_PORT) -> bool:
    """Start `serve` as a detached child if nothing answers on the port. Returns True when up."""
    import subprocess
    if is_up(port):
        return True
    log_dir = db.DATA_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = (log_dir / "serve.log").open("ab")
    subprocess.Popen([sys.executable, str(Path(__file__).resolve().parent.parent / "reel.py"), "serve", "--port", str(port)],
                     stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    for _ in range(40):
        time.sleep(0.25)
        if is_up(port):
            return True
    return False
