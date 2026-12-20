import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import reels

TODAY = date(2027, 1, 4)          # a Monday
TYPES = [{"id": "talk", "name": "Talk", "good_for": "x", "on_camera": True, "voice": True, "setup": "desk", "minutes": {"prep": 20, "film": 20, "edit": 20}},
         {"id": "hands", "name": "Hands", "good_for": "x", "on_camera": False, "voice": False, "setup": "table", "minutes": {"prep": 10, "film": 30, "edit": 50}}]
PROFILE = {"goal": "g", "audience": "a", "platforms": ["instagram"], "minutes_per_week": 130, "post_days": ["mon", "wed", "fri"],
           "on_camera": True, "own_voice": True}


class Reels(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        (d / "types.json").write_text(json.dumps({"types": TYPES}))
        (d / "p.json").write_text(json.dumps(PROFILE))
        self.d, reels.DATA = d, d / "data"
        os.environ["REELS_TYPES"] = str(d / "types.json")
        self.addCleanup(os.environ.pop, "REELS_TYPES")
        for name, value in (("POSTING", 0), ("BEGINNER", 1)):        # the sums below stay easy to check by hand
            p = mock.patch.object(reels, name, value)
            p.start()
            self.addCleanup(p.stop)

    def go(self, *a, today=TODAY):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            reels.run(list(a), today)
        return out.getvalue()

    def ready(self, **change):
        (self.d / "p.json").write_text(json.dumps({**PROFILE, **change}))
        self.go("setup", "--file", str(self.d / "p.json"))

    def days(self):
        return [r["day"] for r in reels.load()]

    def test_plan_stops_at_the_weekly_minutes_and_leaves_days_empty(self):
        self.ready()
        for i in range(3):
            self.go("add", f"idea {i}", "--type", "talk")
        out = self.go("plan")
        self.assertEqual(self.days(), ["2027-01-04", "2027-01-06", None])
        self.assertIn("120 of your 130", out)
        self.assertIn("Empty days: 2027-01-08", out)
        self.go("plan")                                            # running it again changes nothing
        self.assertEqual(self.days(), ["2027-01-04", "2027-01-06", None])

    def test_finished_work_frees_time(self):
        self.ready()
        for i in range(3):
            self.go("add", f"idea {i}", "--type", "talk")
        self.go("plan")
        self.go("status", "1", "edited")
        self.go("plan")
        self.assertEqual(self.days()[2], "2027-01-08")

    def test_never_plans_the_past_or_a_type_the_person_ruled_out(self):
        self.ready(on_camera=False)
        self.go("add", "face", "--type", "talk")
        self.go("add", "hands", "--type", "hands")
        out = self.go("plan", today=date(2027, 1, 7))
        self.assertEqual(self.days(), [None, "2027-01-08"])
        self.assertIn("Doesn't fit your setup: 1", out)

    def test_filming_is_grouped_by_setup(self):
        self.ready(minutes_per_week=600)
        for t in ("talk", "hands", "talk"):
            self.go("add", t, "--type", t)
        self.go("plan")
        film = [(s, len(rs), m) for step, s, rs, m in reels.work(reels.in_week(reels.load(), TODAY), reels.types(), reels.pace([], reels.types())) if step == "film"]
        self.assertEqual(film, [("desk", 2, 40), ("table", 1, 30)])

    def test_own_estimate_is_split_like_the_type(self):
        self.go("add", "long", "--type", "talk", "--minutes", "120")
        self.go("status", "1", "filmed")
        self.assertEqual(reels.minutes(reels.load()[0], reels.types(), reels.pace([], reels.types())), 40)

    def test_beginners_get_a_margin_until_their_own_times_take_over(self):
        T = reels.types()
        todo = {"type": "talk", "stage": "idea"}
        done = [{"type": "talk", "stage": "posted", "took": m} for m in (90, 300, 100)]
        with mock.patch.object(reels, "POSTING", 15), mock.patch.object(reels, "BEGINNER", 1.5):
            for past, want in (([], 112), (done[:2], 112), (done, 100), ([{"type": "hands", "stage": "posted"}] * 8, 75)):
                self.assertEqual(reels.minutes(todo, T, reels.pace(past, T)), want)
            self.assertEqual(reels.minutes({"type": "talk", "stage": "edited"}, T, {"talk": 1}), 15)
            self.assertEqual(reels.minutes({"type": "talk", "stage": "posted"}, T, {"talk": 1}), 0)

    def test_bad_input_is_refused_and_saves_nothing(self):
        for bad in ({"post_days": []}, {"minutes_per_week": True}, {"platforms": ["tv"]}, {"on_camera": "yes"}, {"goal": " "}, {"topics": "x"}):
            with self.assertRaises(reels.Bad):
                self.ready(**bad)
        self.assertFalse((reels.DATA / "profile.json").exists())
        for a in (("add", "x", "--type", "nope"), ("add", " ", "--type", "talk"), ("plan",), ("move", "9", "2027-01-05")):
            with self.assertRaises(reels.Bad):
                self.go(*a)
        self.go("add", "x", "--type", "talk")
        for a in (("posted", "1", "--url", "soon"), ("move", "1", "tomorrow")):
            with self.assertRaises(reels.Bad):
                self.go(*a)

    def test_a_posted_reel_is_settled(self):
        self.go("add", "x", "--type", "talk")
        self.go("posted", "1", "--url", "https://example.com/1")
        with self.assertRaises(reels.Bad):
            self.go("status", "1", "idea")
        self.assertIn("No reels yet", self.go("list"))

    def test_page_escapes_and_calendar_file_folds(self):
        self.go("add", "<script>alert(1)</script>, " + "é" * 80, "--type", "talk")
        self.go("move", "1", "2027-01-31")
        self.go("show", "--no-open")
        page = (reels.DATA / "calendar.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", page)
        text = reels.ics(reels.load(), reels.types(), datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(all(len(x.encode()) <= 75 for x in text.split("\r\n")))
        self.assertIn("DTEND;VALUE=DATE:20270201", text)
        self.assertIn("alert(1)</script>\\, ", text.replace("\r\n ", ""))

    def test_shipped_types_are_complete(self):
        os.environ["REELS_TYPES"] = str(reels.ROOT / "types.json")
        for t in reels.types().values():
            self.assertEqual(set(t["minutes"]), {"prep", "film", "edit"}, t["id"])
            for k in ("name", "good_for", "bad_for", "prepare", "fails_when", "seconds", "setup"):
                self.assertTrue(t[k], (t["id"], k))
            self.assertIsInstance(t["on_camera"] and t["voice"], bool)


if __name__ == "__main__":
    unittest.main()
