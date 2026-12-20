"""The local server: serves `ui/`, a JSON API, and runs server-owned jobs (audio analysis) on a worker thread.

Routes (all JSON unless noted):
  GET  /api/status                         agent connected, key presence, pending jobs, vault
  GET  /api/tools/<tool>                   summary: latest profile, open attempt, history, drills, bank stock
  POST /api/attempts {tool}                start (or resume) an attempt
  GET  /api/attempts/<id>
  POST /api/attempts/<id>/responses {test, text?, answer?}          a writing answer
  POST /api/attempts/<id>/audio?test=S2&part=0   (raw audio body)    a speaking answer
  POST /api/attempts/<id>/finish
  POST /api/attempts/<id>/discard
  POST /api/attempts/<id>/drills {day, idx, done}
  POST /api/check {text, mode}             practice highlights (deterministic)
  GET  /api/docs · POST /api/docs {id?, title, body, typed, pasted} · GET /api/docs/<id>
  POST /api/docs/<id>/review {mode}        ask Claude Code for a review · GET /api/reviews/<id>
  GET  /api/takes · POST /api/takes (raw audio body; X-Script header, URL-encoded)
  GET  /api/takes/<id> · GET /api/takes/<id>/audio (the recording)
  GET  /api/today                          the daily session, words due again, finished sessions
  POST /api/session {kind, topic?, reader?}                          start one (kind: core | unseen)
  POST /api/session/<id>/take?step=cold    (raw audio body)          refused under 15 s of speech
  POST /api/session/<id>/lines {lines} · /listen {note, checks} · /item {ok, id?, text?} · /finish · /discard

Only this computer's own page may call it: a foreign Host or Origin header gets 403.
"""

from __future__ import annotations

import json
import mimetypes
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import bank, config, db, jobs, service, session


class App:
    def __init__(self) -> None:
        self.con = db.connect()
        self.lock = threading.RLock()
        self.stop = threading.Event()

    def worker(self) -> None:
        con = db.connect()
        while not self.stop.is_set():
            got = jobs.claim(con, "server", limit=1)
            if not got:
                time.sleep(0.5)
                continue
            j = got[0]
            try:
                service.run_analyse(con, j)
                jobs.done(con, j["id"])
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                jobs.fail(con, j["id"], f"{type(e).__name__}: {e}")


def _status(con) -> dict:
    pend = jobs.pending(con, "agent")
    return {"agent_connected": jobs.agent_connected(con), "sarvam_key": bool(config.sarvam_key()),
            "agent_jobs": [{"id": j["id"], "kind": j["kind"], "status": j["status"]} for j in pend],
            "server_jobs": len(jobs.pending(con, "server")), "vault": str(bank.vault_path(con) or "") or None,
            "vault_notes": len(bank.vault_notes(con)), "bank": bank.counts(con)}


def make_handler(app: App):
    class H(BaseHTTPRequestHandler):
        server_version = "studio/0.1"

        def log_message(self, fmt, *args):  # quiet
            pass

        # ------------------------------------------------ helpers
        def _send(self, code: int, body, ctype: str = "application/json") -> None:
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, default=float).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n) if n else b""

        def _json(self) -> dict:
            b = self._body()
            return json.loads(b) if b else {}

        def _static(self, path: str) -> None:
            rel = path.lstrip("/") or "index.html"
            f = (config.UI / rel).resolve()
            if not f.is_relative_to(config.UI.resolve()) or not f.is_file():
                f = config.UI / "index.html"
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            self._send(200, f.read_bytes(), ctype)

        def _route(self, method: str) -> None:
            u = urlparse(self.path)
            parts = [unquote(p) for p in u.path.strip("/").split("/")]
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if not parts or parts[0] != "api":
                if method == "GET":
                    return self._static(u.path)
                return self._send(404, {"error": "not found"})
            con = app.con
            with app.lock:
                return self._api(method, parts[1:], q, con)

        def _api(self, method, p, q, con):
            n = len(p)
            if method == "GET" and p == ["status"]:
                return self._send(200, _status(con))
            if method == "GET" and n == 2 and p[0] == "tools":
                return self._send(200, service.summary(con, p[1]))
            if method == "POST" and p == ["attempts"]:
                return self._send(200, service.start_attempt(con, self._json().get("tool")))
            if n >= 2 and p[0] == "attempts":
                aid = int(p[1])
                if method == "GET" and n == 2:
                    return self._send(200, service.attempt_view(con, aid))
                if method == "POST" and n == 3 and p[2] == "responses":
                    b = self._json()
                    return self._send(200, {"metrics": service.save_writing(con, aid, b.get("test"), b.get("text"), b.get("answer"))})
                if method == "POST" and n == 3 and p[2] == "audio":
                    ext = "mp4" if "mp4" in (self.headers.get("Content-Type") or "") else "webm"
                    rid = service.save_audio(con, aid, q.get("test", ""), int(q.get("part", 0)), self._body(), ext)
                    return self._send(200, {"response": rid})
                if method == "POST" and n == 3 and p[2] == "finish":
                    return self._send(200, service.finish(con, aid))
                if method == "POST" and n == 3 and p[2] == "discard":
                    service.discard(con, aid)
                    return self._send(200, {"ok": True})
                if method == "POST" and n == 3 and p[2] == "drills":
                    b = self._json()
                    service.set_drill(con, aid, int(b["day"]), int(b["idx"]), bool(b.get("done")))
                    return self._send(200, {"ok": True})
            if method == "GET" and p == ["today"]:
                return self._send(200, session.view(con))
            if method == "POST" and p and p[0] == "session":
                return self._send(200, self._session(p[1:], q, con))
            if method == "POST" and p == ["check"]:
                b = self._json()
                return self._send(200, service.check(b.get("text", ""), b.get("mode", "clarity")))
            if p and p[0] == "docs":
                if method == "GET" and n == 1:
                    return self._send(200, db.rows(con.execute(
                        "SELECT id, title, substr(body,1,140) AS preview, typed_chars, pasted_chars, updated_at FROM docs "
                        "ORDER BY updated_at DESC")))
                if method == "POST" and n == 1:
                    b = self._json()
                    return self._send(200, service.doc_save(con, b.get("id"), b.get("title") or "Untitled",
                                                            b.get("body", ""), int(b.get("typed", 0)), int(b.get("pasted", 0))))
                if method == "GET" and n == 2:
                    d = db.row(con.execute("SELECT * FROM docs WHERE id=?", (int(p[1]),)).fetchone())
                    d["reviews"] = db.rows(con.execute("SELECT id, mode, status, result_json, created_at FROM reviews "
                                                       "WHERE doc_id=? ORDER BY id DESC LIMIT 5", (int(p[1]),)))
                    return self._send(200, d)
                if method == "POST" and n == 3 and p[2] == "review":
                    return self._send(200, service.request_review(con, int(p[1]), self._json().get("mode", "technical")))
            if method == "GET" and n == 2 and p[0] == "reviews":
                return self._send(200, db.row(con.execute("SELECT * FROM reviews WHERE id=?", (int(p[1]),)).fetchone()))
            if p and p[0] == "takes":
                if method == "GET" and n == 1:
                    return self._send(200, db.rows(con.execute(
                        "SELECT id, duration_s, metrics_json, review_json IS NOT NULL AS reviewed, analysis, created_at "
                        "FROM takes ORDER BY id DESC LIMIT 30")))
                if method == "POST" and n == 1:
                    script = unquote(self.headers.get("X-Script") or "")
                    ext = "mp4" if "mp4" in (self.headers.get("Content-Type") or "") else "webm"
                    return self._send(200, {"take": service.save_take(con, self._body(), script, ext)})
                if method == "GET" and n == 3 and p[2] == "audio":
                    t = con.execute("SELECT audio_path FROM takes WHERE id=?", (int(p[1]),)).fetchone()
                    f = Path(t["audio_path"]) if t and t["audio_path"] else None
                    if not f or not f.is_file():
                        return self._send(404, {"error": "recording not found"})
                    return self._send(200, f.read_bytes(), "audio/mp4" if f.suffix == ".mp4" else "audio/webm")
                if method == "GET" and n == 2:
                    t = db.row(con.execute("SELECT * FROM takes WHERE id=?", (int(p[1]),)).fetchone())
                    t.pop("audio_path", None)
                    return self._send(200, t)
            return self._send(404, {"error": f"no route {method} /api/{'/'.join(p)}"})

        def _session(self, p, q, con) -> dict:
            if not p:
                b = self._json()
                return session.start(con, b.get("kind", "core"), b.get("topic") or "", b.get("reader") or "")
            sid, op = int(p[0]), p[1] if len(p) > 1 else ""
            if op == "take":
                ext = "mp4" if "mp4" in (self.headers.get("Content-Type") or "") else "webm"
                return session.take(con, sid, q.get("step", ""), self._body(), ext)
            b = self._json()
            if op == "lines":
                return session.write(con, sid, b.get("lines") or [])
            if op == "listen":
                return session.listen(con, sid, b.get("note") or "", b.get("checks"))
            if op == "item":
                return session.practise(con, sid, bool(b.get("ok")), b.get("id"), b.get("text") or "")
            if op == "finish":
                return session.finish(con, sid)
            if op == "discard":
                return session.discard(con, sid)
            raise ValueError(f"no session action {op!r}")

        def _local(self) -> bool:
            """True for this machine's own page. Blocks other websites and DNS rebinding from reaching the recordings."""
            here = {f"{n}:{self.server.server_address[1]}" for n in ("127.0.0.1", "localhost")}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in here and (origin is None or origin.removeprefix("http://") in here)

        def _safe(self, method: str) -> None:
            if not self._local():
                return self._send(403, {"error": "this page only answers its own computer"})
            try:
                self._route(method)
            except service.Conflict as e:
                self._send(409, {"error": str(e)})
            except (ValueError, KeyError) as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def do_GET(self):
            self._safe("GET")

        def do_POST(self):
            self._safe("POST")

    return H


def serve(port: int = config.PORT) -> None:
    app = App()
    threading.Thread(target=app.worker, daemon=True).start()
    httpd = ThreadingHTTPServer((config.HOST, port), make_handler(app))
    print(json.dumps({"event": "serving", "url": f"http://{config.HOST}:{port}/"}), flush=True)
    try:
        httpd.serve_forever()
    finally:
        app.stop.set()
