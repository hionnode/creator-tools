import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

TMP = tempfile.mkdtemp()
os.environ["STUDIO_DATA"] = TMP
os.environ["STUDIO_PORT"] = "8791"
os.environ["COACH_DATA"] = TMP
os.environ["COACH_PORT"] = "8791"

from coach import bank, battery, db, jobs, judge, service, session  # noqa: E402
from coach import textmetrics as tm  # noqa: E402
from tests.fixtures import FORMS, envelope  # noqa: E402


def fresh() -> "db.sqlite3.Connection":
    return db.connect(Path(tempfile.mkdtemp()) / "t.db")


def seed(con, tools=("writing", "speaking")):
    for test, f in FORMS.items():
        if battery.tool_of(test) in tools:
            bank.add(con, test, f, source="test")


def vault(con):
    d = Path(tempfile.mkdtemp())
    (d / "notes").mkdir()
    (d / "notes" / "note.md").write_text("# Tunnel\n\n" + "The tunnel failed because DNS to 1.1.1.1 was blocked. " * 20)
    db.set_setting(con, "vault_path", str(d))


class TextMetrics(unittest.TestCase):
    def test_sentences_and_grade(self):
        t = "The cache is fast. It uses 1.1.1.1 as a resolver! Does it work?"
        self.assertEqual(len(tm.sentences(t)), 3)
        self.assertGreater(tm.fk_grade(FORMS["W1"]["passage"]), 8)

    def test_passive_adverb_hedge(self):
        t = "The request was retried quickly. Basically it just works."
        self.assertEqual(len(tm.passives(t)), 1)
        self.assertEqual([a[2] for a in tm.adverbs(t)], ["quickly"])
        self.assertIn("basically", [x[2].lower() for x in tm.hedges(t)])

    def test_w1_scoring(self):
        cut = ("We put a cache in front of the database to store frequent query results. Lookups are O(1). p95 fell "
               "from 200 ms to 20 ms. It's important to know cached data can go stale: the logs show 2% of reads "
               "were older than the 60 second TTL, because writes to some tables skipped invalidation.")
        m = tm.w1(FORMS["W1"], cut)
        self.assertEqual(m["errors_fixed"], 3)          # "an O(1) lookup" wording differs → 'removed', not 'fixed'
        self.assertGreater(m["cut_pct"], 40)

    def test_kendall(self):
        self.assertEqual(tm.kendall_tau([0, 1, 2, 3]), 1.0)
        self.assertEqual(tm.kendall_tau([3, 2, 1, 0]), -1.0)

    def test_technical_flags(self):
        r = tm.technical_flags("Run cloudflared with --protocol http2 if QUIC is blocked. The SRV record fails.")
        rules = {f["rule"] for f in r["flags"]}
        self.assertIn("Define acronyms on first use", rules)
        self.assertIn("Put code in code font", rules)
        self.assertIn("Put the condition first", rules)

    def test_indian_english_is_a_note(self):
        r = tm.correctness_flags("Please prepone the meeting.")
        self.assertEqual([f["severity"] for f in r["flags"]], ["note"])

    def test_style_provisional(self):
        self.assertTrue(tm.style_distance("hello there", None)["provisional"])


class Bank(unittest.TestCase):
    def test_fixtures_valid(self):
        for test, f in FORMS.items():
            self.assertEqual(bank.validate(test, f), [], test)

    def test_w1_rejects_bad_errors(self):
        bad = dict(FORMS["W1"], errors=FORMS["W1"]["errors"][:3])
        self.assertTrue(bank.validate("W1", bad))
        bad = dict(FORMS["W1"], errors=[dict(e, wrong=e["wrong"] + "zz") for e in FORMS["W1"]["errors"]])
        self.assertTrue(any("exactly once" in x for x in bank.validate("W1", bad)))

    def test_take_marks_used_and_low_stock_queues(self):
        con = fresh()
        seed(con)
        self.assertEqual(bank.counts(con)["W1"], 1)
        ids = bank.ensure_stock(con)
        self.assertEqual(len(ids), len(FORMS))            # every test is below LOW_WATER=2
        self.assertEqual(bank.ensure_stock(con), ids)     # deduped
        f = bank.take(con, "W1", 1)
        self.assertEqual(f["body"]["passage"], FORMS["W1"]["passage"])
        self.assertIsNone(bank.take(con, "W1", 2))


class WritingFlow(unittest.TestCase):
    def setUp(self):
        self.con = fresh()
        seed(self.con)
        vault(self.con)

    def answer_all(self, aid):
        a = judge.attempt(self.con, aid)
        answers = {"W1": ("We cache query results. Lookups are O(1). It's important: the logs show stale reads.", None),
                   "W2": ("Backpressure is when a consumer tells a producer to slow down, like a queue at a shop.", None),
                   "W3": ("", {"order": [0, 1, 2, 4, 3, 5], "tldr": "Deploys slowed to an hour; a copy step broke the cache; reordering fixed it."}),
                   "W4": ("I recommend Postgres. The platform team already runs it. Can you sign off today?", None),
                   "W5": ("", {"hooks": ["One line in a Dockerfile cost us 52 minutes per deploy.", "Our deploys got 7x slower. Here's why 🧵", "Order your Dockerfile steps."]}),
                   "W6": ("My tunnel failed because DNS to 1.1.1.1 was blocked. Took me an evening.", None)}
        for test, (text, ans) in answers.items():
            service.save_writing(self.con, aid, test, text, ans)

    def test_attempt_to_profile(self):
        a = service.start_attempt(self.con, "writing")
        self.assertNotIn("errors", a["tests"][0]["form"])          # answer key hidden mid-test
        self.assertIn("shuffled", a["tests"][2]["form"])
        with self.assertRaises(service.Conflict):
            service.finish(self.con, a["id"])
        self.answer_all(a["id"])
        service.finish(self.con, a["id"])
        pend = jobs.pending(self.con)
        judge_job = [j for j in pend if j["kind"] == "judge_writing"][0]
        self.assertIn("Tighten and fix", judge.pack(self.con, judge_job))
        q = {"clarity": ("W2", "Backpressure is when a consumer"), "concision": ("W1", "We cache query results."),
             "structure": ("W3", "reordering fixed it"), "audience": ("W2", "like a queue at a shop"),
             "precision": ("W1", "Lookups are O(1)."), "reasoning": ("W4", "I recommend Postgres."),
             "voice": ("W6", "Took me an evening."), "mechanics": ("W1", "It's important")}
        env = envelope(battery.WRITING_DIMS, q, ["concision", "audience"], {"concision": 2, "audience": 2})
        bad = json.loads(json.dumps(env))
        bad["dimensions"]["voice"]["evidence"][0]["quote"] = "words the user never wrote"
        bad["focus"] = ["clarity", "audience"]
        with self.assertRaises(judge.Invalid) as cm:
            judge.save(self.con, judge_job, bad, "test")
        msg = "\n".join(cm.exception.errors)
        self.assertIn("not in what the user wrote", msg)
        self.assertIn("not among the two weakest", msg)
        judge.save(self.con, judge_job, env, "test-model")
        s = service.summary(self.con, "writing")
        self.assertEqual(s["latest"]["profile"]["focus"], ["concision", "audience"])
        self.assertEqual(len(s["history"]), 1)

    def test_spread_must_have_median(self):
        a = service.start_attempt(self.con, "writing")
        self.answer_all(a["id"])
        service.finish(self.con, a["id"])
        j = [j for j in jobs.pending(self.con) if j["kind"] == "judge_writing"][0]
        q = {d: ("W1", "We cache query results.") for d in battery.WRITING_DIMS}
        env = envelope(battery.WRITING_DIMS, q, ["concision", "audience"], {"concision": 2, "audience": 2})
        env["dimensions"]["reasoning"]["spread"] = [2, 2, 4]
        with self.assertRaises(judge.Invalid) as cm:
            judge.save(self.con, j, env, "m")
        self.assertIn("median", "\n".join(cm.exception.errors))


class Reviews(unittest.TestCase):
    def test_doc_review_rejects_rewrites(self):
        con = fresh()
        d = service.doc_save(con, None, "t", "Run it with --protocol http2 if the QUIC connection is blocked on your network today. That fixed it for me after a long evening of retries and restarts.", 90, 0)
        r = service.request_review(con, d["id"], "technical")
        j = [j for j in jobs.pending(con) if j["kind"] == "review_doc"][0]
        bad = {"flags": [{"quote": "if the QUIC connection is blocked", "rule": "Put the condition first", "severity": "violation",
                          "note": "Try: \"If your network blocks QUIC connections today, run it with the http2 protocol flag instead.\"",
                          "rewrite": "x"}]}
        with self.assertRaises(judge.Invalid) as cm:
            judge.save(con, j, bad, "m")
        self.assertTrue(any("rewrite" in e for e in cm.exception.errors))
        ok = {"flags": [{"quote": "QUIC", "rule": "Define acronyms on first use", "severity": "violation",
                         "note": "Will a reader know what QUIC is? Spell it out where it first appears."}]}
        judge.save(con, j, ok, "m")
        self.assertEqual(db.row(con.execute("SELECT * FROM reviews WHERE id=?", (r["id"],)).fetchone())["status"], "done")


class Session(unittest.TestCase):
    LINES = [{"key": k, "text": f"a line about {k}", "word": k} for k in ("claim", "proof", "breaks")]

    def setUp(self):
        self.con = fresh()
        self.secs, self.day = 40.0, session.today_n()
        for name, fn in (("speech_seconds", lambda data, ext: self.secs), ("today_n", lambda: self.day)):
            p = mock.patch.object(session, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def to_practise(self, topic="queues"):
        sid = session.start(self.con, "core", topic)["session"]["id"]
        session.take(self.con, sid, "cold", b"x")
        session.write(self.con, sid, self.LINES)
        session.take(self.con, sid, "second", b"x")
        session.take(self.con, sid, "third", b"x")
        session.listen(self.con, sid, "I trailed off")
        return sid

    def test_steps_run_in_order_and_need_listening(self):
        sid = session.start(self.con, "core", "queues")["session"]["id"]
        for bad in (lambda: session.take(self.con, sid, "third", b"x"), lambda: session.write(self.con, sid, self.LINES),
                    lambda: session.finish(self.con, sid)):
            with self.assertRaises(service.Conflict):
                bad()
        session.take(self.con, sid, "cold", b"x")
        with self.assertRaises(ValueError):
            session.write(self.con, sid, self.LINES[:2])
        with self.assertRaises(ValueError):
            session.write(self.con, sid, [dict(x, word="") for x in self.LINES])
        session.write(self.con, sid, self.LINES)
        session.take(self.con, sid, "second", b"x")
        self.assertEqual(session.take(self.con, sid, "third", b"x")["session"]["stage"], "listen")
        with self.assertRaises(service.Conflict):
            session.finish(self.con, sid)                         # not listened to yet
        with self.assertRaises(ValueError):
            session.listen(self.con, sid, "  ")
        session.listen(self.con, sid, "I said the fix")
        v = session.finish(self.con, sid)
        self.assertEqual((v["session"], v["finished"], v["done_today"], v["unseen_due"]), (None, 1, True, True))
        self.assertEqual([t["step"] for t in v["history"][0]["takes"]], ["cold", "second", "third"])

    def test_a_short_or_blank_take_is_refused_and_not_stored(self):
        sid = session.start(self.con, "core", "queues")["session"]["id"]
        self.secs = 0.8
        with self.assertRaises(service.Conflict):
            session.take(self.con, sid, "cold", b"x")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM takes").fetchone()[0], 0)
        self.assertEqual(session.view(self.con)["session"]["stage"], "cold")

    def test_a_missed_item_returns_next_session_and_passes_space_out(self):
        sid = self.to_practise()
        session.practise(self.con, sid, False, text="dead-letter queue")
        with self.assertRaises(service.Conflict):
            session.practise(self.con, sid, True, text="Dead-letter  queue")   # once per session
        session.finish(self.con, sid)
        for gap in (1, 3, 7, None):
            sid = self.to_practise()
            due = session.view(self.con)["due"]
            self.assertEqual(len(due), 1, gap)
            session.practise(self.con, sid, True, item=due[0]["id"])
            session.finish(self.con, sid)
            if gap:
                self.day += gap - 1
                sid = session.start(self.con, "core", "x")["session"]["id"]
                self.assertEqual(session.view(self.con)["due"], [])
                session.discard(self.con, sid)
                self.day += 1
        self.day += 100
        session.start(self.con, "core", "x")
        self.assertEqual(session.view(self.con)["due"], [])        # retired

    def test_weekly_check_has_no_writing(self):
        v = session.start(self.con, "unseen")
        sid = v["session"]["id"]
        self.assertIn(v["session"]["topic"], session.UNSEEN)
        self.assertEqual(session.take(self.con, sid, "unseen", b"x")["session"]["stage"], "listen")
        session.listen(self.con, sid, "two restarts", {"restarts": "2", "fix": True})
        v = session.finish(self.con, sid)
        self.assertEqual(v["history"][0]["checks"], {"fix": True, "ending": False, "restarts": 2})
        self.assertFalse(v["unseen_due"])

    def test_only_one_open_session_and_takes_skip_the_agent(self):
        sid = session.start(self.con, "core", "queues")["session"]["id"]
        with self.assertRaises(service.Conflict):
            session.start(self.con, "core", "other")
        session.take(self.con, sid, "cold", b"x")
        self.assertEqual([j["params"]["review"] for j in jobs.pending(self.con, "server")], [False])

    def test_empty_recording_is_refused(self):
        with self.assertRaises(ValueError):
            service.save_take(self.con, b"", "")


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from coach import server
        cls.srv = server.ThreadingHTTPServer(("127.0.0.1", 8791), server.make_handler(server.App()))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def call(self, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:8791/api/{path}", method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_other_sites_are_refused(self):
        for headers in ({"Origin": "https://example.com"}, {"Host": "example.com"}):
            req = urllib.request.Request("http://127.0.0.1:8791/api/today", headers=headers)
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(req)
            self.assertEqual(cm.exception.code, 403)

    def test_empty_bank_conflict_then_check(self):
        code, body = self.call("attempts", {"tool": "speaking"})
        self.assertEqual(code, 409)
        self.assertIn("test bank is empty", body["error"])
        code, st = self.call("status")
        self.assertEqual(code, 200)
        self.assertTrue(any(j["kind"] == "bank_fill" for j in st["agent_jobs"]))
        code, r = self.call("check", {"text": "It was decided by the team. Basically fine.", "mode": "clarity"})
        self.assertEqual(r["summary"]["passive"], 1)
        code, page = 0, urllib.request.urlopen("http://127.0.0.1:8791/").read()
        self.assertIn(b"Studio", page)


if __name__ == "__main__":
    unittest.main()
