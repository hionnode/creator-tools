"""assemble.write_notices: every project's kit copy carries the notices of the libraries and fonts it loads."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
import assemble as A  # noqa: E402
import timeline  # noqa: E402


class Notices(unittest.TestCase):
    def test_libs_kit_fonts_and_project_fonts_are_all_named_and_stable(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "libs.json").write_text(json.dumps({"schema_version": 1, "libs": ["d3", "roughjs"]}))
            (p / "fonts.json").write_text(json.dumps({"schema_version": 1, "families": ["Inter"]}))
            text = A.write_notices(p).read_text()
            for name in ("d3 7.9.0", "roughjs 4.6.6", "IBM Plex Sans", "Newsreader", "Inter"):
                self.assertIn(name, text)
            self.assertEqual(text, A.write_notices(p).read_text())

    def test_unknown_library_fails_the_build(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "libs.json").write_text(json.dumps({"schema_version": 1, "libs": ["d4"]}))
            with self.assertRaises(SystemExit):
                A.write_notices(Path(d))


class ReadyGate(unittest.TestCase):
    def test_lines_are_prefixed_and_font_lines_left_to_fonts_js(self):
        lines = ["font 'X' is declared but never loaded", "image a.png did not load or decode: check the path and the file"]
        self.assertEqual(A.ready_failures("s01", lines), ["s01: image a.png did not load or decode: check the path and the file"])


class TimelineNoRewrite(unittest.TestCase):
    def test_second_run_on_unchanged_input_writes_nothing(self):
        """noop-writes: timeline.py used to rewrite timeline.json/.js every run; unchanged output is now left alone
        (both files are made read-only after the first run, so a rewrite would raise)."""
        import os
        import stat
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "vo").mkdir()
            (p / "scenes.json").write_text(json.dumps([{"id": "a", "fixed": 2.0}, {"id": "b", "vo": "l1"}]))
            (p / "vo" / "timings.json").write_text(json.dumps({"lines": [{"id": "l1", "audio": 1.234, "text": "x"}]}))
            timeline.main(str(p))
            outs = [p / "timeline.json", p / "timeline.js"]
            before = [f.read_bytes() for f in outs]
            for f in outs:
                os.chmod(f, stat.S_IRUSR)
            try:
                timeline.main(str(p))
            finally:
                for f in outs:
                    os.chmod(f, stat.S_IRUSR | stat.S_IWUSR)
            self.assertEqual([f.read_bytes() for f in outs], before)


if __name__ == "__main__":
    unittest.main()
