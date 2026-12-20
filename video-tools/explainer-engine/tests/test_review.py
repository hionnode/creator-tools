"""Tests for the render review tools (#7, #9, #10): review_render.py, fingerprint.py, variants.py.

Pure functions only: no browser, no ffmpeg, no network. Run (from the engine folder):
    python3 -m unittest discover -s tests
"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the engine root
import fingerprint as fpm  # noqa: E402
import review_render as rr  # noqa: E402
import variants  # noqa: E402

# the same parser xv.py's cmd_feedback uses, so the exports stay fileable by `./xv feedback`
FEEDBACK = re.compile(r"-\s+(?:(\d\d-[\w-]+)\s+)?(.+?):\s+(OK|CHANGE|note)\b\s*(?:—\s*(.*))?$")

SCENES = [{"id": "s01-open", "start": 0.0, "duration": 13.52},
          {"id": "s02-seeds", "start": 13.52, "duration": 10.857},
          {"id": "s03-watering", "start": 24.377, "duration": 9.151}]

# a small timeline-audit.json in the shape audit.py writes (times inside a scene are scene-local)
AUDIT = {"schema_version": 1, "project": "00-overview", "fps": 30, "scenes": [
    {"id": "s02-seeds", "start": 13.52, "duration": 10.857,
     "tweens": [{"start": 0.5, "end": 1.5, "target": "#a", "props": ["x"], "ease": "power3.out"},
                {"start": 1.0, "end": 2.0, "target": "#b", "props": ["opacity"], "ease": "sine.inOut"},
                {"start": 1.6, "end": 2.2, "target": "#c", "props": ["scale"], "ease": "expo.out"}],
     "words": [{"w": "Sources", "t": 0.4}, {"w": "feed", "t": 0.9}, {"w": "the", "t": 1.1}],
     "findings": [{"code": "motion-at-cut", "t": 10.8, "detail": "#c still moving", "severity": "warn"}]}]}


class TimeTests(unittest.TestCase):
    def test_timecode_at_30fps(self):
        self.assertEqual(rr.timecode(0), "00:00.00")
        self.assertEqual(rr.timecode(15.2), "00:15.06")
        self.assertEqual(rr.timecode(59.99), "01:00.00")  # 1799.7 frames rounds up to 1800
        self.assertEqual(rr.timecode(61 + 29 / 30), "01:01.29")
        self.assertEqual(rr.timecode(-3), "00:00.00")

    def test_frames_round_half_up_like_js(self):
        self.assertEqual(rr.frame_of(0.5 / 30), 1)  # Python round() would give 0 (banker's)
        self.assertEqual(rr.frame_of(2.5 / 30), 3)

    def test_scene_at_boundaries(self):
        self.assertEqual(rr.scene_at(SCENES, -1), "s01-open")
        self.assertEqual(rr.scene_at(SCENES, 13.50), "s01-open")
        self.assertEqual(rr.scene_at(SCENES, 13.52), "s02-seeds")  # a start belongs to the new scene
        self.assertEqual(rr.scene_at(SCENES, 13.52 - 0.05 / 30), "s02-seeds")  # same frame as the start (406)
        self.assertEqual(rr.scene_at(SCENES, 24.377), "s03-watering")
        self.assertEqual(rr.scene_at(SCENES, 999), "s03-watering")
        with self.assertRaises(ValueError):
            rr.scene_at([], 1)

    def test_step_scene(self):
        self.assertEqual(rr.step_scene(SCENES, 15.0, -1), 13.52)  # mid-scene → its own start
        self.assertEqual(rr.step_scene(SCENES, 13.52, -1), 0.0)   # at a start → the previous scene
        self.assertIsNone(rr.step_scene(SCENES, 0.0, -1))
        self.assertEqual(rr.step_scene(SCENES, 13.52, 1), 24.377)
        self.assertIsNone(rr.step_scene(SCENES, 30, 1))


class ExportTests(unittest.TestCase):
    NOTES = [{"id": 2, "t": 25.0, "t2": 27.0, "text": "cursor arrives\n late"},
             {"id": 1, "t": 15.2, "text": "hold the card longer"},
             {"id": 3, "t": 5.0, "text": "   "}]

    def test_export_shape(self):
        txt = rr.export_text("00-overview", "inputs:abc123abc123", SCENES, self.NOTES)
        self.assertEqual(txt.splitlines(), [
            "Review of 00-overview (render):",
            "render: inputs:abc123abc123",
            "- 00-overview s02-seeds 00:15.06: note — hold the card longer",
            "- 00-overview s03-watering 00:25.00-00:27.00: note — cursor arrives late"])

    def test_export_parses_with_xv_feedback(self):
        lines = rr.export_text("00-overview", "video:1", SCENES, self.NOTES).splitlines()[2:]
        m = [FEEDBACK.match(l) for l in lines]
        self.assertTrue(all(m))
        self.assertEqual((m[0][1], m[0][2], m[0][3], m[0][4]),
                         ("00-overview", "s02-seeds 00:15.06", "note", "hold the card longer"))
        self.assertIsNone(FEEDBACK.match("render: video:1"))  # the stamp is not an item

    def test_export_empty(self):
        self.assertEqual(rr.export_text("x", "video:1", SCENES, []), "Review: nothing marked yet.")

    def test_js_mirrors_export(self):
        # the page's JS builds the same lines as export_text; guard the literal pieces
        for piece in ["' (render):'", "'render: '", "': note — '", "'Review: nothing marked yet.'"]:
            self.assertIn(piece, rr.JS)


class FingerprintTests(unittest.TestCase):
    def test_check_feedback(self):
        same = "Review of 00 (render):\nrender: inputs:aaa\n- a: note — x"
        self.assertEqual(fpm.check_feedback(same, "inputs:aaa"), [])
        old = fpm.check_feedback(same, "inputs:bbb")
        self.assertEqual(len(old), 1)
        self.assertTrue(old[0].startswith("warning:") and "older render (inputs:aaa" in old[0])
        info = fpm.check_feedback("Review of 00:\n- 00-x Frame 1 (Open): OK", "inputs:bbb")
        self.assertEqual(len(info), 1)
        self.assertTrue(info[0].startswith("info:"))

    def test_two_pages_pasted_together(self):
        text = "render: inputs:aaa\n- x\nrender: inputs:bbb\n- y\nrender: inputs:aaa"
        self.assertEqual(fpm.stamps(text), ["inputs:aaa", "inputs:bbb"])
        self.assertEqual(len(fpm.check_feedback(text, "inputs:bbb")), 1)

    def test_stamp_line_round_trip(self):
        self.assertEqual(fpm.stamps(fpm.stamp_line("video:0123456789ab")), ["video:0123456789ab"])

    def test_fingerprint_sources(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "07-demo"
            p.mkdir()
            (p / "final.mp4").write_bytes(b"\0" * 1000)
            v1 = fpm.fingerprint(p)
            self.assertTrue(v1.startswith("video:"))
            self.assertIsNone(fpm.inputs_label(p))
            (p / ".render.json").write_text(json.dumps({"output": "final.mp4", "fingerprint": "ab" * 20}))
            self.assertEqual(fpm.fingerprint(p), v1)  # the stamp hashes the video, not .render.json
            self.assertEqual(fpm.inputs_label(p), "inputs:" + "ab" * 6)
            (p / ".render.json").write_text(json.dumps({"output": "preview.mp4", "fingerprint": "cd" * 20}))
            self.assertEqual(fpm.fingerprint(p), v1)  # a later draft render doesn't make final.mp4 look new
            self.assertIsNone(fpm.inputs_label(p))
            (p / "final.mp4").write_bytes(b"\1" * 1000)
            self.assertNotEqual(fpm.fingerprint(p), v1)
            (p / "final.mp4").unlink()
            with self.assertRaises(SystemExit):
                fpm.fingerprint(p)

    def test_video_fp_depends_on_size(self):
        self.assertNotEqual(fpm.video_fp(10, b"a", b""), fpm.video_fp(11, b"a", b""))


class StripTests(unittest.TestCase):
    def test_lanes(self):
        self.assertEqual(rr.lanes([(0, 1), (0.5, 1.5), (1.0, 2.0), (1.6, 2.0)]), [0, 1, 0, 1])

    def test_strip_items_global_times(self):
        it = rr.strip_items(AUDIT["scenes"][0])
        self.assertEqual([t["g"] for t in it["tweens"]], [14.02, 14.52, 15.12])
        self.assertEqual([t["lane"] for t in it["tweens"]], [0, 1, 0])
        self.assertEqual(it["findings"][0]["g"], 24.32)
        self.assertEqual(it["words"][0]["g"], 13.92)

    def test_absent_audit_notice(self):
        self.assertIn("./xv audit 07", rr.beat_strip(Path("/x/07-demo"), None))


class PageTests(unittest.TestCase):
    def test_page_is_deterministic(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "07-demo"
            (p / "review").mkdir(parents=True)
            (p / "preview.mp4").write_bytes(b"fake")
            (p / "timeline.json").write_text(json.dumps({"total": 33.528, "scenes": SCENES}))
            (p / "review" / "timeline-audit.json").write_text(json.dumps(AUDIT))
            one = rr.build(p).read_text()
            two = rr.build(p).read_text()
            self.assertEqual(one, two)
            self.assertIn('src="preview.mp4"', one)
            self.assertIn("render video:", one)
            self.assertIn('data-scene="s02-seeds"', one)
            self.assertNotRegex(one, r"Date\.now|Math\.random|performance\.now")

    def test_audit_schema_checked(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "07-demo"
            (p / "review").mkdir(parents=True)
            (p / "review" / "timeline-audit.json").write_text(json.dumps({"schema_version": 2, "scenes": []}))
            with self.assertRaises(SystemExit):
                rr.load_audit(p)


class VariantTests(unittest.TestCase):
    TWEENS = [{"start": 0.0, "end": 9.0, "ease": "none"},        # camera drift
              {"start": 1.0, "end": 1.0, "ease": "power1.out"},  # a set
              {"start": 1.0, "end": 2.0, "ease": "power3.out"},
              {"start": 2.5, "end": 3.5, "ease": ""},            # a keys() curve (function ease)
              {"start": 4.0, "end": 4.8, "ease": "back.out(1.7)"}]

    def test_window_selection(self):
        whole = variants.parse_window("", 9.0)
        self.assertEqual(whole, (0.0, 9.0))
        self.assertEqual(variants.select_tweens(self.TWEENS, whole), [2, 4])
        self.assertEqual(variants.select_tweens(self.TWEENS, whole, include_linear=True), [0, 2, 3, 4])
        self.assertEqual(variants.select_tweens(self.TWEENS, (1.0, 4.0)), [2])     # start at a: in
        self.assertEqual(variants.select_tweens(self.TWEENS, (0.5, 1.0)), [])      # start at b: out
        self.assertTrue(variants.in_window(1.0 - 0.4 / 30, (1.0, 2.0)))           # same frame as a

    def test_window_errors(self):
        for bad in ["3", "4-2", "1-99", "a-b"]:
            with self.assertRaises(ValueError):
                variants.parse_window(bad, 9.0)

    def test_parse_eases(self):
        self.assertEqual(variants.parse_eases("power3.out, expo.out,back.out(1.7),power3.out"),
                         ["power3.out", "expo.out", "back.out(1.7)"])
        with self.assertRaisesRegex(ValueError, "did you mean power3.out"):
            variants.parse_eases("power3.ot")
        with self.assertRaises(ValueError):
            variants.parse_eases(" , ")

    def test_clip_span_and_frames(self):
        self.assertEqual(variants.clip_span(self.TWEENS, [2], (1.0, 4.0), 9.0), (1.0, 2.4))
        self.assertEqual(variants.clip_span(self.TWEENS, [4], (0.0, 9.0), 5.0), (0.0, 5.0))
        fr = variants.span_frames((1.0, 2.0), 30)
        self.assertEqual((len(fr), fr[0], fr[-1]), (30, 1.0, round(1 + 29 / 30, 4)))
        self.assertEqual(variants.strip_times((1.0, 2.0), 3), [1.0, 1.5, 2.0])

    def test_choice_line_is_fileable(self):
        line = variants.choice_line("00-overview", "s03-watering", "expo.out", (1.0, 4.0), False)
        m = FEEDBACK.match(line)
        self.assertEqual((m[1], m[2], m[3]), ("00-overview", "s03-watering ease", "CHANGE"))
        self.assertIn("OK", variants.choice_line("00-overview", "s03-watering", "authored", (0, 9), True))

    def test_variants_page_deterministic(self):
        m = variants.manifest("00-overview", "s03-watering", (1.0, 4.0), False, (1.0, 2.4), 30,
                              [{"ease": "authored", "clip": "a.mp4", "strip": "a.png", "changed": 0},
                               {"ease": "expo.out", "clip": "e.mp4", "strip": "e.png", "changed": 3}])
        self.assertEqual(m["schema_version"], 1)
        self.assertEqual(variants.page(m), variants.page(m))
        self.assertIn("Copy choice", variants.page(m))


if __name__ == "__main__":
    unittest.main()
