"""libs.py: only approved render libraries load, pinned by hash; unknown names fail with did-you-mean."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))
import libs  # noqa: E402


class Libs(unittest.TestCase):
    def test_vendored_files_match_their_pins(self):
        self.assertEqual(libs.check(), [])

    def test_unknown_library_is_refused(self):
        with self.assertRaises(SystemExit) as cm:
            libs.resolve(["roughj"])
        self.assertIn("did you mean roughjs", str(cm.exception))
        with self.assertRaises(SystemExit):
            libs.resolve(["three"])

    def test_project_spec(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(libs.project_libs(Path(d)), [])
            (Path(d) / "libs.json").write_text(json.dumps({"schema_version": 1, "libs": ["d3"]}))
            self.assertEqual([e["name"] for e in libs.project_libs(Path(d))], ["d3"])
            (Path(d) / "libs.json").write_text(json.dumps({"libs": ["d3"]}))
            with self.assertRaises(SystemExit):
                libs.project_libs(Path(d))

    def test_kit_demo_uses_only_approved(self):
        spec = json.loads((ENGINE / "kit" / "demo" / "libs.json").read_text())
        self.assertEqual([e["name"] for e in libs.resolve(spec["libs"])], spec["libs"])


class Lint(unittest.TestCase):
    def test_page_clock_d3_and_unseeded_rough_are_flagged(self):
        import re
        import xv
        pats = {m: p for p, lvl, m in xv.LINT}
        hit = lambda code: [m for m, p in pats.items() if re.search(p, code)]  # noqa: E731
        self.assertTrue(any("page clock" in m for m in hit("d3.select(el).transition().duration(300)")))
        self.assertTrue(any("page clock" in m for m in hit("d3.timer(() => {})")))
        self.assertTrue(any("unseeded" in m for m in hit("const rc = rough.svg(svg)")))
        self.assertFalse(any("page clock" in m or "unseeded" in m for m in hit("d3.line().curve(d3.curveMonotoneX)(pts)")))


if __name__ == "__main__":
    unittest.main()
