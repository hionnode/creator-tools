"""Tests for the recorded checks: vacuity guards, the missing/extra/differing report, the histogram,
numfmt.clean and kit-demo timing deltas. Pure functions only (no browser)."""
import json
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import goldens  # noqa: E402
import kitdemo  # noqa: E402
import numfmt  # noqa: E402

EL = {"x": 0, "y": 0, "scale": 1, "opacity": 1, "visible": True, "rotation": 0}


def doc(scenes: dict) -> dict:
    """A goldens document from {sid: {t: {target: props}}}."""
    return {"schema_version": 1, "scenes": {s: {"duration": 1, "times": [float(t) for t in st], "states": st}
                                            for s, st in scenes.items()}}


class VacuityGuards(unittest.TestCase):
    def test_check_that_compared_nothing_fails(self):
        """Bug: `goldens.py check` with nothing on both sides (empty fixture, nothing built, --scene that filters
        everything away) printed "0 scenes checked · 0 differences" and exited 0."""
        with self.assertRaises(SystemExit) as e:
            goldens.check_report(doc({}), doc({}))
        self.assertIn("compared nothing", str(e.exception))
        self.assertIn("fixture or the extraction is broken", str(e.exception))

    def test_scenes_with_no_elements_compare_nothing(self):
        """Bug: a probe that returned no elements gave empty states on both sides and passed."""
        with self.assertRaises(SystemExit):
            goldens.check_report(doc({"a": {"0.000": {}}}), doc({"a": {"0.000": {}}}))

    def test_unknown_scene_fails_with_did_you_mean(self):
        """Bug: `goldens.py check <proj> --scene <typo>` filtered to 0 scenes and passed; now a typo stops first."""
        with self.assertRaises(SystemExit) as e:
            goldens.select_scenes(["s03-watring"], ["s01-open", "s03-watering"], ["s01-open", "s03-watering"])
        self.assertIn("no scene 's03-watring'", str(e.exception))
        self.assertIn("did you mean s03-watering", str(e.exception))
        self.assertIn("fix:", str(e.exception))

    def test_known_scene_passes_even_if_only_in_the_timeline(self):  # a new, unrecorded scene is "extra", not a typo
        self.assertEqual(goldens.select_scenes(["new"], ["a"], ["a", "new"]), ["new"])

    def test_counts_only_values_on_both_sides(self):
        a = doc({"s": {"0.000": {"#a": dict(EL), "#b": dict(EL)}}, "gone": {"0.000": {"#c": dict(EL)}}})
        b = doc({"s": {"0.000": {"#a": dict(EL)}}})
        self.assertEqual(goldens.count_compared(a, b), {k: 1 for k in sorted(EL)})


class DiffReport(unittest.TestCase):
    def setUp(self):
        moved = dict(EL, x=3.0)
        self.rec = doc({"same": {"0.000": {"#a": dict(EL)}}, "moved": {"0.000": {"#a": dict(EL)}},
                        "gone": {"0.000": {"#a": dict(EL)}}})
        self.cur = doc({"same": {"0.000": {"#a": dict(EL)}}, "moved": {"0.000": {"#a": moved}},
                        "new": {"0.000": {"#a": dict(EL)}}})

    def test_missing_extra_differing(self):
        r = goldens.check_report(self.rec, self.cur)
        self.assertEqual((r["recorded"], r["built"]), (3, 3))
        self.assertEqual((r["missing"], r["extra"], r["differing"]), (["gone"], ["new"], ["moved"]))
        self.assertEqual(sum(r["compared"].values()), 2 * len(EL))

    def test_printed_order_and_row_format_unchanged(self):
        r = goldens.check_report(self.rec, self.cur)
        lines = goldens.fmt_report(r, "demo")
        self.assertTrue(lines[0].startswith("demo: recorded 3 scenes · probed 3 · compared 12 values"))
        self.assertEqual(lines[1:4], ["  missing (recorded, not built): gone", "  extra (built, not recorded): new",
                                      "  differing: moved"])
        rows = [goldens.fmt_row(d) for d in r["rows"]]
        self.assertEqual(lines[4:4 + len(rows)], rows)  # the per-field rows keep today's format
        self.assertIn("moved @ 0.000s  #a: x want 0 got 3", lines)
        self.assertTrue(lines[-1].startswith("demo: 3 scenes checked · 3 differences"))

    def test_clean_pass_has_no_lists(self):
        r = goldens.check_report(self.rec, json.loads(json.dumps(self.rec)))
        self.assertEqual(goldens.fmt_report(r, "d"), ["d: recorded 3 scenes · probed 3 · compared 18 values",
                                                      "d: 3 scenes checked · 0 differences"])

    def test_histogram_bins_by_tolerance(self):
        rows = [{"scene": "s", "t": "0", "target": f"#{i}", "prop": "x", "want": 0, "got": g}
                for i, g in enumerate([0.8, 2.0, 4.0, 40.0])]
        rows.append({"scene": "s", "t": "0", "target": "#v", "prop": "visible", "want": True, "got": False})
        rows.append({"scene": "s", "t": "", "target": "", "prop": "(scene)", "want": "recorded", "got": "not built"})
        h = goldens.histogram(rows, {"x": 10, "visible": 5})
        self.assertEqual(h["x"], {"compared": 10, "off": 4, "bins": {"<=2x": 1, "<=5x": 1, "<=10x": 1, ">10x": 1}})
        self.assertEqual(h["visible"], {"compared": 5, "off": 1, "bins": {"changed": 1}})
        self.assertNotIn("(scene)", h)

    def test_histogram_line_in_report(self):
        r = goldens.check_report(self.rec, self.cur)
        hl = [ln for ln in goldens.fmt_report(r, "d", hist=True) if ln.startswith("histogram")]
        self.assertEqual(hl, ["histogram x: 1 of 2 off (tolerance 0.5) · <=10x 1"])


class Timings(unittest.TestCase):
    REC = {"schema_version": 1, "unit": "s", "scenes": {"a": {"load_s": 0.5, "probe_s": 0.5},
                                                        "b": {"load_s": 1.0, "probe_s": 0.0},
                                                        "c": {"load_s": 0.1, "probe_s": 0.0}}}

    def test_flags_only_over_the_jump_and_the_floor(self):
        c = kitdemo.compare_timings(self.REC, {"a": {"load_s": 0.8, "probe_s": 0.5},  # +30 %, +0.3 s: flagged
                                               "b": {"load_s": 1.2, "probe_s": 0.0},  # +20 %: not
                                               "c": {"load_s": 0.15, "probe_s": 0.0},  # +50 % but +0.05 s: noise
                                               "d": {"load_s": 1.0, "probe_s": 0.0}})
        self.assertEqual(c["flagged"], ["a"])
        self.assertEqual(c["not_recorded"], ["d"])
        self.assertEqual([r["change_pct"] for r in c["rows"]], [30.0, 20.0, 50.0])
        lines = kitdemo.fmt_timings(c)
        self.assertEqual(lines[1], "  slower: a 1 → 1.3 s (+30 %)")
        self.assertIn("1 slower than +25 %", lines[0])

    def test_timings_stay_out_of_goldens(self):
        t = goldens.timings_doc({"b": {"load_s": 2, "probe_s": 1}}, self.REC)
        self.assertEqual(list(t["scenes"]), ["a", "b", "c"])
        self.assertEqual(t["scenes"]["b"], {"load_s": 2, "probe_s": 1})
        self.assertNotIn("tolerances", t)

    def test_describe_reads_recorded_build_time(self):
        d = kitdemo.describe()
        self.assertTrue(all("build_s" in s for s in d["scenes"]))


class RunGuards(unittest.TestCase):
    """main()'s check path with the browser replaced: the guards fire before or after probing, never pass at 0."""

    def args(self, proj, **kw):
        return SimpleNamespace(action="check", project=str(proj), times="", scene=[], histogram=False, timings="", **kw)

    def test_check_with_empty_goldens_exits_nonzero(self):
        """Bug: an empty goldens.json and nothing built printed "0 scenes checked · 0 differences" and exited 0."""
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "goldens.json").write_text(json.dumps(doc({})))
            empty = {"schema_version": 1, "project": proj.name, "reader": "", "tolerances": goldens.TOL, "scenes": {}}
            with mock.patch.object(goldens, "probe_all", return_value=empty), self.assertRaises(SystemExit) as e:
                goldens.run(self.args(proj))
            self.assertIn("compared nothing", str(e.exception))

    def test_check_typo_never_reaches_the_browser(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "goldens.json").write_text(json.dumps(doc({"s01": {"0.000": {"#a": dict(EL)}}})))
            (proj / "timeline.json").write_text(json.dumps({"scenes": [{"id": "s01"}]}))
            with mock.patch.object(goldens, "probe_all", side_effect=AssertionError("probed")), \
                    self.assertRaises(SystemExit) as e:
                a = self.args(proj)
                a.scene = ["s10"]
                goldens.run(a)
            self.assertIn("did you mean s01", str(e.exception))


class Numfmt(unittest.TestCase):
    def test_noise_goes(self):
        self.assertEqual(numfmt.clean(0.1 + 0.2), 0.3)
        self.assertEqual(numfmt.clean(1.1 * 3), 3.3)
        self.assertEqual(numfmt.clean(100.00000000000001), 100.0)

    def test_real_values_stay(self):
        for x in (1 / 3, 2 / 7, 123456789012.5, 1e-20, -0.123456789):
            self.assertEqual(numfmt.clean(x), x, x)
        self.assertEqual(numfmt.clean(math.pi), 3.14159265359)  # 12 digits is within 1e-13 relative: by design

    def test_negative_zero_and_passthrough(self):
        z = numfmt.clean(-0.0)
        self.assertEqual((z, math.copysign(1, z)), (0.0, 1.0))
        for v in (True, False, 3, "0.30000000000000004", None, math.inf):
            self.assertIs(numfmt.clean(v), v)
        self.assertTrue(math.isnan(numfmt.clean(math.nan)))

    def test_idempotent_and_within_tolerance(self):
        for i in range(1, 400):
            x = i * 0.1 + i / 7 * 1e-3
            c = numfmt.clean(x)
            self.assertEqual(numfmt.clean(c), c)
            self.assertLessEqual(abs(c - x), 1e-13 * abs(x))

    def test_tree(self):
        self.assertEqual(numfmt.clean_tree({"a": [0.1 + 0.2, {"b": -0.0}], "c": True}), {"a": [0.3, {"b": 0.0}], "c": True})


if __name__ == "__main__":
    unittest.main()
