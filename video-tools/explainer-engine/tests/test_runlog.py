"""runlog.py: the run log copies exactly the outputs that changed, numbers steps, and xv uses it end to end."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
import runlog as R  # noqa: E402


class Pure(unittest.TestCase):
    def test_changed_outputs_new_and_modified_only(self):
        self.assertEqual(R.changed_outputs({"a": "1", "b": "2", "c": "3"}, {"a": "1", "b": "x"}), ["b", "c"])
        self.assertEqual(R.changed_outputs({}, {"gone": "1"}), [])

    def test_outputs_match_globs_and_skip_media(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            for rel in ("SCRIPT.md", "review/qc.json", "vo/s01.wav", "final.mp4", "scenes/s01.html", "kit/desk.js"):
                (p / rel).parent.mkdir(parents=True, exist_ok=True)
                (p / rel).write_text(rel)
            self.assertEqual(sorted(R.outputs(p)), ["SCRIPT.md", "review/qc.json", "scenes/s01.html"])

    def test_video_names_from_any_command_shape(self):
        class A:
            names, name, num = ["01"], None, None
        self.assertEqual(R.video_names(A), ["01"])
        A.names, A.num = None, "02"
        self.assertEqual(R.video_names(A), ["02"])


class Record(unittest.TestCase):
    def test_second_step_copies_only_what_changed(self):
        with tempfile.TemporaryDirectory() as d:
            proj, run = Path(d) / "01-x", Path(d) / "runs" / "t-01-x"
            proj.mkdir()
            (proj / "SCRIPT.md").write_text("one")
            (proj / "timeline.json").write_text("{}")
            run.mkdir(parents=True)
            a = R.record(run, proj, R.next_seq(run), "voice", ["voice", "01"], "out1", 1.0, 2.5, 0)
            self.assertEqual((a["seq"], a["copied"], a["secs"]), (1, ["SCRIPT.md", "timeline.json"], 1.5))
            (proj / "timeline.json").write_text('{"x": 1}')
            b = R.record(run, proj, R.next_seq(run), "build", ["build", "01"], "out2", 3.0, 4.0, 1)
            self.assertEqual((b["seq"], b["copied"], b["exit"]), (2, ["timeline.json"], 1))
            self.assertEqual((run / "steps" / "002-build" / "timeline.json").read_text(), '{"x": 1}')
            self.assertEqual((run / "steps" / "002-build" / "output.txt").read_text(), "out2")
            lines = [json.loads(l) for l in (run / "log.jsonl").read_text().splitlines()]
            self.assertEqual([l["schema_version"] for l in lines], [1, 1])
            self.assertEqual([r["cmd"] for r in R.summary(run)], ["voice", "build"])

    def test_summary_without_log_fails_with_a_hint(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as e:
                R.summary(Path(d))
            self.assertIn("runs =", str(e.exception))


class EndToEnd(unittest.TestCase):
    def test_xv_profile_logs_a_command(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / ".xv.toml").write_text('series = "videos"\ndesign = "design"\n\n[profiles.tests]\n'
                                           'series = "tests"\nruns = "runs"\n')
            proj = root / "tests" / "01-x"
            proj.mkdir(parents=True)
            (proj / "STORYBOARD.md").write_text("# x\n")
            (proj / "SCRIPT.md").write_text("# s\n")
            env = {k: v for k, v in os.environ.items() if k not in ("HYPERFRAMES_NO_TELEMETRY", R.CHILD_ENV)}
            # `feedback` on an empty file is the cheapest command that names a video and needs no browser
            (root / "fb.txt").write_text("")
            r = subprocess.run([sys.executable, str(ENGINE / "xv.py"), "--profile", "tests", "feedback", "fb.txt",
                                "--project", "01"], cwd=root, env=env, capture_output=True, text=True)
            self.assertIn("run log:", r.stdout, r.stdout + r.stderr)
            log = [json.loads(l) for l in (root / "runs" / "tests-01-x" / "log.jsonl").read_text().splitlines()]
            self.assertEqual((log[0]["cmd"], log[0]["video"]), ("feedback", "01-x"))
            self.assertIn("SCRIPT.md", log[0]["copied"])

    def test_hyperframes_telemetry_off_for_every_subprocess(self):
        env = {k: v for k, v in os.environ.items() if k not in ("HYPERFRAMES_NO_TELEMETRY", "DO_NOT_TRACK")}
        r = subprocess.run([sys.executable, "-c", "import os, xv; print(os.environ['HYPERFRAMES_NO_TELEMETRY'], "
                            "os.environ['DO_NOT_TRACK'])"], cwd=ENGINE, env=env, capture_output=True, text=True)
        self.assertEqual(r.stdout.split(), ["1", "1"], r.stderr)

    def test_unknown_profile_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".xv.toml").write_text('series = "v"\n[profiles.tests]\nseries = "t"\n')
            r = subprocess.run([sys.executable, str(ENGINE / "xv.py"), "--profile", "test", "status"], cwd=d,
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("tests", r.stderr)


if __name__ == "__main__":
    unittest.main()
